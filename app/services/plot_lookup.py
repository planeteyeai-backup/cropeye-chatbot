"""
Shared plot lookup and location extraction for public_plots cache.
Used by run_initialization and get_farm_context so both agree on plot + lat/lon.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def plot_composite_id(plot: Dict[str, Any]) -> Optional[str]:
    """Build gat_number_plot_number style id (e.g. 142_4) when both parts exist."""
    gat = plot.get("gat_number")
    pnum = plot.get("plot_number")
    if gat is None or pnum is None:
        return None
    gs, ps = str(gat).strip(), str(pnum).strip()
    if not gs or not ps:
        return None
    if gs.startswith("GAT_") or ps.startswith("PLOT_"):
        return None
    return f"{gs}_{ps}"


def plot_matches_id(plot: Dict[str, Any], plot_id: str) -> bool:
    pid = str(plot_id).strip()
    if not pid:
        return False
    candidates = [
        plot.get("fastapi_plot_id"),
        plot.get("plot_name"),
        plot.get("plot_id"),
        plot.get("id"),
        plot_composite_id(plot),
    ]
    for c in candidates:
        if c is not None and str(c).strip() == pid:
            return True
    return False


def find_plot_in_results(
    results: List[Dict[str, Any]], plot_id: str
) -> Optional[Dict[str, Any]]:
    for plot in results or []:
        if plot_matches_id(plot, plot_id):
            return plot
    return None


def find_plot_in_public_plots(
    public_plots: Optional[Dict[str, Any]], plot_id: str
) -> Optional[Dict[str, Any]]:
    if not public_plots or not isinstance(public_plots, dict):
        return None
    if public_plots.get("error"):
        return None
    return find_plot_in_results(public_plots.get("results") or [], plot_id)


def _as_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def extract_lat_lon(plot: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    """
    Resolve latitude/longitude from any common public_plots / profile shape.
    GeoJSON Point coordinates are [lon, lat].
    """
    loc = plot.get("location")
    if not isinstance(loc, dict):
        loc = {}

    lat = _as_float(loc.get("latitude"))
    lon = _as_float(loc.get("longitude"))
    if lat is not None and lon is not None:
        return lat, lon

    coords_block = loc.get("coordinates")
    if isinstance(coords_block, dict):
        inner = coords_block.get("location")
        if isinstance(inner, dict):
            lat = _as_float(inner.get("latitude"))
            lon = _as_float(inner.get("longitude"))
            if lat is not None and lon is not None:
                return lat, lon
            arr = inner.get("coordinates")
            if isinstance(arr, (list, tuple)) and len(arr) >= 2:
                lon = _as_float(arr[0])
                lat = _as_float(arr[1])
                if lat is not None and lon is not None:
                    return lat, lon

    if isinstance(coords_block, (list, tuple)) and len(coords_block) >= 2:
        if isinstance(coords_block[0], (list, tuple)):
            ring = coords_block[0]
            if ring and isinstance(ring[0], (list, tuple)):
                pt = ring[0]
                if len(pt) >= 2:
                    lon = _as_float(pt[0])
                    lat = _as_float(pt[1])
                    if lat is not None and lon is not None:
                        return lat, lon
        else:
            lon = _as_float(coords_block[0])
            lat = _as_float(coords_block[1])
            if lat is not None and lon is not None:
                return lat, lon

    for key in ("lat", "latitude"):
        lat = _as_float(plot.get(key))
        if lat is not None:
            break
    for key in ("lon", "lng", "longitude"):
        lon = _as_float(plot.get(key))
        if lon is not None:
            break
    if lat is not None and lon is not None:
        return lat, lon

    return None, None
