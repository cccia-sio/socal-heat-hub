"""The composite is a COMMITTED artifact: only Build writes it.

Picking a heat mode used to call compute(), which silently re-ran all three
pillars and rewrote every tract's _comp. The map redrew the instant you touched
the radio, so it looked like the composite was live-calculating itself and there
was no way to tell that a rebuild had happened at all — you couldn't distinguish
"this is the composite I built" from "this is a composite the app built for me".

Meanwhile toggling a Sensitivity or Adaptive variable did the *opposite*: it
never recomputed and never said so, so the composite just went quietly stale.

So the rule, in both directions:

    * compute() is the ONLY thing that may write _comp / the pillar scores.
    * Every change to an input marks the composite stale and highlights Build.
    * Previewing a heat mode reads its score live and writes nothing.
    * A scenario switch re-scores the COMMITTED build under the new scenario.
      It used to call a bare compute(), which quietly applied any pending
      variable or heat-mode changes and cleared the stale flag.
    * Anything that describes or re-scores the build (radar, detail drawer,
      tract PDF, export manifest, scenario compare) reads the settings saved on
      `results`, never the live panel. While the composite is stale the two
      differ, and reading the panel labels last build's scores with this
      build's heat mode and variables.
"""

import re
import sys

import pytest


def test_selecting_a_heat_mode_does_not_rebuild_the_composite(js_code):
    """The headline regression. selectHeatMode() must never call compute()."""
    src = js_code("selectHeatMode")
    assert not re.search(r"\bcompute\s*\(\s*\)", src), (
        "selectHeatMode() calls compute() again. Picking a heat mode then silently "
        "rewrites every tract's composite, so the map looks like it is "
        "live-calculating and the user cannot tell a rebuild happened. It must "
        "preview the mode and mark the composite stale instead."
    )
    assert "previewHeatMode()" in src, "selectHeatMode() no longer previews the picked mode."
    assert "markCompositeStale()" in src, (
        "selectHeatMode() no longer marks the composite stale, so the Build button "
        "won't tell the user their choice isn't in the map yet."
    )


def test_variable_toggles_mark_the_composite_stale(js_code):
    """The opposite bug: these never recomputed and never said so."""
    for fn in ("tog", "togPillar"):
        assert "markCompositeStale()" in js_code(fn), (
            f"{fn}() changes the enabled variables without marking the composite stale. "
            "The map would keep showing a composite built from a different variable set, "
            "with nothing on screen saying so."
        )


def test_build_is_the_only_writer_of_the_composite(viewer_html_text):
    """`_comp` is assigned in exactly one place: compute()."""
    writers = [
        ln.strip()
        for ln in viewer_html_text.splitlines()
        if re.search(r"\bpr\._comp\s*=(?!=)", ln) and not ln.lstrip().startswith("//")
    ]
    assert len(writers) == 1, (
        f"_comp is written in {len(writers)} places: {writers}. The composite must only "
        "ever be written by compute(), or it can change without the user pressing Build."
    )


def test_building_clears_the_stale_flag(js_code):
    src = js_code("compute")
    assert "compositeStale=false" in src.replace(" ", ""), (
        "compute() no longer clears the stale flag, so the Build button would stay "
        "amber forever after the first change."
    )
    assert "syncBuildBtn()" in src, "compute() no longer refreshes the Build button."


def test_building_commits_the_heat_mode_preview(js_code):
    """After Build the composite must actually appear — the thing the user asked for.

    Without this the map stays on the heat-mode preview after a rebuild, still
    captioned "click Build to fold this into the composite", and the composite
    never pops up.
    """
    src = js_code("compute")
    assert re.search(r'curLayer\s*===?\s*"heatmode"\s*\)\s*curLayer\s*=\s*"composite"', src), (
        "compute() no longer switches out of the heat-mode preview, so clicking Build "
        "leaves the user staring at the preview instead of the composite they just built."
    )


def test_heat_mode_preview_is_read_only(js_code):
    """The preview must not write pillar scores — that's what made it look auto-built.

    It reads expModeScores() (the same score that becomes Heat Exposure on Build),
    so what you preview is what you get, but nothing is persisted to the features.
    """
    src = js_code("previewHeatMode")
    assert "expModeScores()" in src, (
        "previewHeatMode() no longer reads the live per-mode score, so the preview may "
        "not match what Build will actually produce."
    )
    for written in ("_exposure", "_comp", "_sensitivity", "_adaptive"):
        assert not re.search(rf"\.{written}\s*=", src), (
            f"previewHeatMode() writes {written} onto the features. Previewing must not "
            "mutate the committed composite — that is the bug this whole flow removed."
        )


