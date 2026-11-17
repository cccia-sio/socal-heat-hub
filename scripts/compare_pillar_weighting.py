"""Preview how the default map changes if Sensitivity and Adaptive Capacity are
scored by group-balanced averaging instead of PCA. Decision analysis, not a build step.

Group-balanced: z-score each selected variable, point it toward the pillar's
direction, average within its sidebar group, then average the groups and
percentile-rank. Compared against the live viewer's PCA scoring (variables in
sidebar order, so Age 65+ anchors Sensitivity) and the hero figure's (SVI first).

Also maps how far each tract's composite moves from the live viewer's to the
group-balanced score -> docs/pillar_weighting_movers.pdf, and prints the biggest movers.

Run: /opt/anaconda3/envs/socal-heat/bin/python scripts/compare_pillar_weighting.py
"""
import logging
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
logging.disable(logging.INFO)
from build_diy_pca_viewer import JURIS_PATH, TRACTS_PATH, VARIABLES, load_data  # noqa: E402
from build_hero_figure import (  # noqa: E402
    DEFAULT_ON, combine_composite, exposure_score, pct_rank, pillar_score, polarity_map, zscore,
)

ORDER = [v[0] for v in VARIABLES]
FIG_PATH = Path(__file__).resolve().parent.parent / "docs" / "pillar_weighting_movers.pdf"
mpl.rcParams.update({"pdf.fonttype": 42, "ps.fonttype": 42, "savefig.dpi": 300,
                     "figure.constrained_layout.use": True, "font.size": 8})
# The PCA scoring's sign-reference variable per pillar (the viewer's old SREF).
SREF = {"sensitivity": "bphigh_prev", "adaptive": "income_pctile"}


def pillar_pca(df, pid, keys):
    """The retired PCA pillar score, kept here so the comparison stays reproducible:
    variance-weighted blend of the components with eigenvalue > 1, each pointed at
    SREF (or the first variable when SREF is off), percentile-ranked."""
    pol, risk = polarity_map(), pid == "sensitivity"
    X = np.column_stack([zscore(df[k].to_numpy(float)) * (1 if pol[k] == risk else -1) for k in keys])
    if len(keys) == 1:
        return pct_rank(X[:, 0])
    lam, V = np.linalg.eigh(np.cov(X, rowvar=False, ddof=1))
    o = lam.argsort()[::-1]
    lam, V = lam[o], V[:, o]
    vr = np.clip(lam, 0, None) / np.clip(lam, 0, None).sum()
    nret = max(1, int((lam > 1).sum()))
    rc = X[:, keys.index(SREF[pid]) if SREF[pid] in keys else 0]
    sc = X @ V[:, :nret]
    sc *= np.sign([np.corrcoef(rc, sc[:, k])[0, 1] for k in range(nret)])
    w = sc @ (vr[:nret] / vr[:nret].sum())
    return pct_rank(w if np.corrcoef(rc, w)[0, 1] >= 0 else -w)


def group_balanced(df, pid, keys):
    return pillar_score(df, pid, keys)


def score(df, e, s, a):
    c = combine_composite(e, s, a)
    risk_a = 100.0 - a
    drv = np.where((e >= s) & (e >= risk_a), "exposure", np.where(s >= risk_a, "sensitivity", "adaptive"))
    return pd.DataFrame({"S": s, "A": a, "C": c, "driver": drv}, index=df.index)


def city_ranks(df, tracts, juris):
    pts = gpd.GeoDataFrame(df.assign(pop=tracts["E_TOTPOP"].to_numpy()),
                           geometry=tracts.geometry.to_crs(3310).centroid.to_crs(4326), crs=4326)
    j = gpd.sjoin(pts, juris[["NAME", "geometry"]], predicate="within")
    city = j.groupby("NAME").apply(lambda g: np.average(g["C"], weights=g["pop"]) if g["pop"].sum() else np.nan)
    return city.dropna().sort_values(ascending=False)


def tract_label(geoid):
    """Census tract number from a GEOID: 06073016704 -> 167.04, 06073005500 -> 55."""
    num, suffix = int(geoid[5:9]), geoid[9:11]
    return str(num) if suffix == "00" else f"{num}.{suffix}"


