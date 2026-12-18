"""Average composite risk over a city or a hand-picked set of tracts.

Clicking a city shows its average in the city-focus bar; "Average with other
tracts" in a tract popup (or "Adjust tracts" in that bar) starts a selection
mode where clicks add or drop tracts. It sits beside compare-two-tracts, so the
two modes have to hand clicks off cleanly.
"""

import re


def test_stats_report_weighted_and_simple_means(js_code):
    """Planners average popup scores by hand (simple); residents weight by population."""
    src = js_code("_areaStats")
    assert "E_TOTPOP" in src, "_areaStats() no longer weights by tract population."
    assert "wmean:wsum?wv/wsum:null" in src, (
        "The weighted mean must divide by the population of the scored tracts only."
    )
    assert ",mean:n?sum/n:null" in src, "The simple mean must divide by the scored tract count."


def test_city_bar_shows_the_average(js_code):
    assert "_refreshAreaStats()" in js_code("focusCity")


def test_averages_follow_a_rebuild(js_code):
    """compute() and a scenario switch both redraw through drawTracts()."""
    assert "_refreshAreaStats()" in js_code("drawTracts")


def test_select_mode_takes_tract_clicks_without_a_popup(js_code):
    src = js_code("drawTracts")
    assert "if(selectMode){" in src and "toggleSelTract(fi)" in src
    assert src.index("if(selectMode){") < src.index("_fitPopupToMobileMap("), (
        "The selection branch must run before the popup is prepared."
    )
    assert "_setTractPopups(false)" in src, (
        "A rebuild during selection binds fresh popups; they have to come off again."
    )
    assert "_setTractPopups(false)" in js_code("startSelect")
    assert "_setTractPopups(true)" in js_code("endSelect")


def test_selection_outline_never_takes_clicks(js_code):
    src = js_code("_redrawSelLayer")
    assert src.count("interactive:false") == 2, "Both outline layers (halo and line) must ignore clicks."
    assert "pointerEvents='none'" in src


def test_data_layers_let_selection_clicks_through(viewer_html_text, js_code):
    """Tract-level Data Layers draw above the tracts and would take every click."""
    assert "#map.selecting .leaflet-landuse-pane .leaflet-interactive{pointer-events:none}" in viewer_html_text
    assert "classList.add('selecting')" in js_code("startSelect")
    assert "classList.remove('selecting')" in js_code("endSelect")


def test_popup_button_adds_to_a_running_selection(js_code):
    """The address-search popup still shows the button while a selection is open."""
    assert "if(!selectMode)selIdx={};" in js_code("startSelect")
    assert "lyr._selPopup" in js_code("_addrPopupContent"), (
        "Address search during selection lost the tract popup (popups are parked)."
    )


def test_modes_are_exclusive(js_code):
    assert "endSelect()" in js_code("startCompare")
    assert "cancelCompare()" in js_code("startSelect")


def test_outline_layers_forward_clicks_to_tracts(viewer_html_text):
    """City and tribal outlines sit above the tracts and swallow their clicks."""
    for maker in ("makeJurisHL", "makeTribalHL"):
        start = viewer_html_text.index(f"function {maker}(")
        body = viewer_html_text[start : viewer_html_text.index("bindTooltip", start)]
        assert "if(selectMode){" in body and "_tractIdxAt(e.latlng)" in body, (
            f"{maker}() no longer forwards clicks to the tract in selection mode."
        )


def test_escape_ends_selection(viewer_html_text):
    m = re.search(r"else if\(compareMode==='awaiting'\)\{cancelCompare\(\);\}\s*(//[^\n]*\n\s*)?"
                  r"else if\(selectMode\)\{if\(([^)]*)\)endSelect\(\);\}", viewer_html_text)
    assert m, "ESC no longer ends selection mode."
    assert "!_escElsewhere" in m.group(2) and "!e.defaultPrevented" in m.group(2), (
        "Esc that closes a dialog or the address suggestions must not also drop the selection."
    )
    for dialog in ("#detail-modal.open", "#pdf-modal.open", "#export-modal.open",
                   "#welcome-modal.open", "#tour-overlay.open"):
        assert dialog in viewer_html_text, f"_escElsewhere no longer checks {dialog}."


def test_bars_stay_clear_of_the_legend_and_logos(viewer_html_text, js_code):
    assert "@media (max-width:1599px){#city-focus-bar,#select-banner{top:90px}}" in viewer_html_text
    fit = js_code("_fitPopupToMobileMap")
    assert "'#city-focus-bar,#select-banner'" in fit and "bot=Math.min(bot,r.top-mr.top)" in fit, (
        "On phones both bars sit at the bottom; popups have to stay above them."
    )


def test_info_bubble_bold_text_stays_readable(viewer_html_text):
    """`.cf-stats b` also matched <b> inside the dark info bubble."""
    assert ".cf-stats>span>b{" in viewer_html_text and ".cf-stats b{" not in viewer_html_text


def test_popup_and_city_bar_start_selection(viewer_html_text):
    assert "startSelect([" in viewer_html_text, "Tract popup lost its selection button."
    assert 'onclick="selectCityTracts()"' in viewer_html_text, (
        "City-focus bar lost its Adjust tracts button."
    )


# ── Exported PDF ────────────────────────────────────────────────────────────
# The city bar and the selection banner both export the two-map risk PDF; it
# has to carry the same averages the bar shows and list the tracts behind them.


def test_city_pdf_averages_the_city_tracts(js_fn):
    assert "_jurisTractIdxs(" in js_fn("downloadCityPdf")


def test_selection_pdf_is_cut_to_the_selected_tracts(js_code):
    assert "tracts:idxs" in js_code("downloadSelectionPdf")
    assert "tracts:o.tracts" in js_code("_areaPdf"), "_areaPdf() drops the selection before the map capture."
    assert "clipFeats=opts.tracts.map(" in js_code("_captureStudyAreaMap"), (
        "_captureStudyAreaMap() ignores a tract selection; the PDF would show the county."
    )


def test_pdf_prints_the_averages_and_lists_the_tracts(js_fn):
    src = js_fn("_heroPdfTwoPanel")
    assert "_areaStats(opts.idxs)" in src, "The risk PDF no longer prints the averages."
    assert "addPage()" in src and "GEOID" in src, "The risk PDF no longer lists the tracts averaged."
    assert src.count("footer();") >= 3, "Every page needs the citation footer."