def test_preview_layer_does_not_read_the_stale_pillar_score(js_code):
    """The 'heatmode' layer must colour from expModeScores(), not pr._exposure.

    pr._exposure belongs to the last build and may be a completely different mode,
    so reading it would show the OLD mode's map under the NEW mode's name.
    """
    src = js_code("fcolor")
    branch = re.search(r'if\(curLayer==="heatmode"\)\{(.*?)\}\s*if\(curLayer==="composite"', src, re.S)
    assert branch, "fcolor() has no 'heatmode' preview branch."
    body = branch.group(1)
    assert "expModeScores()" in body, (
        "the heat-mode preview layer no longer reads expModeScores()."
    )
    assert "_exposure" not in body, (
        "the heat-mode preview colours from pr._exposure, which is the LAST BUILD's "
        "pillar score — very possibly a different heat mode. It would show the old "
        "map under the new mode's name."
    )


def test_stale_state_is_visible_on_the_button(js_code, viewer_html_text):
    """A silent stale flag is no better than a silent rebuild."""
    src = js_code("syncBuildBtn")
    assert "needs-build" in src, "syncBuildBtn() no longer toggles the stale class."
    assert "Rebuild" in src, (
        "the Build button no longer relabels when stale, so nothing tells the user "
        "their pending changes aren't in the map."
    )
    assert "#compute-btn.needs-build{" in viewer_html_text, (
        "the .needs-build style rule is gone — the button would relabel but look "
        "identical, which is the failure mode this whole feature exists to prevent."
    )


# ── The build's own settings ────────────────────────────────────────────────
# The panel (heatMode, enabled) is what the user is editing; results.settings is
# what the map was built from. After any unbuilt change they disagree.


def test_build_saves_the_settings_it_scored(js_code):
    src = js_code("compute")
    assert re.search(r"\.settings\s*=\s*settings", src), (
        "compute() no longer saves the settings it scored on `results`, so nothing "
        "can tell which heat mode and variables the map was built from."
    )
    assert re.search(r"exposureScore\(\s*settings\.heatMode\s*,\s*settings\.count\s*\)", src), (
        "compute() scores exposure from something other than the settings it saves."
    )


def test_build_clears_the_previous_builds_pillar_fields(js_code):
    """A pillar left out of a rebuild used to keep its old score on every tract.

    compute() skips pillars with no variables, so `_sensitivity` and its PCs from
    the last build survived, and the radar, detail drawer, compare views and tract
    PDF went on showing them next to a composite that no longer included them.
    """
    assert re.search(r"delete\s+pr\[", js_code("compute")), (
        "compute() no longer clears the previous build's pillar fields before "
        "writing, so an emptied pillar keeps showing its old score."
    )


def test_build_drops_a_layer_it_no_longer_produces(js_code):
    """Viewing Sensitivity Pattern 3, then rebuilding with fewer variables, drew every tract grey.

    The new build had fewer patterns, but curLayer still pointed at the old one and
    fcolor() found no `_sensitivity_pc3` to color by.
    """
    src = js_code("compute")
    fallback = [ln for ln in src.splitlines() if "pcs.length" in ln and 'curLayer="composite"' in ln]
    assert fallback, (
        "compute() no longer falls back to the composite when the active pillar "
        "layer isn't in the new build, so the map draws every tract grey."
    )
    assert src.index(fallback[0]) < src.index("drawTracts()"), (
        "compute() resets the layer after drawing; the grey map is already on screen."
    )


def test_scenario_switch_rescores_the_committed_build(js_code):
    src = js_code("setScenario")
    assert not re.search(r"\bcompute\(\s*\)", src), (
        "setScenario() calls a bare compute() again. That is a Build: it applies "
        "pending checkbox and heat-mode changes and clears the stale flag, so the "
        "scenario buttons become a hidden 'apply'."
    )
    assert re.search(r"compute\(\s*results\.settings\s*\)", src), (
        "setScenario() no longer re-scores the committed build under the new scenario."
    )


