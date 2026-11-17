"""Preview how the default map changes if Sensitivity and Adaptive Capacity are
scored by group-balanced averaging instead of PCA. Decision analysis, not a build step.

Group-balanced: z-score each selected variable, point it toward the pillar's
direction, average within its sidebar group, then average the groups and
percentile-rank. Compared against the live viewer's PCA scoring (variables in
sidebar order, so Age 65+ anchors Sensitivity) and the hero figure's (SVI first).

Run: /opt/anaconda3/envs/socal-heat/bin/python scripts/compare_pillar_weighting.py
"""
import logging
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
logging.disable(logging.INFO)
from build_diy_pca_viewer import JURIS_PATH, VARIABLES, load_data  # noqa: E402
from build_hero_figure import (  # noqa: E402
    DEFAULT_ON, combine_composite, exposure_score, pct_rank, pillar_pca, polarity_map, zscore,
)

GROUP = {v[0]: v[3] for v in VARIABLES}
ORDER = [v[0] for v in VARIABLES]


def group_balanced(df, pid, keys):
    """Mean of group means of direction-aligned z-scores, percentile-ranked."""
    pol, risk = polarity_map(), pid == "sensitivity"
    z = pd.DataFrame({k: zscore(df[k].to_numpy(float)) * (1 if pol[k] == risk else -1) for k in keys})
    return pct_rank(z.T.groupby([GROUP[k] for k in keys]).mean().T.mean(axis=1).to_numpy())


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


if __name__ == "__main__":
    main()