def movers(tracts, old, new, juris):
    """Map and list how each tract's composite moves from the live viewer to group-balanced."""
    svi = tracts["RPL_THEMES"] * (100 if tracts["RPL_THEMES"].max() <= 1 else 1)
    d = pd.DataFrame({
        "GEOID": tracts["GEOID"], "tract": tracts["GEOID"].map(tract_label),
        "composite now": old["C"], "composite new": new["C"], "change": new["C"] - old["C"],
        "sensitivity now": old["S"], "sensitivity new": new["S"],
        "SVI pctile": svi.round(0), "age 65+ %": tracts["EP_AGE65"].round(1),
    })
    pts = gpd.GeoDataFrame(d[["GEOID"]], geometry=tracts.geometry.to_crs(3310).centroid.to_crs(4326), crs=4326)
    place = gpd.sjoin(pts, juris[["NAME", "geometry"]], predicate="within").drop_duplicates("GEOID")
    d["place"] = d["GEOID"].map(place.set_index("GEOID")["NAME"]).fillna("Unincorporated")

    print(f"\nComposite change, group-balanced minus live viewer (percentile points), {len(d)} tracts:")
    print(f"  up >20: {(d.change > 20).sum()}, down >20: {(d.change < -20).sum()}, "
          f"median |change|: {d.change.abs().median():.1f}")
    print(f"  rank corr of change with age 65+: {spearmanr(d.change, d['age 65+ %'])[0]:.2f}, "
          f"with SVI: {spearmanr(d.change, d['SVI pctile'])[0]:.2f}")
    cols = ["tract", "place", "composite now", "composite new", "change", "sensitivity now",
            "sensitivity new", "SVI pctile", "age 65+ %"]
    for label, part in (("rise", d.nlargest(10, "change")), ("fall", d.nsmallest(10, "change"))):
        print(f"\nTop 10 {label}s:")
        print(part[cols].round(1).to_string(index=False))
    by_place = d.groupby("place").agg(tracts=("change", "size"), mean_change=("change", "mean"))
    print("\nMean change by place (10+ tracts):")
    print(by_place[by_place.tracts >= 10].sort_values("mean_change").round(1).to_string())

    geo = gpd.read_file(TRACTS_PATH)
    if "ALAND" in geo.columns:
        geo = geo[geo["ALAND"].astype(float) > 0]
    geo = geo[["GEOID", "geometry"]].merge(d, on="GEOID").to_crs(3310)
    vmax = float(np.ceil(d.change.abs().max() / 10) * 10)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.2, 3.3), gridspec_kw={"width_ratios": [1.2, 1]})
    geo.plot(column="change", cmap="RdBu_r", vmin=-vmax, vmax=vmax, ax=ax1,
             edgecolor="white", linewidth=0.1, rasterized=True)
    ax1.set_axis_off()
    sm = mpl.cm.ScalarMappable(mpl.colors.Normalize(-vmax, vmax), "RdBu_r")
    fig.colorbar(sm, ax=ax1, shrink=0.8, label="Change in composite (percentile points)")
    sc = ax2.scatter(d["composite now"], d["composite new"], c=d["SVI pctile"], cmap="viridis",
                     s=6, linewidths=0, rasterized=True)
    ax2.plot([0, 100], [0, 100], color="0.6", lw=0.8)
    ax2.set(xlim=(0, 100), ylim=(0, 100), aspect="equal",
            xlabel="Composite, current viewer (percentile)", ylabel="Composite, group-balanced (percentile)")
    fig.colorbar(sc, ax=ax2, shrink=0.8, label="Overall SVI (percentile)")
    for ax, lab in ((ax1, "(a)"), (ax2, "(b)")):
        ax.text(0.0, 1.0, lab, transform=ax.transAxes, fontweight="bold", va="top", ha="left")
    fig.savefig(FIG_PATH)
    print(f"\nSaved {FIG_PATH}")


def main():
    tracts = load_data().reset_index(drop=True)
    juris = gpd.read_file(JURIS_PATH).to_crs(4326)
    e, _ = exposure_score(tracts)
    sens = [k for k in ORDER if k in DEFAULT_ON["sensitivity"]]
    adap = [k for k in ORDER if k in DEFAULT_ON["adaptive"]]
    runs = {
        "live viewer (PCA)": score(tracts, e, pillar_pca(tracts, "sensitivity", sens), pillar_pca(tracts, "adaptive", adap)),
        "hero figure (PCA)": score(tracts, e, pillar_pca(tracts, "sensitivity", DEFAULT_ON["sensitivity"]),
                                   pillar_pca(tracts, "adaptive", DEFAULT_ON["adaptive"])),
        "group-balanced": score(tracts, e, group_balanced(tracts, "sensitivity", sens), group_balanced(tracts, "adaptive", adap)),
    }
    new = runs["group-balanced"]
    top = lambda r: set(r.index[r["C"] >= r["C"].quantile(0.9)])
    rows = {}
    for name, r in runs.items():
        rows[name] = {
            "S vs SVI (rank corr)": spearmanr(r["S"], tracts["RPL_THEMES"])[0],
            "S vs Age 65+ (rank corr)": spearmanr(r["S"], tracts["EP_AGE65"])[0],
            "A vs group-balanced A": spearmanr(r["A"], new["A"])[0],
            "C vs group-balanced C": spearmanr(r["C"], new["C"])[0],
            "top-10% tracts shared with new": len(top(r) & top(new)) / len(top(new)),
            "tracts moving >20 pts vs new": int((abs(r["C"] - new["C"]) > 20).sum()),
            **{f"driver: {d}": int((r["driver"] == d).sum()) for d in ("exposure", "sensitivity", "adaptive")},
        }
    pd.set_option("display.width", 160)
    print(f"Default selection, {len(tracts)} tracts\n")
    print(pd.DataFrame(rows).round(2).to_string())

    cities = {n: city_ranks(r, tracts, juris) for n, r in runs.items()}
    order = cities["group-balanced"].index
    tab = pd.DataFrame({n: c.rank(ascending=False).reindex(order).astype(int) for n, c in cities.items()})
    tab["new score"] = cities["group-balanced"].round(1)
    print("\nCities ranked by population-weighted composite (1 = highest risk), new order:")
    print(tab.to_string())

    movers(tracts, runs["live viewer (PCA)"], new, juris)


if __name__ == "__main__":
    main()