def test_scenario_switch_redraws_the_heat_mode_preview(js_code):
    """Before any Build, a scenario switch during a heat-mode preview left the old scenario on the map."""
    lines = [ln for ln in js_code("setScenario").splitlines() if "drawTracts()" in ln]
    assert any("heatmode" in ln for ln in lines), (
        "setScenario() doesn't redraw the heat-mode preview, so the scenario "
        "buttons change while the map stays on the previous scenario."
    )


def test_rescoring_leaves_the_stale_flag_alone(js_code):
    """Re-scoring for a new scenario doesn't apply the panel, so it isn't a Build."""
    src = js_code("compute")
    assert re.search(r"if\(\s*!rescore\s*\)\s*compositeStale\s*=\s*false", src), (
        "compute() clears the stale flag on a scenario re-score too, hiding the "
        "user's pending changes."
    )


@pytest.mark.parametrize(
    "fn",
    [
        "dtPillarKeys",
        "openDetailDrawer",
        "_tractPdfBuild",
        "radarSpokes",
        "radarSVG",
        "_exportManifest",
        "computeCompositeFor",
        "computeExposureFor",
        "exposureScore",
        "combinePillars",
        "_compositeInfo",
        "_combinePdfTag",
    ],
)
def test_built_scores_are_described_by_the_build_not_the_panel(js_code, fn):
    """Each of these labels or re-scores the build, so must not read the live panel.

    Build with Daytime, pick Nighttime, export: the tract PDF's exposure card was
    the daytime score under a "Nighttime heat" header, and the export manifest
    said `nighttime` above daytime `exposure_score` columns.
    """
    src = js_code(fn)
    live = [
        p
        for p in (
            r"\benabled\s*\[",
            r"heatModeDef\(\s*heatMode\s*\)",
            r"===\s*heatMode\b",
            r"\[\s*heatMode\s*\]",
            r"\bcombineMode\b",
            r"\bcntSet\b",
            r"\bheatMeasure\b",
            r"_cntPanel\(",
        )
        if re.search(p, src)
    ]
    assert not live, (
        f"{fn}() reads the live panel ({', '.join(live)}). While the composite is "
        "stale the panel no longer matches the build, so this would describe the "
        "last build's scores with settings they weren't built from. Read "
        "_builtSettings() instead."
    )


# ── The composite is a percentile ───────────────────────────────────────────
# Everything else in the tool is a county percentile and the guide says the
# index is one. A plain mean of three percentiles isn't: it bunches around 50
# and a "75" was really the 99th percentile.


def test_composite_is_ranked_not_just_averaged(js_code):
    assert re.search(r"pctRank\(\s*avg\s*\)", js_code("combinePillars")), (
        "combinePillars() writes the raw mean of the pillar scores as the composite. "
        "It must percentile-rank the means across the county, or a composite of 75 "
        "isn't the 75th percentile the guide promises."
    )


# ── Advanced Settings: how the pillars combine ──────────────────────────────
# Average stays the default. Exposure x Vulnerability multiplies the percentiles;
# Degree-days x Vulnerability multiplies the degree-days above a threshold (not a
# rank, not a day count) and is not re-ranked, so it rises when a scenario warms. (A geometric mean and a
# CalHeatScore-threshold formula were tried and removed: the first duplicated the
# Average, the second compared air temperature with ZIP-level heat-index
# thresholds.)


def _combine_modes(viewer_html_text):
    block = viewer_html_text[viewer_html_text.index("var COMBINE_MODES") :]
    block = block[: block.index("\n};")]
    return re.findall(r"^\s{2}(\w+):\{label:", block, re.M)


def test_every_combine_option_is_scored(viewer_html_text, js_code):
    modes = _combine_modes(viewer_html_text)
    assert set(modes) == {"average", "product", "raw"}, (
        f"COMBINE_MODES lists {modes}; expected Average, Exposure x Vulnerability and "
        "Degree-days x Vulnerability."
    )
    src = js_code("combinePillars")
    for how in ("product", "raw"):
        assert f'"{how}"' in src, (
            f"combinePillars() has no branch for {how}, so picking it silently builds "
            "the Average."
        )


@pytest.mark.parametrize("fn", ["_compositeInfo", "_advBuild"])
def test_combine_info_bubbles_show_the_equation(js_code, fn):
    assert "_combineEq(" in js_code(fn), (
        f"{fn}() describes the combine formula without its equation."
    )


