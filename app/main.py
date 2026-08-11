
# app/main.py
import re
import json
import base64
import asyncio
from typing import Optional, List, Dict, Any
from pydantic import BaseModel
from datetime import datetime, timedelta
from langchain_core.messages import HumanMessage
from fastapi import FastAPI, Header, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import time
# from app.config import llm

from app.utils.timer import Timer
from app.graph.graph import build_graph   
from app.services.api_service import get_api_service, EVENTS_API_URL
from app.services.farm_context_service import get_farm_context
from app.services.plot_lookup import find_plot_in_public_plots, extract_lat_lon
from app.memory.redis_manager import redis_manager
from app.services.voice_service import ( transcribe_audio_base64, text_to_speech, get_tts_lang,
    normalize_text_for_tts )
import logging

from app.field_officer.graph import field_officer_graph
from app.manager.graph import manager_graph
from app.manager.agents import (
    manager_profile_from_contact_api,
    manager_has_usable_plot_dashboard_data,
    resolve_manager_plot_cache,
)
from app.owner.graph import owner_graph
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi import Security

security = HTTPBearer()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s"
)
logger = logging.getLogger("cropeye-chatbot")

app = FastAPI(title="CropEye Chatbot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

graph = build_graph()   
fo_graph = field_officer_graph()
mgr_graph = manager_graph()
own_graph = owner_graph()

class ChatRequest(BaseModel):
    message: str
    user_id: Optional[int] = None  
    plot_id: Optional[str] = None
    # Farmer chat: mr | hi | en | kn (optional; used by voice routes and clients)
    language: Optional[str] = None
    # auth_token: Optional[str] = None

class ChatResponse(BaseModel):
    response: str
    intent: Optional[str] = None

class InitializePlotRequest(BaseModel):
    plot_id: str  

class InitializeManagerRequest(BaseModel):
    """
    Body is optional/empty.
    We rely on the Authorization header JWT to identify the manager and derive user_id.
    """
    pass

class ManagerChatRequest(BaseModel):
    message: str
    plot_id: str

class TTSRequest(BaseModel):
    text: str
    language: Optional[str] = "en"
    full_text: Optional[bool] = True

@app.post("/tts")
async def generate_tts(req: TTSRequest):
    if not req.text or not req.text.strip():
        return {"audio_base64": None}

    input_text = req.text.strip()

    # Full speech synthesis is the default voice-pipeline contract.
    # Only opt into the legacy fast mode when the caller explicitly sets full_text=false.
    if req.full_text is False and len(input_text) > 100:
        sentences = re.split(r'(?<=[.!?\n])\s+', input_text)
        input_text = sentences[0]
        if len(input_text) > 100:
            input_text = input_text[:100].rsplit(' ', 1)[0] + "."

    speak_text = normalize_text_for_tts(input_text, req.language or "en")
    tts_lang = get_tts_lang(req.language, speak_text, req.language)
    
    try:
        audio_bytes = await text_to_speech(speak_text, tts_lang)
        if audio_bytes:
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8")
            return {"audio_base64": audio_base64_out}
    except Exception as e:
        logger.warning(f"/tts endpoint error: {e}")
        
    return {"audio_base64": None}

def _is_farmer_general_message(message: str) -> bool:
    message_lower = (message or "").lower().strip()
    if not message_lower:
        return False

    simple_greetings = {
        "hi", "hello", "hey", "namaste", "नमस्ते", "thanks", "thank you", "bye",
        "goodbye", "ok", "okay", "yes", "no", "hmm", "help", "who are you", "how are you", "how are you doing"
    }
    return message_lower in simple_greetings or (
        len(message_lower.split()) <= 2
        and any(
            word in message_lower
            for word in ["hi", "hello", "hey", "thanks", "bye", "how are you", "how are you doing"]
        )
    )

def _extract_user_id_from_token(token: str) -> Optional[int]:
    """
    Extract `user_id` claim from JWT without verifying signature.
    Used only for routing/Redis keys after login.
    """
    if not token:
        return None
    token = str(token).strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    parts = token.split(".")
    if len(parts) < 2:
        return None
    try:
        payload_b64 = parts[1]
        payload_b64 += "=" * ((4 - len(payload_b64) % 4) % 4)
        payload_json = base64.urlsafe_b64decode(payload_b64.encode("utf-8")).decode("utf-8")
        payload = json.loads(payload_json)
        val = payload.get("user_id") or payload.get("userId") or payload.get("id") or payload.get("sub")
        if val is None:
            return None
        return int(val)
    except Exception:
        return None

class VoiceChatRequest(BaseModel):
    message: Optional[str] = None
    audio_base64: Optional[str] = None
    content_type: Optional[str] = None 
    user_id: Optional[int] = None
    plot_id: Optional[str] = None
    auth_token: Optional[str] = None
    include_audio: Optional[bool] = True
    # Frontend chat language: mr | hi | en (same as /chat/farmer)
    language: Optional[str] = None

@app.on_event("startup")
async def preload_public_plots():
    print("\n🚀 Preloading public plots into cache...\n")
    api = get_api_service(None)
    plots = await _load_public_plots_cache(api)
    if plots and plots.get("results"):
        print(f"✅ Public plots cached ({len(plots.get('results', []))} plots)")
    else:
        print("❌ public_plots cache empty after startup — POST /refresh-public-plots or /initialize-plot will retry")
        

async def call_with_retry(name, task, retries=3):
    for i in range(retries):
        try:
            result = await asyncio.wait_for(task(), timeout=15)
            logger.info(f"✅ {name} success")
            return name, result, True

        except Exception as e:
            logger.warning(f"⚠️ {name} failed attempt {i+1}: {str(e)}")

            if i == retries - 1:
                logger.error(f"❌ {name} failed after {retries} retries")
                return name, None, False
            await asyncio.sleep(2)


async def _load_public_plots_cache(api) -> Optional[Dict[str, Any]]:
    """Return public_plots from Redis, refreshing from Django if missing or empty."""
    plots = redis_manager.get("public_plots")
    if (
        isinstance(plots, dict)
        and plots.get("results")
        and "error" not in plots
    ):
        return plots
    try:
        data = await api.get_public_plots()
        if isinstance(data, dict) and "error" not in data and data.get("results"):
            redis_manager.set("public_plots", data, ttl=86400)
            logger.info("✅ public_plots cache refreshed during plot init")
            return data
    except Exception:
        logger.exception("Failed to refresh public_plots during plot init")
    return plots if isinstance(plots, dict) else None


def _farm_context_error_response(farm_context: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    if not farm_context:
        return {"error": "Farm context not initialized. Please run /initialize-plot first."}
    err = farm_context.get("error")
    if err:
        return {"error": str(err)}
    if farm_context.get("lat") is None or farm_context.get("lon") is None:
        return {"error": "Plot location missing"}
    return None


async def ensure_farm_context(plot_id: str, token=None) -> Dict[str, Any]:
    """
    Fast path: load plot from public_plots and store farm_context in Redis.
    Does not prefetch soil/weather/map APIs.
    """
    api = get_api_service(token)
    plots = await _load_public_plots_cache(api)
    if not plots or not plots.get("results"):
        redis_manager.set_plot_status(plot_id, "failed")
        return {"ok": False, "reason": "public_plots cache not found"}

    selected_plot = find_plot_in_public_plots(plots, str(plot_id))
    if not selected_plot:
        redis_manager.set_plot_status(plot_id, "failed")
        return {"ok": False, "reason": f"Plot {plot_id} not found"}

    lat, lon = extract_lat_lon(selected_plot)

    farms = selected_plot.get("farms", [])
    plants_in_field = farms[0].get("plants_in_field", 0) if farms else 0
    redis_manager.set(f"plants_in_field_{plot_id}", plants_in_field, ttl=86400)

    if lat is None or lon is None:
        redis_manager.set_plot_status(plot_id, "failed")
        return {"ok": False, "reason": "Plot location missing"}

    farm_context = await get_farm_context(
        plot_name=plot_id,
        user_id=None,
        auth_token=None,
    )
    if not isinstance(farm_context, dict) or farm_context.get("error"):
        reason = (
            farm_context.get("error")
            if isinstance(farm_context, dict)
            else "farm_context build failed"
        )
        redis_manager.set_plot_status(plot_id, "failed")
        return {"ok": False, "reason": str(reason)}

    redis_manager.set_farm_context(plot_id, farm_context)
    return {"ok": True, "lat": lat, "lon": lon}


async def _ensure_plot_ready_for_chat(plot_id: str) -> Optional[Dict[str, Any]]:
    """Auto-initialize farm context when missing (Swagger / clients that skip /initialize-plot)."""
    if not plot_id:
        return {"error": "plot_id is required"}, None

    farm_context = redis_manager.get_farm_context(plot_id)
    ctx_err = _farm_context_error_response(farm_context)
    if not ctx_err:
        status = redis_manager.get_plot_status(plot_id)
        if status in (None, "ready"):
            return None, farm_context
        if status == "processing":
            return {
                "status": "processing",
                "message": "Plot data still loading. Please wait...",
            }, None

    if redis_manager.get_plot_status(plot_id) == "processing":
        return {
            "status": "processing",
            "message": "Plot data still loading. Please wait...",
        }, None

    redis_manager.set_plot_status(plot_id, "processing")
    result = await ensure_farm_context(plot_id, None)
    if not result.get("ok"):
        return {
            "error": result.get("reason")
            or "Farm context not initialized. Please run /initialize-plot first.",
        },None

    redis_manager.set_plot_status(plot_id, "ready")
    return None, redis_manager.get_farm_context(plot_id)


async def run_initialization(plot_id, token) -> Dict[str, Any]:
    api = get_api_service(token)
    try:
        ctx_result = await ensure_farm_context(plot_id, token)
        if not ctx_result.get("ok"):
            return ctx_result

        lat, lon = ctx_result.get("lat"), ctx_result.get("lon")
        today = datetime.now().strftime("%Y-%m-%d")

        tasks = {
        "soil_analysis": lambda: api.get_soil_analysis(plot_id, today),
        "npk_requirements": lambda: api.get_npk_requirements(plot_id, today),
        "pest_detection": lambda: api.get_pest_detection(plot_id, today),
        "et": lambda: api.get_evapotranspiration(plot_id),
        "soil_moisture_timeseries": lambda: api.get_soil_moisture_timeseries(plot_id),
        "current_weather": lambda: api.get_current_weather(plot_id, lat, lon),
        "weather_forecast": lambda: api.get_weather_forecast(plot_id, lat, lon),
        "growth_map": lambda: api.get_growth_map(plot_id, today),
        "soil_moisture_map": lambda: api.get_soil_moisture_map(plot_id, today),
        "water_uptake_map": lambda: api.get_water_uptake_map(plot_id, today),
        "pest_map": lambda: api.get_pest_map(plot_id, today),
        "agro": lambda: api.get_agro_stats(plot_id, today),
        "harvest": lambda: api.get_harvest_status(plot_id),
        "stress":  lambda: api.get_stress_events(plot_id),
        "indices": lambda: api.get_field_indices(plot_id),
    }

        coroutines = [
            call_with_retry(name, task)
            for name, task in tasks.items()
        ]

        results = await asyncio.gather(*coroutines)
        failed_apis = []

        for name, result, success in results:
            if success and result and "error" not in result:
                if name == "soil_analysis":
                    redis_manager.set(f"soil_analysis_{plot_id}_{today}", result, ttl=43200)

                elif name == "npk_requirements":
                    redis_manager.set(f"npk_requirements_{plot_id}_{today}", result, ttl=43200)

                elif name == "pest_detection":
                    redis_manager.set(f"pest_detection_{plot_id}_{today}_7", result, ttl=43200)

                elif name == "et":
                    start_7_days = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
                    redis_manager.set(f"et_{plot_id}_{start_7_days}_{today}", result, ttl=43200)

                elif name == "soil_moisture_timeseries":
                    redis_manager.set(f"field_soil_moisture_{plot_id}", result, ttl=43200)

                elif name == "current_weather":
                    redis_manager.set(f"current_weather_{plot_id}", result, ttl=7200)

                elif name == "weather_forecast":
                    redis_manager.set(f"weather_forecast_{plot_id}", result, ttl=7200)

                elif name == "growth_map":
                    redis_manager.set(f"growth_map_{plot_id}_{today}", result, ttl=43200)

                elif name == "soil_moisture_map":
                    redis_manager.set(f"soil_moisture_map_{plot_id}_{today}", result, ttl=43200)

                elif name == "water_uptake_map":
                    redis_manager.set(f"water_uptake_map_{plot_id}_{today}", result, ttl=43200)

                elif name == "pest_map":
                    redis_manager.set(f"pest_map_{plot_id}_{today}", result, ttl=43200)

                elif name == "agro":
                    redis_manager.set(f"agro_stats_{plot_id}_{today}", result, ttl=3600)

                elif name == "harvest":
                    redis_manager.set(f"harvest_status_{plot_id}", result, ttl=3600)

                elif name == "stress":
                    redis_manager.set(f"stress_{plot_id}", result, ttl=3600)
                elif name == "indices":
                    redis_manager.set(f"indices_{plot_id}_None_{today}", result, ttl=43200)
            else:
                failed_apis.append(name)
                logger.warning(f"⚠️ Keeping old cache for {name}")

        if failed_apis:
            logger.error(f"❌ Failed APIs (old cache used): {failed_apis}")

        print(f"\n🎉 ALL API DATA FETCHED FOR PLOT {plot_id} AT {datetime.now().strftime('%H:%M:%S')}\n")
        redis_manager.set_plot_status(plot_id, "ready")
        return {"ok": True}

    except Exception as e:
        logger.exception("Initialization failed")
        redis_manager.set_plot_status(plot_id, "failed")
        return {"ok": False, "reason": str(e)}


async def run_manager_contact_initialization(user_id: int, auth_token: Optional[str]):
    """Fetch /users/contact-details/ and cache manager hierarchy (mirror farmer initialize-plot flow)."""
    redis_manager.set_manager_contact_status(user_id, "processing")
    try:
        if not auth_token:
            logger.error("Manager contact init: missing auth token")
            redis_manager.set_manager_contact_status(user_id, "failed")
            return
        api = get_api_service(auth_token)
        data = await api.get_manager_contact_details()
        if not isinstance(data, dict) or data.get("error"):
            logger.error(
                "Manager contact init failed: %s",
                (data or {}).get("error"),
            )
            redis_manager.set_manager_contact_status(user_id, "failed")
            return
        profile = manager_profile_from_contact_api(data)
        redis_manager.set_manager_contact_cache(user_id, profile, ttl=86400)
        redis_manager.set_manager_contact_status(user_id, "ready")
        logger.info(
            "Manager contact cache ready user_id=%s summary=%s",
            user_id,
            profile.get("summary"),
        )
    except Exception:
        logger.exception("Manager contact initialization failed")
        redis_manager.set_manager_contact_status(user_id, "failed")


@app.get("/")
def root():
    return {
        "message": "CropEye Chatbot API is running",
        "version": "1.0.0"
    }

@app.get("/health/redis")
def redis_health():
    try:
        redis_manager.client.ping()
        return {"status": "ok", "redis": "connected"}
    except:
        return {"status": "fail", "redis": "down"}


@app.get("/plot-status/{plot_id}")
async def plot_status(plot_id: str):
    """Swagger helper: check whether a plot is initialized."""
    pid = str(plot_id).strip()
    farm_context = redis_manager.get_farm_context(pid)
    status = redis_manager.get_plot_status(pid)
    has_context = bool(farm_context) and not (farm_context or {}).get("error")
    return {
        "plot_id": pid,
        "plot_status": status,
        "has_farm_context": has_context,
        "ready_for_chat": has_context and status == "ready",
        "farm_context_error": (farm_context or {}).get("error") if isinstance(farm_context, dict) else None,
        "hint": (
            "Call POST /initialize-plot with this plot_id first."
            if not has_context
            else None
        ),
    }


@app.post("/initialize-plot")
async def initialize_plot(request: InitializePlotRequest):
    plot_id = request.plot_id
    redis_manager.set_plot_status(plot_id, "processing")

    init_result = await run_initialization(plot_id, None)
    status = redis_manager.get_plot_status(plot_id)
    farm_context = redis_manager.get_farm_context(plot_id)

    if (
        init_result.get("ok")
        and status == "ready"
        and farm_context
        and not farm_context.get("error")
    ):
        return {
            "ok": True,
            "status": "ready",
            "message": "Plot initialized successfully.",
        }

    reason = init_result.get("reason") or "initialization_failed"
    return {
        "ok": False,
        "status": status or "failed",
        "error": reason,
        "message": f"Plot initialization failed: {reason}",
    }


@app.post("/initialize-manager")
async def initialize_manager(
    request: Optional[InitializeManagerRequest] = None,
    credentials: HTTPAuthorizationCredentials = Security(security),
):
    """
    Call once after manager login (with Bearer token).
    Fetches /users/contact-details/, caches hierarchy, fetches each field officer's
    /field-officers/{id}/agroStats in parallel, caches combined agro stats by manager
    user_id, and runs the manager plot dashboard cache (formerly POST /cache-manager-agro-stats).
    """
    auth_token = credentials.credentials if credentials else None
    if not auth_token:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    auth_token = str(auth_token).strip()
    user_id = _extract_user_id_from_token(auth_token)
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id missing and could not be decoded from token")
    logger.info(
        "[initialize-manager] start user_id=%s (will cache contact, FO agroStats, dashboard)",
        user_id,
    )
    await run_manager_contact_initialization(user_id, auth_token)
    status = redis_manager.get_manager_contact_status(user_id)
    if status != "ready":
        logger.warning(
            "[initialize-manager] contact phase not ready user_id=%s status=%s — skipping agro + dashboard",
            user_id,
            status,
        )
        return {
            "status": status or "failed",
            "message": "Could not cache manager contact details. Check token and logs.",
            "user_id": user_id,
        }
    profile = redis_manager.get_manager_contact_cache(user_id) or {}
    field_officers = profile.get("field_officers") or []
    logger.info(
        "[initialize-manager] contact OK user_id=%s field_officers_count=%s",
        user_id,
        len(field_officers),
    )
    agro_stats = await _parallel_field_officer_agro_stats(auth_token, field_officers)
    _mgr_agro_key = f"mgr_agro_stats:{user_id}"
    redis_manager.set(_mgr_agro_key, agro_stats, ttl=86400)
    logger.info(
        "[initialize-manager] REDIS SET key=%s ttl=%s stored_items=%s description=combined FO agroStats list (JSON list of {field_officer_id, agro_stats})",
        _mgr_agro_key,
        86400,
        len(agro_stats),
    )
    dash = await run_manager_dashboard_cache(user_id)
    if not dash.get("ok"):
        err = dash.get("error") or "dashboard cache failed"
        if err == "public_plots cache missing":
            raise HTTPException(status_code=500, detail=err)
        logger.error("Manager dashboard cache failed user_id=%s: %s", user_id, err)
        return {
            "status": "partial",
            "message": err,
            "user_id": user_id,
            "manager_contact": profile,
            "field_officers": field_officers,
            "agro_stats": agro_stats,
        }
    return {
        "status": "ready",
        "message": "Manager workspace initialized successfully",
        "user_id": user_id,
        "manager_contact": profile,
        "field_officers": field_officers,
        "agro_stats": agro_stats,
    }


@app.post("/refresh-manager-contact")
async def refresh_manager_contact(
    request: Optional[InitializeManagerRequest] = None,
    credentials: HTTPAuthorizationCredentials = Security(security),
):
    """Re-fetch contact-details from backend and overwrite Redis cache."""
    auth_token = credentials.credentials if credentials else None
    if not auth_token:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    auth_token = str(auth_token).strip()
    user_id = _extract_user_id_from_token(auth_token)
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id missing and could not be decoded from token")
    await run_manager_contact_initialization(user_id, auth_token)
    status = redis_manager.get_manager_contact_status(user_id)
    return {
        "status": status or "failed",
        "user_id": user_id,
        "message": "refresh complete" if status == "ready" else "refresh failed — see logs",
    }

def _alias_from_name(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    parts = str(name).strip().split()
    if not parts:
        return None
    return parts[0].lower()


def _filter_manager_agro_plot(plot_id: Any, raw: Any) -> Optional[Dict[str, Any]]:
    """
    Keep only dashboard-required fields for manager cache.
    """
    if not isinstance(raw, dict):
        return None
    out: Dict[str, Any] = {
        "plot_id": str(plot_id),
        "soil": {
            "organic_carbon_stock": ((raw.get("soil") or {}).get("organic_carbon_stock")),
            "phh2o": ((raw.get("soil") or {}).get("phh2o")),
            "area_acres": ((raw.get("soil") or {}).get("area_acres")),
        },
        "brix_sugar": {
            "brix": {
                "mean": (((raw.get("brix_sugar") or {}).get("brix") or {}).get("mean")),
                "min": (((raw.get("brix_sugar") or {}).get("brix") or {}).get("min")),
                "max": (((raw.get("brix_sugar") or {}).get("brix") or {}).get("max")),
                "median": (((raw.get("brix_sugar") or {}).get("brix") or {}).get("median")),
                "stdDev": (((raw.get("brix_sugar") or {}).get("brix") or {}).get("stdDev")),
            },
            "recovery": {
                "mean": (((raw.get("brix_sugar") or {}).get("recovery") or {}).get("mean")),
                "min": (((raw.get("brix_sugar") or {}).get("recovery") or {}).get("min")),
                "max": (((raw.get("brix_sugar") or {}).get("recovery") or {}).get("max")),
                "median": (((raw.get("brix_sugar") or {}).get("recovery") or {}).get("median")),
                "stdDev": (((raw.get("brix_sugar") or {}).get("recovery") or {}).get("stdDev")),
            },
            "sugar_yield": {
                "mean": (((raw.get("brix_sugar") or {}).get("sugar_yield") or {}).get("mean")),
                "min": (((raw.get("brix_sugar") or {}).get("sugar_yield") or {}).get("min")),
                "max": (((raw.get("brix_sugar") or {}).get("sugar_yield") or {}).get("max")),
                "median": (((raw.get("brix_sugar") or {}).get("sugar_yield") or {}).get("median")),
                "stdDev": (((raw.get("brix_sugar") or {}).get("sugar_yield") or {}).get("stdDev")),
            },
        },
        "biomass": {
            "mean": ((raw.get("biomass") or {}).get("mean")),
            "min": ((raw.get("biomass") or {}).get("min")),
            "max": ((raw.get("biomass") or {}).get("max")),
            "total": ((raw.get("biomass") or {}).get("total")),
        },
        "Sugarcane_Status": raw.get("Sugarcane_Status"),
        "area_acres": raw.get("area_acres"),
        "distance_km": raw.get("distance_km"),
        "days_to_harvest": raw.get("days_to_harvest"),
        "current_growth_stage": raw.get("current_growth_stage"),
        "plantation_date": raw.get("plantation_date"),
        "plantation_type": raw.get("plantation_type"),
    }
    return out


def _filter_manager_agro_payload(raw_payload: Any) -> Dict[str, Dict[str, Any]]:
    """
    Transform FO agro payload map to a reduced map keyed by plot_id.
    """
    if not isinstance(raw_payload, dict):
        return {}
    reduced: Dict[str, Dict[str, Any]] = {}
    for plot_key, raw_plot in raw_payload.items():
        key = str(plot_key).replace('"', "").strip()
        filtered = _filter_manager_agro_plot(key, raw_plot)
        if filtered:
            reduced[key] = filtered
    return reduced


async def _parallel_field_officer_agro_stats(
    auth_token: str,
    field_officers: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """GET /field-officers/{id}/agroStats for each distinct field officer id; failures omitted."""
    seen: set = set()
    fo_ids: List[Any] = []
    for fo in field_officers:
        fid = fo.get("id")
        if fid is None:
            continue
        key = str(fid)
        if key in seen:
            continue
        seen.add(key)
        fo_ids.append(fid)
    if not fo_ids:
        logger.info(
            "[initialize-manager] field-officer agroStats: no field_officer ids to fetch (empty or missing id fields)",
        )
        return []
    logger.info(
        "[initialize-manager] field-officer agroStats: parallel asyncio.gather for fo_ids=%s (count=%s)",
        fo_ids,
        len(fo_ids),
    )
    api = get_api_service(auth_token)
    results = await asyncio.gather(
        *[api.get_field_officer_agro_stats(fo_id) for fo_id in fo_ids],
        return_exceptions=True,
    )
    out: List[Dict[str, Any]] = []
    for fo_id, res in zip(fo_ids, results):
        if isinstance(res, Exception):
            logger.warning(
                "[initialize-manager] field-officer agroStats task exception fo_id=%s err=%s",
                fo_id,
                res,
            )
            continue
        if res is not None:
            reduced = _filter_manager_agro_payload(res)
            logger.info(
                "[initialize-manager] field-officer agroStats: reduced payload fo_id=%s raw_plots=%s reduced_plots=%s",
                fo_id,
                len(res) if isinstance(res, dict) else 0,
                len(reduced),
            )
            out.append({"field_officer_id": fo_id, "agro_stats": reduced})
    failed = len(fo_ids) - len(out)
    logger.info(
        "[initialize-manager] field-officer agroStats: done ok=%s failed_or_empty=%s total_calls=%s",
        len(out),
        failed,
        len(fo_ids),
    )
    if not out and fo_ids:
        logger.warning(
            "[initialize-manager] all field-officer agroStats calls returned no data — "
            "check EVENTS_API_URL /field-officers/{id}/agroStats?end_date=... and HTTP status in logs above",
        )
    return out


async def run_manager_dashboard_cache(user_id: int) -> Dict[str, Any]:
    """
    Cache dashboard aggregates (agro/harvest/stress/indices) for manager plots.
    Caller must have already populated mgr_contact cache for user_id.
    """
    profile = redis_manager.get_manager_contact_cache(user_id)
    if not profile or profile.get("error"):
        return {"ok": False, "error": "manager contact cache missing/failed"}

    public_plots = redis_manager.get("public_plots")
    if not public_plots:
        return {"ok": False, "error": "public_plots cache missing"}

    _dash_status_key = f"mgr_agro_status:{user_id}"
    redis_manager.set(_dash_status_key, "processing", ttl=86400)
    logger.info(
        "[initialize-manager] dashboard cache: REDIS SET key=%s value=processing ttl=86400",
        _dash_status_key,
    )

    try:
        manager_field_officers = profile.get("field_officers") or []
        alias_to_field_officer_id: Dict[str, Any] = {}
        manager_field_officer_ids: set = set()
        for fo in manager_field_officers:
            fo_id = fo.get("id")
            if fo_id is not None:
                manager_field_officer_ids.add(str(fo_id))
            alias = _alias_from_name(fo.get("name"))
            if fo_id is not None and alias:
                alias_to_field_officer_id[alias] = fo_id

        manager_farmers = profile.get("farmers") or []
        manager_farmer_ids = set()
        manager_farmer_names = set()
        for f in manager_farmers:
            fid = f.get("id")
            if fid is not None:
                manager_farmer_ids.add(str(fid))
            name = f.get("name")
            if name:
                manager_farmer_names.add(str(name).strip().lower())

        field_officer_plots: Dict[Any, set] = {}
        farmer_plots: Dict[Any, set] = {}
        all_plot_ids: set = set()

        for officer in public_plots.get("field_officers", []) or []:
            officer_first = officer.get("first_name") or ""
            officer_name_alias = str(officer_first).strip().lower() or None
            officer_id = officer.get("id")

            for farmer in officer.get("farmers", []) or []:
                farmer_id = farmer.get("id") or farmer.get("fastapi_farmer_id") or farmer.get("farmer_id") or None
                farmer_name = farmer.get("name") or farmer.get("full_name") or ""
                farmer_name_l = str(farmer_name).strip().lower()

                is_manager_farmer = False
                if farmer_id is not None and str(farmer_id) in manager_farmer_ids:
                    is_manager_farmer = True
                elif farmer_name_l and farmer_name_l in manager_farmer_names:
                    is_manager_farmer = True

                if not is_manager_farmer:
                    continue

                plot_list = farmer.get("plots", []) or []
                public_fo_alias = farmer.get("field_officer") or officer_name_alias or _alias_from_name(officer.get("name"))
                if isinstance(public_fo_alias, str):
                    public_fo_alias = public_fo_alias.strip().lower()
                else:
                    public_fo_alias = None

                resolved_fo_id = None
                if officer_id is not None and str(officer_id) in manager_field_officer_ids:
                    resolved_fo_id = officer_id
                if resolved_fo_id is None and public_fo_alias:
                    resolved_fo_id = alias_to_field_officer_id.get(public_fo_alias)

                for plot in plot_list:
                    plot_id = (
                        plot.get("fastapi_plot_id")
                        or plot.get("id")
                        or plot.get("plot_id")
                        or plot.get("plot_name")
                    )
                    if plot_id is None:
                        continue
                    plot_id = str(plot_id)
                    all_plot_ids.add(plot_id)
                    if resolved_fo_id is not None:
                        field_officer_plots.setdefault(resolved_fo_id, set()).add(plot_id)
                    if farmer_id is not None:
                        farmer_plots.setdefault(str(farmer_id), set()).add(plot_id)

        logger.info(
            "[initialize-manager] dashboard cache: plot map built user_id=%s "
            "distinct_plots=%s field_officer_plot_groups=%s farmer_plot_groups=%s",
            user_id,
            len(all_plot_ids),
            len(field_officer_plots),
            len(farmer_plots),
        )
        if not all_plot_ids:
            logger.warning(
                "[initialize-manager] dashboard cache: no plots matched manager farmers in public_plots — "
                "mgr_allowed_plots* will be empty; check public_plots vs contact-details farmer ids/names",
            )

        for fo_id, plots_set in field_officer_plots.items():
            k = f"mgr_allowed_plots:{user_id}:{fo_id}"
            redis_manager.set(k, list(plots_set), ttl=86400)
            logger.info(
                "[initialize-manager] dashboard cache: REDIS SET key=%s ttl=86400 plot_count=%s",
                k,
                len(plots_set),
            )
        for farmer_id, plots_set in farmer_plots.items():
            k = f"mgr_allowed_farmer_plots:{user_id}:{farmer_id}"
            redis_manager.set(k, list(plots_set), ttl=86400)
            logger.info(
                "[initialize-manager] dashboard cache: REDIS SET key=%s ttl=86400 plot_count=%s",
                k,
                len(plots_set),
            )
        _plots_all_key = f"mgr_allowed_plots_all:{user_id}"
        redis_manager.set(_plots_all_key, list(all_plot_ids), ttl=86400)
        logger.info(
            "[initialize-manager] dashboard cache: REDIS SET key=%s ttl=86400 plot_count=%s",
            _plots_all_key,
            len(all_plot_ids),
        )

        today = datetime.now().strftime("%Y-%m-%d")
        api = get_api_service(None)

        agro_raw: Dict[str, Any] = {}
        _events_agro_url = f"{EVENTS_API_URL}/plots/agroStats"
        try:
            logger.info(
                "[initialize-manager] dashboard cache: calling GET %s params end_date=%s",
                _events_agro_url,
                today,
            )
            resp = await api.client.get(
                _events_agro_url,
                params={"end_date": today},
                headers=api._get_headers(),
            )
            if resp.status_code == 200 and isinstance(resp.json(), dict):
                agro_raw = resp.json()
                logger.info(
                    "[initialize-manager] dashboard cache: events agroStats ← success status=200 keys_in_payload=%s",
                    len(agro_raw),
                )
            else:
                logger.warning(
                    "[initialize-manager] dashboard cache: events agroStats ← non-200 or non-dict status=%s",
                    getattr(resp, "status_code", None),
                )
        except Exception as ex:
            logger.warning(
                "[initialize-manager] dashboard cache: events agroStats ← exception %s",
                ex,
            )
            agro_raw = {}

        _plots_agro_written = 0
        for plot_id in all_plot_ids:
            agro = None
            if plot_id in agro_raw:
                agro = agro_raw.get(plot_id)
            else:
                for agro_k, v in agro_raw.items():
                    if str(agro_k).replace('"', "") == plot_id:
                        agro = v
                        break
            if agro is not None:
                pk = f"agro_stats_{plot_id}_{today}"
                redis_manager.set(pk, agro, ttl=3600)
                _plots_agro_written += 1
        logger.info(
            "[initialize-manager] dashboard cache: per-plot agro from bulk map → REDIS writes=%s ttl=3600 key_pattern=agro_stats_{plot_id}_%s",
            _plots_agro_written,
            today,
        )

        sem = asyncio.Semaphore(6)

        async def process_plot(pid: str):
            async with sem:
                try:
                    harvest = await api.get_harvest_status(pid)
                    redis_manager.set(f"harvest_status_{pid}", harvest, ttl=3600)
                except Exception:
                    pass
                try:
                    stress = await api.get_stress_events(pid)
                    redis_manager.set(f"stress_{pid}", stress, ttl=3600)
                except Exception:
                    pass
                try:
                    indices = await api.get_field_indices(pid, start_date=None, end_date=today)
                    redis_manager.set(f"indices_{pid}_None_{today}", indices, ttl=43200)
                except Exception:
                    pass

        if all_plot_ids:
            logger.info(
                "[initialize-manager] dashboard cache: parallel per-plot harvest/stress/indices for plot_count=%s (semaphore=6)",
                len(all_plot_ids),
            )
        await asyncio.gather(*[process_plot(pid) for pid in all_plot_ids])
        if all_plot_ids:
            logger.info(
                "[initialize-manager] dashboard cache: per-plot Redis keys set "
                "(harvest_status_{plot}, stress_{plot}, indices_{plot}_None_%s ttl=43200)",
                today,
            )

        redis_manager.set(_dash_status_key, "ready", ttl=86400)
        logger.info(
            "[initialize-manager] dashboard cache: REDIS SET key=%s value=ready ttl=86400 — dashboard phase complete user_id=%s",
            _dash_status_key,
            user_id,
        )
        return {
            "ok": True,
            "user_id": user_id,
            "total_plots": len(all_plot_ids),
            "field_officers_mapped": len(field_officer_plots),
            "farmer_contacts_mapped": len(farmer_plots),
        }
    except Exception as e:
        logger.exception("run_manager_dashboard_cache failed user_id=%s", user_id)
        redis_manager.set(_dash_status_key, "failed", ttl=86400)
        logger.error(
            "[initialize-manager] dashboard cache: REDIS SET key=%s value=failed ttl=86400",
            _dash_status_key,
        )
        return {"ok": False, "error": str(e)}


def _manager_cache_gate_response(user_id: Optional[int]):
    """Require initialized manager cache before /chat/manager (farmer-style gate)."""
    if user_id is None:
        return {
            "intent": "general",
            "language": "english",
            "response": "user_id is required. Pass the same user_id used with POST /initialize-manager.",
            "data": {"error": "user_id_required"},
        }
    status = redis_manager.get_manager_contact_status(user_id)
    if status is None:
        return {
            "intent": "general",
            "language": "english",
            "response": "Manager workspace not initialized. Please call POST /initialize-manager with your Bearer token first.",
            "data": {"error": "manager_not_initialized"},
        }
    if status == "processing":
        return {
            "intent": "general",
            "language": "english",
            "response": "Manager data is still loading. Please wait...",
            "data": {"status": "processing"},
        }
    if status == "failed":
        return {
            "intent": "general",
            "language": "english",
            "response": "Manager data failed to load. Call POST /initialize-manager again with a valid token.",
            "data": {"status": "failed"},
        }
    if status != "ready":
        return {
            "intent": "general",
            "language": "english",
            "response": "Manager cache is not ready. Call POST /initialize-manager.",
            "data": {"status": status},
        }
    cached = redis_manager.get_manager_contact_cache(user_id)
    if not cached:
        return {
            "intent": "general",
            "language": "english",
            "response": "Manager cache is missing. Call POST /initialize-manager again.",
            "data": {"error": "manager_cache_missing"},
        }
    return None


@app.post("/chat/farmer")
async def chat(request: ChatRequest):
    auth_token = None
    timer = Timer()

    user_id = request.user_id 
    plot_id = request.plot_id 
    plot_id = str(plot_id)

    is_simple_greeting = _is_farmer_general_message(request.message)
    thread_id = f"{user_id}_{plot_id}"
    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }
    snapshot = graph.get_state(config)
    previous_values = snapshot.values if snapshot else {}
    
    if previous_values:
        conv_state = previous_values.get('conversation_state')
        
        if previous_values.get("messages"):
            for i, msg in enumerate(previous_values["messages"][-6:], 1):
                role = "Farmer" if msg.__class__.__name__ == "HumanMessage" else "Assistant"
                content_preview = msg.content[:150] + "..." if len(msg.content) > 150 else msg.content
                print(f"   {i}. {role}: {content_preview}")
    else:
        print("⚠️  No previous state - this is the FIRST message in conversation")
    print("="*80 + "\n")
 
    if previous_values.get("messages"):
        messages = previous_values["messages"]
    else:
        messages = []

    messages.append(HumanMessage(content=request.message))

    previous_intent = previous_values.get("intent")
    previous_entities = previous_values.get("entities", {})
    previous_conversation_state = previous_values.get("conversation_state")
    previous_language = previous_values.get("user_language")

    state = {
        "messages": messages,
        "user_language": request.language or previous_language or "en",
        "intent": None, 
        "entities": {},
        "conversation_state": previous_conversation_state, 
        "context": {
            "plot_id": request.plot_id,
            "user_id": request.user_id,
            "auth_token": auth_token,
        },
        "analysis": None,
        "final_response": None
    }

    # Early general-intent short-circuit (same intent-first flow as field-officer):
    # skip farm-context/cache/domain pipeline for obvious greetings/chitchat.
    if is_simple_greeting:
        result = await graph.ainvoke(state, config)
        return {
            "language": result.get("user_language"),
            "intent": result.get("intent"),
            "entities": result.get("entities"),
            "context": result.get("context"),
            "analysis": result.get("analysis"),
            "response": result.get("final_response")
        }

   
    auto_err,farm_context = await _ensure_plot_ready_for_chat(plot_id)
    if auto_err:
        return auto_err

    timer.step("farm context fetch")
    ctx_err = _farm_context_error_response(farm_context)
    if ctx_err:
        return ctx_err

    state["context"].update(farm_context)

    logger.info(f"PLOT DEBUG → plot_id={state['context'].get('plot_id')} "
                f"lat={state['context'].get('lat')} "
                f"lon={state['context'].get('lon')}")
      
    status = redis_manager.get_plot_status(plot_id)
    timer.step("plot status fetch")
    if status != "ready":
        return {
                "status": status,
                "message": "Plot data still loading. Please wait..."
        }
    
    cached = redis_manager.get_plot_cached_data(plot_id)
    timer.step("redis sections fetch")
    state["context"]["cached_data"] = cached

    thread_id = f"{user_id}_{plot_id}"
    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }
    result = await graph.ainvoke(state, config)
    timer.step("langgraph execution")
    
    response_preview = result.get('final_response', '')[:200] + "..." if len(result.get('final_response', '')) > 200 else result.get

    timer.total()
    
    return {
        "language": result.get("user_language"),
        "intent": result.get("intent"),
        "entities": result.get("entities"),
        "context": result.get("context"),
        "analysis": result.get("analysis"),
        "response": result.get("final_response")
    }


VOICE_ERROR_COULDNT_HEAR = "Sorry, I couldn't hear that. Please try again."
VOICE_ERROR_CHATBOT = "I'm having trouble right now. Please try again shortly."


@app.post("/voicebot/farmer")
async def voice_chat(request: VoiceChatRequest):
    auth_token = None

    user_id = request.user_id
    plot_id = str(request.plot_id)
    include_audio = request.include_audio is not False

    # Frontend performs STT. Backend accepts only transcribed text for this endpoint.
    user_message = (request.message or "").strip()
    user_message = " ".join(user_message.split())

    if not user_message:
        tts_lang = get_tts_lang(request.language, VOICE_ERROR_COULDNT_HEAR, request.language)
        speak_text = "No transcribed text received from frontend. Please send message text."

        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

        return {
            "language": tts_lang,
            "response": speak_text,
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": None,
            "error": "text_input_required",
        }

    thread_id = f"{user_id}_{plot_id}"
    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    snapshot = graph.get_state(config)
    previous_values = snapshot.values if snapshot else {}

    if previous_values.get("messages"):
        messages = previous_values["messages"]
    else:
        messages = []

    messages.append(HumanMessage(content=user_message))
    previous_conversation_state = previous_values.get("conversation_state")
    previous_language = previous_values.get("user_language")

    state = {
        "messages": messages,
        "user_language": request.language or previous_language or "en",
        "intent": None,
        "entities": {},
        "conversation_state": previous_conversation_state,
        "context": {
            "plot_id": plot_id,
            "user_id": user_id,
            "auth_token": auth_token,
        },
        "analysis": None,
        "final_response": None
    }

    # Keep voice behavior aligned with /chat/farmer for general greetings.
    if _is_farmer_general_message(user_message):
        try:
            result = await graph.ainvoke(state, config)
        except Exception:
            logger.exception("voicebot/farmer: graph.ainvoke failed in general-intent short-circuit")
            speak_text = VOICE_ERROR_CHATBOT
            tts_lang = get_tts_lang(request.language, speak_text, request.language)

            audio_base64_out = None
            if include_audio:
                audio_bytes = await text_to_speech(speak_text, tts_lang)
                audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

            return {
                "language": tts_lang,
                "response": speak_text,
                "speak_text": speak_text,
                "audio_base64": audio_base64_out,
                "transcribed": user_message,
                "error": "chatbot_error",
            }

        final_response = result.get("final_response") or ""
        user_language = result.get("user_language")
        tts_lang = get_tts_lang(
            user_language,
            final_response,
            request.language,
        )
        # speak_text = clean_text_for_tts(final_response)
        speak_text = normalize_text_for_tts(final_response, user_language)

        audio_base64_out = None
        if include_audio and speak_text:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

        return {
            "language": result.get("user_language"),
            "intent": result.get("intent"),
            "entities": result.get("entities"),
            "context": result.get("context"),
            "analysis": result.get("analysis"),
            "response": final_response,
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message,
            "error": None,
        }

    auto_err = await _ensure_plot_ready_for_chat(plot_id)
    if auto_err:
        return auto_err

    farm_context = redis_manager.get_farm_context(plot_id)
    ctx_err = _farm_context_error_response(farm_context)
    if ctx_err:
        return ctx_err

    state["context"].update(farm_context)

    status = redis_manager.get_plot_status(plot_id)
    if status != "ready":
        return {
            "status": status,
            "message": "Plot data still loading. Please wait..."
        }

    cached = redis_manager.get_plot_cached_data(plot_id)
    state["context"]["cached_data"] = cached

    try:
        result = await graph.ainvoke(state, config)

    except Exception:
        # HTTP stays 200 but JSON carries error; TTS below is the short fallback phrase.
        # Log real cause—router/TTS logs alone look like "success" while this branch ran.
        logger.exception("voicebot/farmer: graph.ainvoke failed after request accepted")
        speak_text = VOICE_ERROR_CHATBOT
        tts_lang = get_tts_lang(request.language, speak_text, request.language)

        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

        return {
            "language": tts_lang,
            "response": speak_text,
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message,
            "error": "chatbot_error",
        }

    final_response = result.get("final_response") or ""
    user_language = result.get("user_language")
    tts_lang = get_tts_lang(
        user_language,
        final_response,
        request.language,
    )

    # speak_text = final_response
    # speak_text = clean_text_for_tts(final_response)
    speak_text = normalize_text_for_tts(final_response, user_language)
    audio_base64_out = None

    if include_audio and speak_text:
        audio_bytes = await text_to_speech(speak_text, tts_lang)
        audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

    return {
        "language": result.get("user_language"),
        "intent": result.get("intent"),
        "entities": result.get("entities"),
        "context": result.get("context"),
        "analysis": result.get("analysis"),
        "response": final_response,
        "speak_text": speak_text,
        "audio_base64": audio_base64_out,
        "transcribed": user_message,
        "error": None,
    }

@app.post("/refresh-plot")
async def refresh_plot(request: InitializePlotRequest):
    plot_id = request.plot_id

    logger.info(f"🔄 Refreshing plot {plot_id} (safe refresh)")

    redis_manager.set_plot_status(plot_id, "processing")

    init_result = await run_initialization(plot_id, None)
    status = redis_manager.get_plot_status(plot_id)
    farm_context = redis_manager.get_farm_context(plot_id)

    if (
        init_result.get("ok")
        and status == "ready"
        and farm_context
        and not farm_context.get("error")
    ):
        return {
            "ok": True,
            "status": "ready",
            "message": "Plot refreshed successfully.",
        }

    reason = init_result.get("reason") or "refresh_failed"
    return {
        "ok": False,
        "status": status or "failed",
        "error": reason,
        "message": f"Plot refresh failed: {reason}",
    }

@app.post("/refresh-public-plots")
async def refresh_public_plots():
    print("\n🔄 Refreshing public plots...\n")

    api = get_api_service(None)

    try:
        redis_manager.client.delete("public_plots")
        data = await api.get_public_plots()

        if "error" not in data:
            redis_manager.set("public_plots", data, ttl=86400)
            logger.info("✅ Public plots refreshed successfully")

            return {
                "status": "success",
                "message": "Public plots refreshed successfully"
            }
        else:
            logger.error(f"❌ Failed to refresh public plots: {data}")

            return {
                "status": "fail",
                "message": "API returned error"
            }
    except Exception as e:
        logger.exception("❌ Refresh public plots failed")

        return {
            "status": "fail",
            "message": str(e)
        }

@app.get("/debug/clear-cache")
async def clear_cache():
    redis_manager.client.flushdb()
    return {"status": "cache cleared"}

# -------*-------*---------*---------*----------*--------*-------*--------*--------*---------*-------*-------*

@app.post("/chat/field_officer", response_model=ChatResponse)
async def chat(req: ChatRequest):

    try:
        # Use LangGraph memory with a stable thread_id for field officer
        user_id = req.user_id
        plot_id = req.plot_id
        thread_id = f"fo_{user_id}_{plot_id}" if plot_id is not None else f"fo_{user_id}"
        config = {
            "configurable": {
                "thread_id": thread_id
            }
        }

        # Restore previous conversation state (if any)
        snapshot = fo_graph.get_state(config)
        previous_values = snapshot.values if snapshot else {}

        # Build rolling message history similar to farmer chat
        if previous_values.get("messages"):
            messages = previous_values["messages"]
        else:
            messages = []

        messages.append(HumanMessage(content=req.message))

        previous_language = previous_values.get("user_language")
        previous_entities = previous_values.get("entities", {})
        previous_conversation_state = previous_values.get("conversation_state")

        state = {
            # Keep existing FO contract (input/final_output) while also storing messages
            "input": req.message,
            "messages": messages,
            "user_language": previous_language,
            "intent": None,
            "entities": previous_entities,
            "conversation_state": previous_conversation_state,
            "context": {
                "user_id": req.user_id,
                "plot_id": req.plot_id
            }
        }

        result = await fo_graph.ainvoke(state, config)

        final_resp = result.get("final_output", "No response generated")
        return { 
            "response": final_resp,
            "intent": result.get("intent"),
            "analysis": result.get("analysis")
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voicebot/field-officer")
async def voice_chat_field_officer(request: VoiceChatRequest):
    user_id = request.user_id
    plot_id = str(request.plot_id) if request.plot_id is not None else None
    include_audio = request.include_audio is not False

    user_message = (request.message or "").strip()

    if not user_message and request.audio_base64:
        transcribed, _ = transcribe_audio_base64(
            request.audio_base64, request.content_type
        )
        user_message = (transcribed or "").strip()

    if not user_message:
        tts_lang = "en"
        speak_text = VOICE_ERROR_COULDNT_HEAR

        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

        return {
            "language": tts_lang,
            "response": speak_text,
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": None,
            "error": "voice_input_failed",
        }

    thread_id = f"fo_{user_id}_{plot_id}" if plot_id is not None else f"fo_{user_id}"
    config = {
        "configurable": {
            "thread_id": thread_id
        }
    }

    snapshot = fo_graph.get_state(config)
    previous_values = snapshot.values if snapshot else {}

    if previous_values.get("messages"):
        messages = previous_values["messages"]
    else:
        messages = []

    messages.append(HumanMessage(content=user_message))
    previous_language = previous_values.get("user_language")
    previous_entities = previous_values.get("entities", {})
    previous_conversation_state = previous_values.get("conversation_state")

    state = {
        "input": user_message,
        "messages": messages,
        "user_language": previous_language,
        "intent": None,
        "entities": previous_entities,
        "conversation_state": previous_conversation_state,
        "context": {
            "user_id": user_id,
            "plot_id": plot_id
        }
    }

    try:
        result = await fo_graph.ainvoke(state, config)
    except Exception:
        speak_text = VOICE_ERROR_CHATBOT
        tts_lang = "en"

        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

        return {
            "language": tts_lang,
            "response": speak_text,
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message,
            "error": "chatbot_error",
        }

    final_response = result.get("final_output") or ""
    user_language = result.get("user_language")
    tts_lang = get_tts_lang(user_language)

    speak_text = final_response
    audio_base64_out = None

    if include_audio and speak_text:
        audio_bytes = await text_to_speech(speak_text, tts_lang)
        audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

    return {
        "language": user_language,
        "intent": result.get("intent"),
        "analysis": result.get("analysis"),
        "response": final_response,
        "speak_text": speak_text,
        "audio_base64": audio_base64_out,
        "transcribed": user_message if request.audio_base64 else None,
        "error": None,
    }


# ------- MANAGER ASSISTANT ------- #

@app.post("/chat/manager")
async def chat_manager(req: ManagerChatRequest, credentials: HTTPAuthorizationCredentials = Security(security)):
    try:
        auth_token = credentials.credentials if credentials else None
        if not auth_token:
            raise HTTPException(status_code=401, detail="Missing Authorization header")
        user_id = _extract_user_id_from_token(auth_token)
        if not user_id:
            raise HTTPException(status_code=400, detail="user_id missing and could not be decoded from token")

        plot_id = str(req.plot_id)
        field_officer_id = None
        farmer_id = None

        gate = _manager_cache_gate_response(user_id)
        if gate:
            return gate

        thread_id = f"mgr_{user_id}_{plot_id}"
        config = {"configurable": {"thread_id": thread_id}}

        snapshot = mgr_graph.get_state(config)
        previous_values = snapshot.values if snapshot else {}
        messages = previous_values.get("messages", [])
        messages.append(HumanMessage(content=req.message))

        previous_language = previous_values.get("user_language")
        previous_entities = previous_values.get("entities", {})
        previous_conversation_state = previous_values.get("conversation_state")
        previous_context = previous_values.get("context", {})
        auth_token = auth_token or previous_context.get("auth_token")
        cached_profile = redis_manager.get_manager_contact_cache(user_id)
        plot_cached = redis_manager.get_plot_cached_data(plot_id) or {}

        # Resolve selected plot_id from manager cached agro (even when field_officer_id
        # is not provided in request body).
        resolved_fo_id, matched_agro = resolve_manager_plot_cache(
            user_id=user_id,
            plot_id=plot_id,
            field_officer_id=field_officer_id,
            cached_data=plot_cached,
        )
        if field_officer_id is None:
            field_officer_id = resolved_fo_id
        if isinstance(matched_agro, dict) and matched_agro:
            plot_cached["agro"] = matched_agro
        if not manager_has_usable_plot_dashboard_data(
            user_id, field_officer_id, plot_id, plot_cached
        ):
            return {
                "intent": "general",
                "language": "english",
                "response": "Plot data not found in manager cache for selected plot_id. Run POST /initialize-manager and retry.",
                "data": {"error": "plot_data_not_cached_for_plot_id", "plot_id": plot_id},
            }

        # Keep validation checks when optional ids are provided.
        if field_officer_id is not None:
            allowed_plots = redis_manager.get(f"mgr_allowed_plots:{user_id}:{field_officer_id}")
            if allowed_plots:
                allowed_plot_set = {str(pid) for pid in (allowed_plots or [])}
                if plot_id not in allowed_plot_set:
                    return {
                        "intent": "general",
                        "language": "english",
                        "response": "Selected plot does not belong to the chosen field-officer. Please select a valid combination.",
                        "data": {"error": "plot_field_officer_mismatch"},
                    }

        if farmer_id is not None:
            allowed_farmer_plots = redis_manager.get(f"mgr_allowed_farmer_plots:{user_id}:{farmer_id}")
            if allowed_farmer_plots and plot_id not in {str(pid) for pid in allowed_farmer_plots}:
                return {
                    "intent": "general",
                    "language": "english",
                    "response": "Selected plot does not belong to the chosen farmer. Please select a valid combination.",
                    "data": {"error": "plot_farmer_mismatch"},
                }

        state = {
            "input": req.message,
            "messages": messages,
            "user_language": previous_language,
            "intent": None,
            "entities": previous_entities,
            "conversation_state": previous_conversation_state,
            "context": {
                "user_id": user_id,
                "plot_id": plot_id,
                "auth_token": auth_token,
                "cached_manager_contact": cached_profile,
                "cached_data": plot_cached,
                "field_officer_id": field_officer_id,
                "farmer_id": farmer_id,
            },
            "analysis": None,
            "final_output": None,
            "final_json": None,
        }

        result = await mgr_graph.ainvoke(state, config)
        payload = result.get("final_json") or {
            "intent": result.get("intent") or "general",
            "language": result.get("user_language") or "english",
            "response": result.get("final_output") or "No response generated.",
        }
        if "data" not in payload and result.get("analysis"):
            payload["data"] = result.get("analysis")
        return payload
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voicebot/manager")
async def voice_chat_manager(request: VoiceChatRequest):
    user_id = request.user_id
    include_audio = request.include_audio is not False
    user_message = (request.message or "").strip()

    if not user_message and request.audio_base64:
        transcribed, _ = transcribe_audio_base64(
            request.audio_base64, request.content_type
        )
        user_message = (transcribed or "").strip()

    if not user_message:
        tts_lang = "en"
        speak_text = VOICE_ERROR_COULDNT_HEAR
        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None
        return {
            "intent": "general",
            "language": tts_lang,
            "response": speak_text,
            "data": {},
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": None,
            "error": "voice_input_failed",
        }

    gate = _manager_cache_gate_response(user_id)
    if gate:
        tts_lang = "en"
        speak_text = gate.get("response") or ""
        audio_base64_out = None
        if include_audio and speak_text:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None
        out = dict(gate)
        out.update(
            {
                "speak_text": speak_text,
                "audio_base64": audio_base64_out,
                "transcribed": user_message,
                "error": "manager_cache_gate",
            }
        )
        return out

    cached_profile = redis_manager.get_manager_contact_cache(user_id)
    plot_id = str(request.plot_id) if request.plot_id is not None else None
    plot_cached = redis_manager.get_plot_cached_data(plot_id) if plot_id else {}

    thread_id = f"mgr_{user_id}"
    config = {"configurable": {"thread_id": thread_id}}

    snapshot = mgr_graph.get_state(config)
    previous_values = snapshot.values if snapshot else {}
    messages = previous_values.get("messages", [])
    messages.append(HumanMessage(content=user_message))

    state = {
        "input": user_message,
        "messages": messages,
        "user_language": previous_values.get("user_language"),
        "intent": None,
        "entities": previous_values.get("entities", {}),
        "conversation_state": previous_values.get("conversation_state"),
        "context": {
            "user_id": user_id,
            "plot_id": plot_id,
            "auth_token": request.auth_token or (previous_values.get("context", {}) or {}).get("auth_token"),
            "cached_manager_contact": cached_profile,
            "cached_data": plot_cached,
        },
        "analysis": None,
        "final_output": None,
        "final_json": None,
    }

    try:
        result = await mgr_graph.ainvoke(state, config)
    except Exception:
        speak_text = VOICE_ERROR_CHATBOT
        tts_lang = "en"
        audio_base64_out = None
        if include_audio:
            audio_bytes =  awaittext_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None
        return {
            "intent": "general",
            "language": tts_lang,
            "response": speak_text,
            "data": {},
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message,
            "error": "chatbot_error",
        }

    payload = result.get("final_json") or {
        "intent": result.get("intent") or "general",
        "language": result.get("user_language") or "english",
        "response": result.get("final_output") or "",
    }
    if "data" not in payload and result.get("analysis"):
        payload["data"] = result.get("analysis")

    tts_lang = get_tts_lang(payload.get("language"))
    speak_text = payload.get("response", "")
    audio_base64_out = None
    if include_audio and speak_text:
        audio_bytes = await text_to_speech(speak_text, tts_lang)
        audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

    payload.update(
        {
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message if request.audio_base64 else None,
            "error": None,
        }
    )
    return payload


# ------- OWNER ASSISTANT ------- #

@app.post("/chat/owner")
async def chat_owner(req: ChatRequest):
    try:
        user_id = req.user_id
        thread_id = f"own_{user_id}"
        config = {"configurable": {"thread_id": thread_id}}

        snapshot = own_graph.get_state(config)
        previous_values = snapshot.values if snapshot else {}
        messages = previous_values.get("messages", [])
        messages.append(HumanMessage(content=req.message))

        previous_language = previous_values.get("user_language")
        previous_entities = previous_values.get("entities", {})
        previous_conversation_state = previous_values.get("conversation_state")

        state = {
            "input": req.message,
            "messages": messages,
            "user_language": previous_language,
            "intent": None,
            "entities": previous_entities,
            "conversation_state": previous_conversation_state,
            "context": {
                "user_id": req.user_id,
                "plot_id": req.plot_id,
            },
            "analysis": None,
            "final_output": None,
            "final_json": None,
        }

        result = await own_graph.ainvoke(state, config)
        payload = result.get("final_json") or {
            "intent": result.get("intent") or "general",
            "language": result.get("user_language") or "english",
            "response": result.get("final_output") or "No response generated.",
        }
        if "data" not in payload and result.get("analysis"):
            payload["data"] = result.get("analysis")
        return payload
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voicebot/owner")
async def voice_chat_owner(request: VoiceChatRequest):
    user_id = request.user_id
    include_audio = request.include_audio is not False
    user_message = (request.message or "").strip()

    if not user_message and request.audio_base64:
        transcribed, _ = transcribe_audio_base64(
            request.audio_base64, request.content_type
        )
        user_message = (transcribed or "").strip()

    if not user_message:
        tts_lang = "en"
        speak_text = VOICE_ERROR_COULDNT_HEAR
        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None
        return {
            "intent": "general",
            "language": tts_lang,
            "response": speak_text,
            "data": {},
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": None,
            "error": "voice_input_failed",
        }

    thread_id = f"own_{user_id}"
    config = {"configurable": {"thread_id": thread_id}}

    snapshot = own_graph.get_state(config)
    previous_values = snapshot.values if snapshot else {}
    messages = previous_values.get("messages", [])
    messages.append(HumanMessage(content=user_message))

    state = {
        "input": user_message,
        "messages": messages,
        "user_language": previous_values.get("user_language"),
        "intent": None,
        "entities": previous_values.get("entities", {}),
        "conversation_state": previous_values.get("conversation_state"),
        "context": {"user_id": user_id, "plot_id": request.plot_id},
        "analysis": None,
        "final_output": None,
        "final_json": None,
    }

    try:
        result = await own_graph.ainvoke(state, config)
    except Exception:
        speak_text = VOICE_ERROR_CHATBOT
        tts_lang = "en"
        audio_base64_out = None
        if include_audio:
            audio_bytes = await text_to_speech(speak_text, tts_lang)
            audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None
        return {
            "intent": "general",
            "language": tts_lang,
            "response": speak_text,
            "data": {},
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message,
            "error": "chatbot_error",
        }

    payload = result.get("final_json") or {
        "intent": result.get("intent") or "general",
        "language": result.get("user_language") or "english",
        "response": result.get("final_output") or "",
    }
    if "data" not in payload and result.get("analysis"):
        payload["data"] = result.get("analysis")

    tts_lang = get_tts_lang(payload.get("language"))
    speak_text = payload.get("response", "")
    audio_base64_out = None
    if include_audio and speak_text:
        audio_bytes = await text_to_speech(speak_text, tts_lang)
        audio_base64_out = base64.b64encode(audio_bytes).decode("utf-8") if audio_bytes else None

    payload.update(
        {
            "speak_text": speak_text,
            "audio_base64": audio_base64_out,
            "transcribed": user_message if request.audio_base64 else None,
            "error": None,
        }
    )
    return payload





# -------*-------*---------*---------*----------*--------*-------*--------*--------*---------*-------*-------*

@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "message": "Service is running"
    }


# if __name__ == "__main__":
#     uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)

