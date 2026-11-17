"""Population Sensitivity and Adaptive Capacity are group-balanced averages.

They used to be a variance-weighted blend of principal components, each pointed
at a reference variable. On the default Sensitivity pair (Overall SVI, Age 65+,
correlated -0.22) the one retained component is their difference, and with the
reference variable off the pair, the viewer anchored it to Age 65+: Sensitivity
ran opposite to SVI (rank correlation -0.82), and the hero figure, anchored to
SVI, ran opposite to the viewer. With every variable on, the blend also let some
variables count against their own pillar and let the largest correlated group
drive most of the score.

Now each selected variable is z-scored and pointed toward its pillar, averaged
within its sidebar group, and the groups are averaged, so every variable pushes
its pillar the right way and each group counts once. PCA only feeds the Primary
Spatial Patterns layers.
"""
import json
import re
import sys

import pytest


@pytest.fixture(scope="module")
def hero(project_root):
    sys.path.insert(0, str(project_root / "scripts"))
    pytest.importorskip("build_diy_pca_viewer", reason="needs the socal-heat env (geopandas, xarray)")
    import build_hero_figure

    return build_hero_figure


def test_viewer_scores_pillars_by_group_balanced_average(js_code):
    src = js_code("pillarPCA").replace(" ", "")
    assert "wt[j]=1/(gs.length*js.length)" in src, (
        "pillarPCA() doesn't weight each variable by 1 / (groups x variables in its group)."
    )
    assert "scores:pctRank(score)" in src, "pillarPCA() doesn't rank the group-balanced score."
    assert "wts[k]/ws" not in src, "pillarPCA() still scores the pillar as a PCA blend."


def test_radar_spokes_follow_the_score_weights(js_code):
    assert "R.weights" in js_code("radarImportance"), (
        "The radar picks its spokes by PCA loading, not by the weights the score uses."
    )


def test_hero_pillar_score_is_the_group_balanced_average(hero):
    np = pytest.importorskip("numpy")
    pd = pytest.importorskip("pandas")
    rng = np.random.default_rng(0)
    # Two SVI-group variables and one Sociodemographics variable.
    keys = ["RPL_THEMES", "RPL_THEME1", "EP_AGE65"]
    df = pd.DataFrame(rng.normal(size=(200, 3)), columns=keys)
    z = (df - df.mean()) / df.std(ddof=1)
    expected = hero.pct_rank((((z["RPL_THEMES"] + z["RPL_THEME1"]) / 2 + z["EP_AGE65"]) / 2).to_numpy())
    np.testing.assert_allclose(hero.pillar_score(df, "sensitivity", keys), expected)


def test_default_sensitivity_rises_with_svi_and_with_age(viewer_html_text, hero):
    pd = pytest.importorskip("pandas")
    stats = pytest.importorskip("scipy.stats")
    m = re.search(r"\bvar GJ\s*=\s*", viewer_html_text)
    gj = json.JSONDecoder().raw_decode(viewer_html_text, m.end())[0]
    df = pd.DataFrame([f["properties"] for f in gj["features"]])
    s = hero.pillar_score(df, "sensitivity", hero.DEFAULT_ON["sensitivity"])
    for key in ("RPL_THEMES", "EP_AGE65"):
        rho = stats.spearmanr(s, df[key])[0]
        assert rho > 0.3, f"Default Sensitivity runs against {key} (rank correlation {rho:.2f})."
