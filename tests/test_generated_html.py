"""Structural checks on the generated viewer HTML.

The viewer at main/heat_risk_map.html is built by scripts/build_diy_pca_viewer.py.
These tests guard against the most common ways a build can silently regress:
unreplaced placeholder tokens, missing DOM hooks, or malformed inlined JSON.
"""

import html
import json
import re

import pytest


# DOM IDs the JS code wires up. If any disappears, large parts of the viewer
# break silently. Add new entries when introducing critical new controls.
REQUIRED_DOM_IDS = [
    "map",
    "map-wrap",
    "controls",
    "legend",
    "compute-btn",
    "advanced-bar",
    "layer-select",
    "layer-buttons",
    "welcome-modal",
    "wlc-got-it",
    "wlc-close-btn",
    "compare-modal",
    "select-banner",
    "sel-stats",
    "sel-pdf-btn",
    "cf-stats",
    "export-modal",
    "pdf-modal",
    "error-bar",
]

# Variables spliced in by the build script — every name here must correspond to
# a `__<NAME>_PLACEHOLDER__` token replaced in build_diy_pca_viewer.py::main.
INLINED_JSON_VARS = [
    "GJ",
    "VM",
    "VSRC",
    "NO_EXPORT",
    "EXPORT_META",
    "DELTAS",
    "DELTA_MAP",
    "JURIS",
    "TRIBAL",
    "LST",
    "POLARITY",
]


def test_no_unreplaced_placeholders(viewer_html_text):
    """Every `__FOO_PLACEHOLDER__` token must be substituted at build time."""
    leftovers = re.findall(r"__[A-Z0-9_]+_PLACEHOLDER__", viewer_html_text)
    assert not leftovers, (
        f"Unreplaced placeholders in main/heat_risk_map.html: {sorted(set(leftovers))}. "
        "Rebuild with: python3 scripts/build_diy_pca_viewer.py"
    )


@pytest.mark.parametrize("dom_id", REQUIRED_DOM_IDS)
def test_required_dom_id_present(viewer_html_text, dom_id):
    assert f'id="{dom_id}"' in viewer_html_text, (
        f"Required DOM id '{dom_id}' missing from generated viewer."
    )


@pytest.mark.parametrize("var_name", INLINED_JSON_VARS)
def test_inlined_json_blob_parses(viewer_html_text, var_name):
    """Each `var X = ...;` payload must be valid JSON (or `null`).

    Catches the case where a build silently emits a Python repr or unquoted
    placeholder text where a JSON literal should be.
    """
    match = re.search(rf"\bvar {var_name}\s*=\s*", viewer_html_text)
    assert match, f"Variable declaration `var {var_name}` not found."
    start = match.end()

    # Allow JS literal `null` (which is also valid JSON, so json handles it).
    decoder = json.JSONDecoder()
    try:
        decoder.raw_decode(viewer_html_text, start)
    except json.JSONDecodeError as exc:
        snippet = viewer_html_text[start : start + 80].replace("\n", "\\n")
        pytest.fail(
            f"`var {var_name}` payload is not valid JSON: {exc}\n"
            f"  starts with: {snippet!r}"
        )


# Every `var X = __..._PLACEHOLDER__;` payload, i.e. everything spliced in at build.
SPLICED_VARS = INLINED_JSON_VARS + [
    "SRCNAME", "VUNITS", "NO_EXPORT_WHY", "UNINCORP", "COOLZONES", "POP",
    "DS_ENC", "DS_GEOIDS", "DS_DENS", "IMPERVIOUS", "CANOPY", "HEAT_MODES",
]


@pytest.mark.parametrize("var_name", SPLICED_VARS)
def test_inlined_data_cannot_close_its_script_tag(viewer_html_text, var_name):
    """A `</` inside spliced data ends the <script> early, so it must be escaped."""
    match = re.search(rf"\bvar {var_name}\s*=\s*", viewer_html_text)
    assert match, f"Variable declaration `var {var_name}` not found."
    _, end = json.JSONDecoder().raw_decode(viewer_html_text, match.end())
    assert "</" not in viewer_html_text[match.end() : end], (
        f"`var {var_name}` contains `</`. Pass it through _script_safe() in the build."
    )


def test_ocean_tract_is_not_in_the_viewer(viewer_html_text):
    """Tract 9901 is the Pacific Ocean (ALAND=0) and draws as a blob offshore."""
    assert "06073990100" not in viewer_html_text, (
        "The ocean tract 06073990100 is back in the viewer. The ALAND filter in "
        "load_data() must drop it."
    )


def test_viewer_html_is_nontrivial(viewer_html_path):
    """A viewer that's <100 KB almost certainly means the data splice failed."""
    size_kb = viewer_html_path.stat().st_size / 1024
    assert size_kb > 100, (
        f"main/heat_risk_map.html is only {size_kb:.0f} KB — expected >100 KB once "
        "tract data is spliced in. Did the build run with empty inputs?"
    )


def test_welcome_modal_shows_every_load(viewer_html_text):
    """The welcome popup is intentionally per-session: it opens on every page
    load with no localStorage gating, so the framing message lands each visit.

    (Replaces an older test that required a versioned WELCOME_KEY; that gating
    was removed when the popup switched to always-on-load.)
    """
    assert 'id="welcome-modal"' in viewer_html_text, (
        "welcome-modal markup missing from generated HTML."
    )
    assert "hrv-welcome-seen" not in viewer_html_text, (
        "Stale welcome-modal storage key found — the popup is now per-session "
        "(shows every load); don't reintroduce localStorage gating."
    )


