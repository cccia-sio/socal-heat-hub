"""Assign each San Diego tract its California Energy Commission building climate zone.

The viewer's "Hot days" heat mode can count days above San Diego's heat-illness
thresholds, which Guirguis et al. (2018, GeoHealth, doi:10.1029/2017GH000127)
estimated separately for three regions defined by these CEC zones: Coastal,
Inland and Desert. This script gives each tract the zone that contains its
centroid (the rare miss falls back to the nearest zone), the same crosswalk as
build_ucla_heat_tract_xwalk.py.

Self-contained: fetches live from the CEC's public ArcGIS service.

Reads:   data/exposure/raw/census/tracts_sd.geojson
Writes:  data/context/cec_zone_tract.csv   columns: GEOID, cec_zone

Rebuild with:  python3 scripts/build_cec_zone_tract_xwalk.py
"""

import json
import logging
import socket
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import geopandas as gpd

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
TRACTS_PATH = ROOT / "data" / "exposure" / "raw" / "census" / "tracts_sd.geojson"
OUT_CSV = ROOT / "data" / "context" / "cec_zone_tract.csv"

ZONE_QUERY = ("https://services3.arcgis.com/bWPjFyq029ChCGur/ArcGIS/rest/services/"
              "BuildingClimateZones_CEC_2015/FeatureServer/0/query")
UTM11N = 32611  # accurate centroids / distances for SD


def fetch_zones():
    """All 16 CEC building climate zone polygons."""
    url = ZONE_QUERY + "?" + urlencode({
        "where": "1=1", "outFields": "BZone",
        "returnGeometry": "true", "outSR": 4326, "f": "geojson"})
    socket.setdefaulttimeout(120)
    gj = json.loads(urllib.request.urlopen(url).read())
    gdf = gpd.GeoDataFrame.from_features(gj["features"], crs=4326)
    logger.info(f"fetched {len(gdf)} CEC building climate zones")
    return gdf.rename(columns={"BZone": "cec_zone"}).to_crs(UTM11N)


def main():
    zones = fetch_zones()[["geometry", "cec_zone"]]

    tr = gpd.read_file(TRACTS_PATH)
    tr["GEOID"] = tr["GEOID"].astype(str).str.zfill(11)
    tr = tr.to_crs(UTM11N)
    cent = gpd.GeoDataFrame(tr[["GEOID"]].copy(), geometry=tr.geometry.centroid, crs=UTM11N)

    joined = gpd.sjoin(cent, zones, how="left", predicate="within")
    joined = joined[~joined.index.duplicated(keep="first")]
    miss = joined["cec_zone"].isna()
    if miss.any():
        near = gpd.sjoin_nearest(cent.loc[miss.values], zones, how="left")
        near = near[~near.index.duplicated(keep="first")]
        joined.loc[miss.values, "cec_zone"] = near["cec_zone"].values

    out = joined[["GEOID", "cec_zone"]].copy()
    out["cec_zone"] = out["cec_zone"].astype(int)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_CSV, index=False)
    logger.info(f"zones: {out['cec_zone'].value_counts().sort_index().to_dict()} "
                f"({int(miss.sum())} via nearest-zone fallback)")
    logger.info(f"wrote {OUT_CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