@pytest.mark.parametrize("fn", ["compute", "computeCompositeFor"])
def test_main_map_and_scenario_compare_combine_the_same_way(js_code, fn):
    assert "combinePillars(" in js_code(fn), (
        f"{fn}() combines the pillars itself instead of calling combinePillars(), "
        "so the main map and the scenario-compare map can disagree on the formula."
    )


def test_raw_combine_uses_degree_days_and_is_not_ranked(js_code):
    """Degree-days x Vulnerability must multiply the degree-days, not a rank or a day
    count, and skip the final rank. A rank absorbs a county-wide rise; a day count
    stops rising once nearly every day is over the threshold (half the coastal
    tracts with 6 F of summer warming)."""
    src = js_code("combinePillars")
    branch = src[src.index('how==="raw"') :]
    branch = branch[: branch.index("return") + branch[branch.index("return"):].index(";")]
    assert "_cntVals(st.heatMode,st.count,_cntDegDays)" in branch.replace(" ", ""), (
        "The raw combine doesn't read the build's degree-days."
    )
    assert "pctRank" not in branch, (
        "The raw combine percentile-ranks its result, which absorbs any county-wide "
        "increase in hot days."
    )


def test_degree_days_are_the_area_under_the_count_curve(project_root):
    """Each day adds how far it went over the threshold. The tool only has counts at
    whole degrees, so it takes the area under that curve; the hero-figure port must
    match the exact sum, and a warming of d C must act as a threshold d*9/5 F lower."""
    np = pytest.importorskip("numpy")
    sys.path.insert(0, str(project_root / "scripts"))
    pytest.importorskip("build_diy_pca_viewer", reason="needs the socal-heat env (geopandas, xarray)")
    from build_hero_figure import degree_days_at

    temps = np.random.default_rng(0).normal(80, 8, size=(3, 184))
    t0, t1 = 55, 115
    curves = np.array([[(row >= t).sum() for t in range(t0, t1 + 1)] for row in temps], float)
    thr = np.array([65.8, 79.0, 90.0])
    for warm_c in (None, np.full(3, 2.0)):
        shift = 0 if warm_c is None else 2.0 * 9 / 5
        exact = np.clip(temps + shift - thr[:, None], 0, None).sum(axis=1)
        got = degree_days_at(curves, thr, t0, warming_c=warm_c)
        np.testing.assert_allclose(got, exact, rtol=0.03)


def test_raw_combine_needs_days(js_code):
    assert re.search(r'"raw".*st\.count', js_code("_combineUsed")), (
        "_combineUsed() allows Degree-days x Vulnerability on temperature levels; a "
        "temperature has no zero, so the product is meaningless."
    )
    for fn in ("selectHeatMode", "setMeasure"):
        assert "combineMode" in js_code(fn), (
            f"{fn}() can leave Degree-days x Vulnerability selected after days stop being measured."
        )


def test_season_lengths_come_from_the_build(viewer_html_text):
    assert '"season_days":{"mayoct":184,"novapr":181,"year":365}' in viewer_html_text, (
        "COUNTS lacks the season lengths the raw combine divides by."
    )


def test_raw_combine_is_colored_on_its_own_scale(js_code):
    """Degree-days x Vulnerability has no fixed top, so it can't share the 0-100
    ramp. It is colored from 0 to today's highest tract."""
    assert "res.compMax=_compScaleMax(settings)" in js_code("compute").replace(" ", ""), (
        "compute() doesn't record the Degree-days x Vulnerability color scale."
    )
    assert "curScenario='present'" in js_code("_compScaleMax"), (
        "The color scale must come from present day, or a scenario rescales it and "
        "warming no longer shows as darker."
    )
    for fn in ("fcolor", "renderScnCompareSide"):
        assert "_compT(" in js_code(fn), f"{fn}() colors the composite on the 0-100 ramp."


def test_average_is_the_default_combine(viewer_html_text):
    assert re.search(r'var combineMode\s*=\s*"average"', viewer_html_text), (
        "The viewer no longer opens on the Average combine. The default index, the "
        "hero figure and every published number assume the average."
    )


def test_combine_choice_is_part_of_the_build_settings(js_code):
    src = js_code("_panelSettings").replace(" ", "")
    assert "combine:combineMode" in src, (
        "_panelSettings() doesn't record the combine formula, so a scenario re-score "
        "or an export can't tell which formula the committed build used."
    )