def test_compare_modal_ordinals_come_from_ord(js_code):
    """The compare modal hardcoded the suffix and printed '83th' and '82th'."""
    src = js_code("openCompareModal")
    assert "'th percentile'" not in src, "openCompareModal() hardcodes 'th' again; use _ord()."
    assert "_ord(pA)" in src and "_ord(pB)" in src


def test_address_popup_is_the_tract_popup_read_on_open(js_code):
    """The address marker copied the tract popup at search time and appended a second
    "Show more info", so it showed the button twice and kept the scores from before
    any later rebuild, scenario switch or layer change.
    """
    src = js_code("_addrApplyHit")
    assert "Show more info" not in src, (
        "_addrApplyHit() adds its own 'Show more info'; the tract popup already has one."
    )
    assert "getContent()" not in src, "_addrApplyHit() snapshots the tract popup at search time."
    assert "bindPopup(function" in src.replace(" ", ""), (
        "The address marker's popup must be built when it opens, so it matches the map."
    )
    assert "getContent()" in js_code("_addrPopupContent")
    assert src.index("once('moveend'") < src.index("flyTo("), (
        "The address popup opens during the flight again; flyTo overrides its autopan "
        "and the top of the popup lands above the map."
    )


def test_sio_logo_clears_the_scale_bar(viewer_html_text):
    """At bottom:30px the SIO logo sat on the scale bar at every desktop size.

    The scale bar's top is 56 px above the map's bottom, 73 px when the satellite
    attribution wraps at 800 px. The logo card is 46 px tall, then a 10 px gap.
    """
    logo = int(re.search(r"#logo-sio\{position:absolute;bottom:(\d+)px", viewer_html_text).group(1))
    stack = int(re.search(r"#map-controls-br\{position:absolute;right:14px;bottom:(\d+)px", viewer_html_text).group(1))
    assert logo >= 73, f"#logo-sio sits at bottom:{logo}px, on top of the scale bar."
    assert stack >= logo + 56, f"#map-controls-br (bottom:{stack}px) overlaps the SIO logo."


def test_copy_citation_copies_the_citation_shown(viewer_html_text, js_fn):
    """The sidebar's Copy button must copy the citation on screen, not a second hand-kept copy."""
    assert 'id="cite-text"' in viewer_html_text
    assert 'id="cite-copy-btn"' in viewer_html_text
    assert "getElementById('cite-text')" in js_fn("copyCitation")


def test_one_citation_everywhere(viewer_html_text, js_fn):
    """The sidebar, every exported row, the data dictionary, and all three PDFs cite the same thing."""
    m = re.search(r'<p id="cite-text">(.*?)</p>', viewer_html_text, re.S)
    assert m, "sidebar #cite-text missing"
    shown = " ".join(html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).split())
    m = re.search(r"\bvar EXPORT_META\s*=\s*", viewer_html_text)
    meta, _ = json.JSONDecoder().raw_decode(viewer_html_text, m.end())
    assert meta["citation"] == shown, "Download Data rows cite something other than the sidebar"
    for fn in ("_heroPdf", "_heroPdfTwoPanel", "_tractPdfBuild"):
        assert "EXPORT_META.citation" in js_fn(fn), f"{fn}() PDF footer carries no citation"
    assert "man.citation" in js_fn("_dictionaryToCSV"), "data dictionary header carries no citation"


# ── Median-filled values ────────────────────────────────────────────────────
# load_data() fills a variable a source left blank for a tract with the county
# median, so the tract can still be scored. Those medians used to read as the
# tract's own data in the detail panel and the download.


def _decode_var(viewer_html_text, name):
    m = re.search(rf"\bvar {name}\s*=\s*", viewer_html_text)
    return json.JSONDecoder().raw_decode(viewer_html_text, m.end())[0]


def test_every_tract_records_its_median_filled_variables(viewer_html_text):
    props = [f["properties"] for f in _decode_var(viewer_html_text, "GJ")["features"]]
    keys = {v["key"] for v in _decode_var(viewer_html_text, "VM")}
    assert all("_imputed" in p for p in props), (
        "Some tracts lack the _imputed list load_data() records before the median fill."
    )
    named = {k for p in props for k in p["_imputed"].split(";") if k}
    assert named, "No tract lists a median-filled variable, but several sources leave tracts blank."
    assert named <= keys, f"_imputed names keys that aren't variables: {sorted(named - keys)}"


def test_detail_panel_and_download_flag_median_filled_values(viewer_html_text, js_code):
    assert "_isImputed(" in js_code("openDetailDrawer"), (
        "The detail panel shows a median-filled value as if it were the tract's data."
    )
    assert "imputed_vars" in js_code("_exportColumnSpec"), (
        "The download doesn't say which values are county medians."
    )
    assert "imputed_vars" in js_code("_rowValueFor")
    assert re.search(r"\bimputed_vars:\{label:", viewer_html_text), (
        "The data dictionary doesn't describe the imputed_vars column."
    )
