# app/services/farm_context_service.py

"""
Farm Context Service
Extracts and manages farm context (plot, crop, plantation date, etc.)
"""
import time
import json
from pathlib import Path

from typing import Dict, Any, Optional
from datetime import datetime, timedelta
from app.memory.redis_manager import redis_manager
from app.services.plot_lookup import find_plot_in_public_plots, extract_lat_lon

BUD_PATH = Path("app/domain/irrigation/bud.json")

if BUD_PATH.exists():
    BUD_DATA = json.loads(BUD_PATH.read_text(encoding="utf-8"))
else:
    raise ValueError("bud.json not found — KC calculation cannot run")

def get_stage(days):
    if days > 210:
        return "Maturity & Ripening"
    elif days > 90:
        return "Grand Growth"
    elif days > 30:
        return "Tillering"
    return "Germination"

def get_kc(stage):
    for method in BUD_DATA.get("fertilizer_schedule", []):
        for st in method.get("stages", []):
            if st["stage"] == stage:
                return float(st["kc"])
    raise ValueError(f"KC not found in bud.json for stage {stage}")


def calculate_crop_stage(plantation_date: str, current_date=None):

    if not current_date:
        current_date = datetime.now().strftime("%Y-%m-%d")

    plant_dt = datetime.strptime(plantation_date, "%Y-%m-%d")
    curr_dt = datetime.strptime(current_date, "%Y-%m-%d")

    days = max(0, (curr_dt - plant_dt).days)
    stage = get_stage(days)
    kc = get_kc(stage)

    return {
        "stage": stage,
        "days_since_plantation": days,
        "kc": kc
    }


def _derive_kc_from_plantation_date(plantation_date: str) -> float:

    plant_dt = datetime.fromisoformat(
        str(plantation_date).replace("Z", "+00:00")
    )

    now = datetime.now(plant_dt.tzinfo or timezone.utc)

    days = max(0, (now - plant_dt).days)

    stage = _get_crop_stage(days)

    kc = _kc_from_stage(stage)

    print("\n===== KC CALCULATION (FRONTEND MATCH) =====")
    print("Plantation date:", plantation_date)
    print("Days:", days)
    print("Stage:", stage)
    print("KC:", kc)

    return kc, stage, days

async def get_farm_context(
    plot_name: Optional[str] = None,
    user_id: Optional[int] = None,
    auth_token: Optional[str] = None
) -> Dict[str, Any]:

    start_total = time.perf_counter()
    if not plot_name:
        return {"error": "Plot name is required"}

    cache_key = f"farm_context:{plot_name}"
    cached_context = redis_manager.get(cache_key)
    
    if cached_context and not cached_context.get("error"):
        return cached_context

    start = time.perf_counter()
    profile_data = redis_manager.get("public_plots")
    print(f"⏱ Redis public_plots fetch: {time.perf_counter() - start:.3f}s")

    if not profile_data:
        return {"error": "public_plots cache not found"}

    selected_plot = find_plot_in_public_plots(profile_data, str(plot_name))
    print(f"⏱ Plot search time: {time.perf_counter() - start:.3f}s")

    if not selected_plot:
        return {"error": f"Plot {plot_name} not found"}

    farms = selected_plot.get("farms", [])

    if not farms:
        return {"error": "No farm data found for this plot"}

    farm = farms[0]
    plantation_date = farm.get("plantation_date")
    plantation_type = farm.get("plantation_type")
    planting_method = farm.get("planting_method")

    if not plantation_date:
        for alt_key in (
            "foundation_pruning_date",
            "fruit_pruning_date",
            "last_harvesting_date",
        ):
            alt = farm.get(alt_key)
            if alt:
                plantation_date = str(alt)[:10]
                break

    if not plantation_date:
        created = selected_plot.get("created_at") or selected_plot.get("updated_at")
        if created:
            plantation_date = str(created)[:10]

    if not plantation_date:
        plantation_date = (datetime.now() - timedelta(days=120)).strftime("%Y-%m-%d")
        print(
            f"⚠️ plantation_date missing for {plot_name}; using fallback {plantation_date}"
        )

    start = time.perf_counter()
    crop_stage_info = calculate_crop_stage(plantation_date)
    print(f"⏱ Crop stage calculation: {time.perf_counter() - start:.3f}s")
    
    lat, lon = extract_lat_lon(selected_plot)

    farm_context = {
        "plot_id": plot_name,
        "plantation_date": plantation_date,
        "crop_stage": crop_stage_info["stage"],
        "days_since_plantation": crop_stage_info["days_since_plantation"],
        "plantation_type": plantation_type,
        "planting_method": planting_method,
        "kc": crop_stage_info["kc"],
        "lat": lat,
        "lon": lon,
        "error": None
    }
    
    redis_manager.set(cache_key, farm_context, ttl=86400)
    
    return farm_context