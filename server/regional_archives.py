"""Regional survey-archive adapters.

Each adapter answers the same question for a candidate: does a regional archive
hold multibeam/ bathymetry coverage near this point, and how far away is the
nearest footprint?  All calls are public, read-only and fail soft.

Working archives
  * EMODnet Bathymetry  - WFS high-resolution bathymetry survey areas (Europe)
  * JAMSTEC DARWIN      - survey tracklines (NW Pacific)
  * USGS CMGP          - bathymetry footprints (US waters)
  * NIWA               - 2013 multibeam swath coverage (New Zealand EEZ)
  * Geoscience Australia - bathymetry grid identify (Australian region)
  * GNS                - named undersea features (NZ context, not sonar)
"""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request

from shapely.geometry import LineString, Point, Polygon, shape
from shapely.ops import unary_union

UA = {"User-Agent": "Mozilla/5.0 (compatible; ABYSS-seamount/0.5)"}

EMODNET_WFS = "https://ows.emodnet-bathymetry.eu/wfs"
JAMSTEC = ("https://services2.arcgis.com/C8EMgrsFcRFL6LrL/arcgis/rest/services/"
           "JAMSTEC_DARWIN_GEOJSON_Test/FeatureServer")
USGS = ("https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/"
        "Bathymetry_Footprints/FeatureServer")
NIWA = ("https://services3.arcgis.com/fp1tibNcN9mbExhG/arcgis/rest/services/"
        "NIWA_multibeam_swath_coverage_2013/FeatureServer")
GNS = ("https://services2.arcgis.com/Uq9r85Potqm3MfRV/arcgis/rest/services/"
       "Undersea_Features/FeatureServer")
GA = ("https://services.ga.gov.au/gis/rest/services/Bathymetry_Topography/"
      "MapServer/identify")


def _get(url: str, timeout: float = 20.0, retries: int = 2) -> dict | None:
    last = None
    for _ in range(retries):
        try:
            req = urllib.request.Request(url, headers={**UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))
        except Exception as exc:
            last = exc
    if last is not None:
        return None
    return None


def _arcgis_count(base: str, layer: int, lat: float, lng: float, pad: float) -> int | None:
    p = {
        "where": "1=1",
        "geometry": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "returnCountOnly": "true",
        "f": "json",
    }
    d = _get(f"{base}/{layer}/query?" + urllib.parse.urlencode(p))
    if not d or "count" not in d:
        return None
    try:
        return int(d["count"])
    except (TypeError, ValueError):
        return None


def _arcgis_features(base: str, layer: int, lat: float, lng: float, pad: float,
                     fields: str, limit: int = 30) -> list[dict] | None:
    p = {
        "where": "1=1",
        "geometry": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": fields,
        "returnGeometry": "true",
        "outSR": "4326",
        "resultRecordCount": str(limit),
        "f": "json",
    }
    d = _get(f"{base}/{layer}/query?" + urllib.parse.urlencode(p))
    return None if not d else d.get("features") or []


def _arcgis_geom(geom: dict):
    try:
        if geom.get("paths"):
            return unary_union([LineString(p) for p in geom["paths"] if len(p) >= 2])
        if geom.get("rings"):
            rings = []
            for r in geom["rings"]:
                if len(r) >= 4:
                    poly = Polygon(r)
                    if not poly.is_valid:
                        poly = poly.buffer(0)
                    if not poly.is_empty:
                        rings.append(poly)
            return unary_union(rings) if rings else None
    except Exception:
        return None
    return None


def _arcgis_nearest(features: list[dict], lat: float, lng: float) -> float | None:
    p = Point(lng, lat)
    best = None
    for f in features:
        geom = _arcgis_geom(f.get("geometry") or {})
        if geom is None or geom.is_empty:
            continue
        d = geom.distance(p) * 111.0
        best = d if best is None else min(best, d)
    return None if best is None else round(best, 1)


def _hav(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def emodnet(lat: float, lng: float) -> dict:
    pad = 0.30
    p = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeName": "emodnet:hr_bathymetry_area",
        "outputFormat": "application/json",
        "count": "40",
        "bbox": f"{lng - pad},{lat - pad},{lng + pad},{lat + pad},EPSG:4326",
    }
    d = _get(EMODNET_WFS + "?" + urllib.parse.urlencode(p), timeout=25)
    if d is None:
        return {"ok": False, "n": None, "nearest_km": None, "error": "no_response"}
    feats = d.get("features") or []
    n = d.get("totalFeatures", d.get("numberMatched", len(feats)))
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = len(feats)
    nearest = None
    nearest_feature = None
    point = Point(lng, lat)
    for f in feats:
        try:
            geom = shape(f.get("geometry"))
            if geom.is_empty:
                continue
            dist = geom.distance(point) * 111.0
            if nearest is None or dist < nearest:
                nearest = dist
                nearest_feature = f
        except Exception:
            continue
    first = (nearest_feature.get("properties") if nearest_feature else {}) or {}
    return {
        "ok": True,
        "n": n,
        "nearest_km": None if nearest is None else round(nearest, 1),
        "identifier": first.get("identifier", ""),
        "resolution": first.get("resolution", ""),
        "download_url": first.get("download_url", ""),
        "error": "",
    }