@pytest.mark.parametrize("fn", ["setCombine", "setMeasure", "setCnt"])
def test_advanced_changes_mark_the_composite_stale(js_code, fn):
    src = js_code(fn)
    assert "markCompositeStale()" in src, (
        f"{fn}() changes how the composite is scored without marking it stale."
    )
    assert not re.search(r"\bcompute\s*\(", src), (
        f"{fn}() rebuilds the composite. Only Build may write it."
    )


def test_export_records_the_combine_formula(js_code):
    assert "composite_formula" in js_code("_exportManifest"), (
        "The export manifest doesn't record the combine formula, so composite_risk "
        "can't be reproduced from the file."
    )
    assert "composite formula" in js_code("_dictionaryToCSV"), (
        "The data dictionary header doesn't state the combine formula."
    )


# ── Days above a threshold ──────────────────────────────────────────────────
# Daytime and Nighttime heat can be measured as days (nights) per season at or
# above a threshold the user picks (the San Diego zone thresholds or one
# temperature), read off per-tract curves. Set in Advanced Settings; the heat-mode
# list stays one radio per hazard.


def test_heat_mode_list_is_one_radio_per_hazard(viewer_html_text):
    m = re.search(r"var HEAT_MODES\s*=\s*(\[.*?\]);", viewer_html_text)
    assert m, "HEAT_MODES not found."
    keys = re.findall(r'"key":\s*"(\w+)"', m.group(1))
    assert keys == ["daytime", "nighttime", "wbgt", "surface"], (
        f"HEAT_MODES is {keys}. Counting days above a threshold is a way to measure "
        "Daytime or Nighttime heat (Advanced Settings), not a hazard of its own."
    )


def test_count_setting_is_part_of_the_build_settings(js_code):
    src = js_code("_panelSettings").replace(" ", "")
    assert "count:_cntPanel()" in src, (
        "_panelSettings() doesn't record the days-above-threshold setting, so a "
        "scenario re-score after moving the slider would score the new threshold "
        "under the old build."
    )


@pytest.mark.parametrize(
    "fn,arg",
    [("compute", "settings.count"), ("computeCompositeFor", "st.count"), ("computeExposureFor", "st.count")],
)
def test_scoring_uses_the_builds_count_setting(js_code, fn, arg):
    assert re.search(rf"exposureScore\([^)]*,\s*{re.escape(arg)}\s*\)", js_code(fn)), (
        f"{fn}() scores without the build's count setting ({arg}); it would use "
        "whatever the panel shows now."
    )


def test_radar_reads_the_builds_measure(js_code):
    assert "expModeScores(bs)" in js_code("radarSpokes"), (
        "radarSpokes() scores the built heat mode with the panel's measure, so its "
        "spoke stops matching the Heat Exposure score while the composite is stale."
    )


def test_counts_shift_the_threshold_not_the_count(js_code):
    """A warming of d moves the threshold down by d; adding d to a day count is wrong."""
    assert "_CNT_BY_VAR[varKey]" in js_code("getDeltaArr"), (
        "getDeltaArr() treats day counts like a temperature, adding degrees to a count."
    )
    assert "t-=d[i]*9/5" in js_code("_cntVals").replace(" ", ""), (
        "_cntVals() no longer lowers the threshold by the tract's warming (deg F)."
    )


def test_zone_thresholds_come_from_the_build(viewer_html_text):
    found = re.findall(r'"var":"(\w+)",[^{]*"zone_th":\{([^}]*)\}', viewer_html_text)
    assert dict(found) == {
        "hot_days": '"7":73,"10":79,"14":90,"15":90',
        "warm_nights": '"7":65.8,"10":63.5,"14":60.1,"15":60.1',
    }, (
        f"Zone thresholds changed ({found}). They are Guirguis et al. 2018 (daily "
        "highs) and McElroy et al. 2020 (overnight lows); change them only with a new source."
    )


def test_count_settings_live_in_advanced_settings(js_code):
    """The heat-mode list stays one radio per mode; the threshold and season are advanced."""
    assert "_cntOptsHTML(" not in js_code("buildUI"), (
        "The threshold controls are back under the heat-mode list. They belong in "
        "Advanced Settings; the mode list is one radio per mode."
    )
    assert "_cntOptsHTML(" in js_code("syncCountUI"), (
        "Advanced Settings no longer renders the threshold controls."
    )
    assert 'name="measure"' in js_code("_advBuild"), (
        "Advanced Settings has no levels / days choice."
    )