def jamstec(lat: float, lng: float) -> dict:
    pad = 0.60
    count = _arcgis_count(JAMSTEC, 0, lat, lng, pad)
    if not count:
        return {"ok": count is not None, "n": count or 0, "nearest_km": None,
                "ships": [], "error": "" if count is not None else "no_response"}
    feats = _arcgis_features(JAMSTEC, 0, lat, lng, pad, "ship", limit=40) or []
    ships = sorted({str((f.get("attributes") or {}).get("ship") or "") for f in feats} - {""})
    return {"ok": True, "n": count, "nearest_km": _arcgis_nearest(feats, lat, lng),
            "ships": ships[:8], "error": ""}


def usgs(lat: float, lng: float) -> dict:
    pad = 0.40
    count = _arcgis_count(USGS, 0, lat, lng, pad)
    if not count:
        return {"ok": count is not None, "n": count or 0, "nearest_km": None,
                "fans": [], "error": "" if count is not None else "no_response"}
    feats = _arcgis_features(USGS, 0, lat, lng, pad,
                             "fan,resolution,type,pub_url,geotiff", limit=30) or []
    fans = []
    for f in feats:
        a = f.get("attributes") or {}
        fans.append({"fan": a.get("fan"), "resolution": a.get("resolution"),
                     "type": a.get("type"), "pub_url": a.get("pub_url")})
    return {"ok": True, "n": count, "nearest_km": _arcgis_nearest(feats, lat, lng),
            "fans": fans[:6], "error": ""}


def niwa(lat: float, lng: float) -> dict:
    pad = 0.40
    count = _arcgis_count(NIWA, 0, lat, lng, pad)
    if not count:
        return {"ok": count is not None, "n": count or 0, "nearest_km": None,
                "surveys": [], "error": "" if count is not None else "no_response"}
    feats = _arcgis_features(NIWA, 0, lat, lng, pad,
                             "SURVEY,VESSEL,PROGRAM,PIS", limit=30) or []
    surveys = []
    for f in feats:
        a = f.get("attributes") or {}
        surveys.append({"survey": a.get("SURVEY"), "vessel": a.get("VESSEL"),
                        "program": a.get("PROGRAM")})
    return {"ok": True, "n": count, "nearest_km": _arcgis_nearest(feats, lat, lng),
            "surveys": surveys[:8], "error": ""}


def gns(lat: float, lng: float) -> dict:
    pad = 0.50
    count = _arcgis_count(GNS, 0, lat, lng, pad)
    if not count:
        return {"ok": count is not None, "n": count or 0, "nearest_km": None,
                "names": [], "error": "" if count is not None else "no_response"}
    feats = _arcgis_features(GNS, 0, lat, lng, pad,
                             "UF_NAME,DSG,CENT_LAT,CENT_LONG", limit=30) or []
    names = []
    for f in feats:
        a = f.get("attributes") or {}
        name = a.get("UF_NAME") or ""
        if name:
            names.append(name)
    return {"ok": True, "n": count, "nearest_km": _arcgis_nearest(feats, lat, lng),
            "names": names[:8], "error": ""}


def geoscience_australia(lat: float, lng: float) -> dict:
    if not (-50 <= lat <= -5 and 100 <= lng <= 170):
        return {"ok": True, "depth_m": None, "error": ""}
    p = {
        "geometry": f"{lng},{lat}",
        "geometryType": "esriGeometryPoint",
        "sr": "4326",
        "layers": "all",
        "tolerance": "2",
        "mapExtent": f"{lng - 0.5},{lat - 0.5},{lng + 0.5},{lat + 0.5}",
        "imageDisplay": "400,400,96",
        "returnGeometry": "false",
        "f": "json",
    }
    d = _get(GA + "?" + urllib.parse.urlencode(p), timeout=25)
    if d is None:
        return {"ok": False, "depth_m": None, "error": "no_response"}
    for row in d.get("results") or []:
        attrs = row.get("attributes") or {}
        raw = attrs.get("Stretch.Pixel Value")
        if raw in (None, ""):
            continue
        try:
            return {"ok": True, "depth_m": round(float(raw), 1), "error": ""}
        except (TypeError, ValueError):
            continue
    return {"ok": True, "depth_m": None, "error": ""}


def probe(lat: float, lng: float) -> dict:
    return {
        "emodnet": emodnet(lat, lng),
        "jamstec": jamstec(lat, lng),
        "usgs": usgs(lat, lng),
        "niwa": niwa(lat, lng),
        "gns": gns(lat, lng),
        "ga": geoscience_australia(lat, lng),
    }
