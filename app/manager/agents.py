
import asyncio
import json
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from langchain_core.messages import AIMessage

from app.domain.dashboard.indices import FieldIndices
from app.field_officer.agents import (
    call_llm,
    extract_json,
    guide_agent as fo_guide_agent,
    general_agent as fo_general_agent,
)
from app.memory.redis_manager import redis_manager
from app.services.api_service import get_api_service, EVENTS_API_URL
    


def _parse_range(value: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    if not value or value.lower() == "all":
        return None, None
    cleaned = value.strip().replace(" ", "")
    if cleaned.endswith("+"):
        lower = cleaned[:-1]
        try:
            return float(lower), None
        except ValueError:
            return None, None
    if "-" in cleaned:
        low, high = cleaned.split("-", 1)
        try:
            return float(low), float(high)
        except ValueError:
            return None, None
    return None, None


def _in_range(num: Optional[float], range_text: Optional[str]) -> bool:
    if num is None:
        return False
    low, high = _parse_range(range_text)
    if low is None and high is None:
        return True
    if low is not None and num < low:
        return False
    if high is not None and num > high:
        return False
    return True


async def intent_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    user_input = state.get("input", "")
    messages = state.get("messages", [])

    history_text = ""
    if messages:
        for m in messages[-8:-1]:
            role = "Manager" if m.__class__.__name__ == "HumanMessage" else "Assistant"
            history_text += f"{role}: {m.content}\n"

    previous = state.get("conversation_state") or {}
    print("\n🧠 [MANAGER INTENT AGENT] Started")
    print(f"   User input: {user_input}")
    print(f"   Previous intent: {previous.get('intent') if isinstance(previous, dict) else None}")
    prompt = f"""
        You are an intent + language + entity extractor for CropEye MANAGER Assistant.
        Return ONLY valid JSON.

        Intents:
        - harvesting
        - agroclimatic
        - dashboard
        - manager_profile
        - guide
        - general

        Routing rule:
        - harvesting -> harvest planning and readiness
        - agroclimatic -> weather/soil/brix/yield/organic-carbon/biomass climate analysis
        - dashboard -> crop data, indices, stress, brix, yield, recovery, total area of farmer, organic carbon, 
        - manager_profile -> manager's own field-officer/farmer/plot counts and assigned structure, personal_summary, team_overview
        - guide -> app usage/navigation help
        - general -> greeting and other

        Also extract:
        - query_type (manager-level sub-intent)
        - filters (structured object)

        query_type examples:
        - harvesting: 
        ready_fields -> ready to harvest , partially harvest, harvested , growing
        harvest_schedule
        crop_maturity
        priority_fields
        - agroclimatic: weather_impact, agro_risk, irrigation_suggestion, seasonal_insight
        - dashboard: crop_status_check, biomass_check, yield_info, stress_check, sugar_content_check, indices_check, recovery_rate_check, organic_carbon_check, area_check
        - manager_profile: personal_summary, team_overview

        Area mapping rule (important):
        - If user asks about area / acreage of the plot/farmer,
          set query_type = area_check.

        Language:
        - Detect actual user language name (not restricted to fixed list)

        Follow-up rule:
        - If message is short/ambiguous, continue previous intent unless clearly changed.

        Previous conversation:
        {json.dumps(previous, ensure_ascii=False)}

        History:
        {history_text}

        Output format:
        {{
        "intent": "harvesting|agroclimatic|dashboard|manager_profile|guide|general",
        "language": "detected language",
        "query_type": "string or null",
        "filters": {{
            "region": null,
            "representative": null,
            "sugarcane_type": null,
            "variety": null,
            "soil_ph_range": null,
            "brix_range": null,
            "yield_range": null,
            "organic_carbon_range": null,
            "biomass_range": null
        }}
        }}

        User: {user_input}
        """
    print("\n🧠 [MANAGER INTENT AGENT] Prompt length:", len(prompt))
    start = time.perf_counter()
    res_text = await call_llm(prompt)
    print("🧠 [MANAGER INTENT AGENT] Response chars:", len(res_text))
    print(f"⏱ [MANAGER INTENT AGENT] LLM time: {time.perf_counter() - start:.3f}s")
    parsed = extract_json(res_text)

    intent = parsed.get("intent") or previous.get("intent") or "general"
    language = parsed.get("language") or state.get("user_language") or "english"
    filters = parsed.get("filters") or {}
    query_type = parsed.get("query_type")

    print("🧭 [MANAGER INTENT AGENT] Parsed intent=", intent)
    print("   language=", language)
    print("   query_type=", query_type)

    state["intent"] = intent
    state["user_language"] = language
    state["entities"] = {
        "intent": intent,
        "language": language,
        "query_type": query_type,
        "filters": filters,
        "plot_id": state.get("context", {}).get("plot_id"),
    }
    state["conversation_state"] = {"intent": intent, "entities": state["entities"]}
    return state


def manager_profile_from_contact_api(data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize GET /users/contact-details/ JSON into manager_profile cache shape."""
    contacts = data.get("contacts") or {}
    if not isinstance(contacts, dict):
        contacts = {}

    owner_raw = contacts.get("owner") or {}
    owner = None
    if isinstance(owner_raw, dict) and owner_raw:
        owner = {
            "id": owner_raw.get("id"),
            "name": owner_raw.get("name"),
            "phone": owner_raw.get("phone"),
        }

    field_officers: List[Dict[str, Any]] = []
    for fo in contacts.get("field_officers") or []:
        if not isinstance(fo, dict):
            continue
        field_officers.append(
            {
                "id": fo.get("id"),
                "name": fo.get("name"),
                "farmers_count": fo.get("farmers_count"),
                "address": fo.get("address"),
                "phone": fo.get("phone") or "",
            }
        )

    farmers: List[Dict[str, Any]] = []
    for f in contacts.get("farmers") or []:
        if not isinstance(f, dict):
            continue
        farmers.append(
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "phone": f.get("phone"),
                "address": f.get("address"),
                "field_officer": f.get("field_officer"),
            }
        )

    summary_raw = data.get("summary") or {}
    if not isinstance(summary_raw, dict):
        summary_raw = {}
    summary = {
        "total_field_officers": summary_raw.get("total_field_officers", 0),
        "total_farmers": summary_raw.get("total_farmers", 0),
    }

    return {
        "user_role": data.get("user_role"),
        "user_name": data.get("user_name"),
        "owner": owner,
        "field_officers": field_officers,
        "farmers": farmers,
        "summary": summary,
        "field_officers_count": summary.get("total_field_officers", 0),
    }


async def manager_profile_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """Use manager contact-details from Redis (populated by POST /initialize-manager)."""
    ctx = state.get("context") or {}
    cached = ctx.get("cached_manager_contact")

    print("\n👤 [MANAGER PROFILE AGENT] Started")
    if cached and isinstance(cached, dict) and not cached.get("error"):
        state["analysis"] = {"manager_profile": cached}
        print("✅ [MANAGER PROFILE AGENT] Using cached contact data summary=", cached.get("summary"))
        return state

    state["analysis"] = {
        "manager_profile": {
            "error": "manager_contact_not_initialized",
            "message": "Call POST /initialize-manager with Bearer token after login, then try again.",
        }
    }
    print("❌ [MANAGER PROFILE AGENT] No cached manager contact data in context")
    return state

# # ================= HARVESTING PLANNER AGENT (FINAL CLEAN) =================

# HARVEST_STAGES = (
#     (150, "Maturity Stage"),
#     (90, "Grand Growth Stage"),
#     (30, "Tillering Stage"),
# )


# # ---------------- HELPERS ---------------- #

# def _to_stage(days: int) -> str:
#     for threshold, stage in HARVEST_STAGES:
#         if days > threshold:
#             return stage
#     return "Germination Stage"


# def _normalize_status(status: Optional[str], days: int) -> str:
#     if not status:
#         if days > 300:
#             return "Ready to Harvest"
#         if days > 270:
#             return "Partially Harvested"
#         return "Growing"

#     s = status.lower()
#     if "ready" in s:
#         return "Ready to Harvest"
#     if "partially" in s:
#         return "Partially Harvested"
#     if "harvested" in s:
#         return "Harvested"
#     return "Growing"


# # ---------------- DATA FETCH ---------------- #

# async def get_filtered_dataset(state: Dict[str, Any]) -> List[Dict]:
#     auth_token = (state.get("context") or {}).get("auth_token")
#     api = get_api_service(auth_token)
#     user_id = (state.get("context") or {}).get("user_id")
#     filters = state.get("entities", {}).get("filters", {})

#     manager_tree = await api.get_manager_field_officers()
#     if not isinstance(manager_tree, dict) or manager_tree.get("error"):
#         return []

#     rows = []
#     plot_ids = set()
#     data_point_to_plot_id: Dict[str, str] = {}

#     for officer in manager_tree.get("field_officers", []):
#         rep_name = f"{officer.get('first_name','')} {officer.get('last_name','')}".strip()

#         for farmer in officer.get("farmers", []):
#             for plot in farmer.get("plots", []):
#                 region = plot.get("taluka") or "Unknown"

#                 for farm in plot.get("farms", []):
#                     plot_id = str(plot.get("fastapi_plot_id") or plot.get("id") or "")
#                     if plot_id:
#                         plot_ids.add(plot_id)

#                     days = 0
#                     if farm.get("plantation_date"):
#                         try:
#                             dt = datetime.fromisoformat(
#                                 farm["plantation_date"].replace("Z", "+00:00")
#                             )
#                             days = (datetime.now(dt.tzinfo) - dt).days
#                         except:
#                             pass

#                     data_point_id = f"{plot.get('id')}-{farm.get('id')}"
#                     if plot_id:
#                         data_point_to_plot_id[data_point_id] = plot_id

#                     rows.append({
#                         "data_point_id": data_point_id,
#                         "plot_id": plot_id,
#                         "plot_no": plot.get("plot_number"),
#                         "region": region,
#                         "representative": rep_name,
#                         "sugarcane_type": farm.get("plantation_type"),
#                         "variety": farm.get("variety") or "Phule 265",
#                         "days": days,
#                         "stage": _to_stage(days),
#                         "area": float(farm.get("area_size") or 0),
#                         "status": _normalize_status(None, days),
#                         "predicted_yield": None,
#                     })

#     # -------- AGRO DATA (PRIMARY SOURCE: initialize-manager cache) -------- #
#     # Use manager cached field-officer agroStats first:
#     # redis key: mgr_agro_stats:{user_id} -> [{field_officer_id, agro_stats:{plot_id: {...}}}, ...]
#     cached_agro_rows = redis_manager.get(f"mgr_agro_stats:{user_id}") if user_id is not None else None
#     agro_by_plot: Dict[str, Dict[str, Any]] = {}
#     if isinstance(cached_agro_rows, list):
#         for entry in cached_agro_rows:
#             if not isinstance(entry, dict):
#                 continue
#             agro_map = entry.get("agro_stats")
#             if not isinstance(agro_map, dict):
#                 continue
#             for k, v in agro_map.items():
#                 if isinstance(v, dict):
#                     agro_by_plot[str(k).replace('"', "").strip()] = v

#     # Fallback to live bulk agroStats only if cache is missing/empty.
#     if not agro_by_plot:
#         today = datetime.now().strftime("%Y-%m-%d")
#         try:
#             resp = await api.client.get(
#                 f"{EVENTS_API_URL}/plots/agroStats",
#                 params={"end_date": today},
#                 headers=api._get_headers(),
#             )
#             live_agro = resp.json() if resp.status_code == 200 else {}
#         except Exception:
#             live_agro = {}
#         if isinstance(live_agro, dict):
#             for k, v in live_agro.items():
#                 if isinstance(v, dict):
#                     agro_by_plot[str(k).replace('"', "").strip()] = v

#     for r in rows:
#         pid = r.get("plot_id") or data_point_to_plot_id.get(r.get("data_point_id", ""))
#         pdata = agro_by_plot.get(str(pid), {}) if pid else {}
#         if pdata:
#             sugar_yield = (pdata.get("brix_sugar", {}) or {}).get("sugar_yield", {}) or {}
#             r["predicted_yield"] = sugar_yield.get("mean", sugar_yield.get("min"))
#             # Use cached Sugarcane_Status from agro stats as primary status source.
#             cached_status = (
#                 pdata.get("Sugarcane_Status")
#                 or pdata.get("harvest_status")
#                 or (pdata.get("harvest_summary") or {}).get("harvest_status")
#             )
#             r["status"] = _normalize_status(cached_status, r["days"])

#     # -------- STATUS -------- #
#     # No per-plot harvest API call here; status comes from cached/lazy-loaded agro map.
#     status_map: Dict[str, Optional[str]] = {
#         (r.get("plot_id") or ""): r.get("status")
#         for r in rows
#         if r.get("plot_id")
#     }
#     for r in rows:
#         r["status"] = _normalize_status(status_map.get(r["plot_id"]), r["days"])

#     # -------- FILTER -------- #
#     def match(key, value, row):
#         if not value or value == "All":
#             return True
#         return str(row.get(key)).lower() == str(value).lower()

#     rows = [
#         r for r in rows
#         if match("region", filters.get("region"), r)
#         and match("representative", filters.get("representative"), r)
#         and match("sugarcane_type", filters.get("sugarcane_type"), r)
#         and match("variety", filters.get("variety"), r)
#     ]

#     return rows


# # ================= MODULE FUNCTIONS ================= #

# def _set_analysis(state, query_type, data):
#     state["analysis"] = {
#         "harvesting": {
#             "query_type": query_type,
#             "result": data
#         }
#     }
#     return state


# async def get_harvest_overview(state):
#     rows = await get_filtered_dataset(state)

#     data = {
#         "total_plots": len(rows),
#         "total_area": round(sum(r["area"] for r in rows), 2),
#         "avg_yield": round(
#             sum((r["predicted_yield"] or 0) for r in rows) / max(len(rows), 1), 2
#         ),
#     }
#     return _set_analysis(state, "overview", data)


# async def get_crop_status(state):
#     rows = await get_filtered_dataset(state)

#     status_counts = {}
#     for r in rows:
#         status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
#     return _set_analysis(state, "crop_status", status_counts)


# async def get_ready_fields(state):
#     rows = await get_filtered_dataset(state)

#     ready = [
#         r for r in rows
#         if r["status"] in ["Ready to Harvest", "Partially Harvested"]
#     ]
#     ready.sort(key=lambda x: -(x["days"] or 0))
#     data = {
#         "count": len(ready),
#         "fields": ready[:15]
#     }
#     return _set_analysis(state, "ready_fields", data)


# async def get_harvest_schedule(state):
#     rows = await get_filtered_dataset(state)

#     data = {
#         "immediate": len([r for r in rows if r["status"] == "Ready to Harvest"]),
#         "next_30_days": len([r for r in rows if 240 <= r["days"] < 300]),
#         "monitoring": len([r for r in rows if r["days"] < 240]),
#     }

#     return _set_analysis(state, "harvest_schedule", data)


# async def get_crop_maturity_distribution(state):
#     rows = await get_filtered_dataset(state)

#     stage_counts = {}
#     for r in rows:
#         stage_counts[r["stage"]] = stage_counts.get(r["stage"], 0) + 1

#     return _set_analysis(state, "crop_maturity", stage_counts)


# async def get_priority_fields(state):
#     rows = await get_filtered_dataset(state)

#     def score(r):
#         return (
#             (20 if r["status"] == "Ready to Harvest" else 0)
#             + (r["days"] / 365 * 60)
#             + (float(r.get("predicted_yield") or 0) * 0.4)
#         )

#     top = sorted(rows, key=score, reverse=True)[:10]

#     return _set_analysis(state, "priority_fields", top)


# # ================= MAIN AGENT ================= #

# async def harvesting_planner_agent(state: Dict[str, Any]) -> Dict[str, Any]:

#     query_type = state.get("entities", {}).get("query_type")

#     if query_type == "ready_fields":
#         return await get_ready_fields(state)

#     elif query_type == "harvest_schedule":
#         return await get_harvest_schedule(state)

#     elif query_type == "crop_maturity":
#         return await get_crop_maturity_distribution(state)

#     elif query_type == "priority_fields":
#         return await get_priority_fields(state)

#     elif query_type == "crop_status_check":
#         return await get_crop_status(state)

#     else:
#         return await get_harvest_overview(state)


# ================= HARVESTING PLANNER AGENT (UPDATED) =================

HARVEST_STAGES = (
    (150, "Maturity Stage"),
    (90, "Grand Growth Stage"),
    (30, "Tillering Stage"),
)

# ---------------- HELPERS ---------------- #

def _to_stage(days: int) -> str:
    for threshold, stage in HARVEST_STAGES:
        if days > threshold:
            return stage
    return "Germination Stage"


def _normalize_status(status: Optional[str]) -> Optional[str]:
    """Normalize API status labels; no day-based fallback defaults."""
    if not status:
        return None
    s = str(status).lower().replace("_", " ").strip()
    if "partially" in s and "harvested" in s:
        return "Partially Harvested"
    if "harvested" in s and "partially" not in s:
        return "Harvested"
    if "ready" in s:
        return "Ready to Harvest"
    if "growing" in s:
        return "Growing"
    return " ".join(w.capitalize() for w in s.split()) if s else None


def _lookup_plot_payload(raw: Dict[str, Any], plot_id: str) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    if plot_id in raw and isinstance(raw.get(plot_id), dict):
        return raw[plot_id]
    quoted = f'"{plot_id}"'
    if quoted in raw and isinstance(raw.get(quoted), dict):
        return raw[quoted]
    for key, value in raw.items():
        if str(key).replace('"', "").strip() == str(plot_id).strip() and isinstance(value, dict):
            return value
    return {}


# ---------------- CORE DATA ---------------- #

async def get_filtered_dataset(state: Dict[str, Any]) -> List[Dict]:
    auth_token = (state.get("context") or {}).get("auth_token")
    api = get_api_service(auth_token)
    filters = (state.get("entities", {}).get("filters") or {}).copy()
    request_filters = (state.get("context") or {}).get("harvest_filters") or {}
    for key in ("region", "representative", "sugarcane_type", "variety"):
        if request_filters.get(key):
            filters[key] = request_filters.get(key)

    manager_tree = await api.get_manager_field_officers()
    if not isinstance(manager_tree, dict) or manager_tree.get("error"):
        return []

    rows = []
    data_point_to_plot_id: Dict[str, str] = {}
    unique_plot_ids: Set[str] = set()

    for officer in manager_tree.get("field_officers", []):
        rep_name = f"{officer.get('first_name','')} {officer.get('last_name','')}".strip()

        for farmer in officer.get("farmers", []):
            for plot in farmer.get("plots", []):
                region = plot.get("taluka") or "Unknown"

                for farm in plot.get("farms", []):
                    plot_id = str(plot.get("fastapi_plot_id") or plot.get("id") or "")
                    if plot_id:
                        unique_plot_ids.add(plot_id)

                    days = 0
                    if farm.get("plantation_date"):
                        try:
                            dt = datetime.fromisoformat(
                                farm["plantation_date"].replace("Z", "+00:00")
                            )
                            days = (datetime.now(dt.tzinfo) - dt).days
                        except:
                            pass

                    data_point_id = f"{plot.get('id')}-{farm.get('id')}"
                    if plot_id:
                        data_point_to_plot_id[data_point_id] = plot_id

                    rows.append({
                        "data_point_id": data_point_id,
                        "plot_id": plot_id,
                        "plot_no": plot.get("plot_number"),
                        "region": region,
                        "representative": rep_name,
                        "sugarcane_type": farm.get("plantation_type"),
                        "variety": farm.get("variety"),
                        "days": days,
                        "stage": _to_stage(days),
                        "area": float(farm.get("area_size") or 0),
                        "distance": None,
                        "brix": None,
                        "recovery": None,
                        "predicted_yield": None,
                        "status": None,
                    })

    # Frontend-equivalent sources:
    # 1) manager hierarchy (above)
    # 2) events /plots/agroStats
    # 3) events /sugarcane-harvest per plot
    today = datetime.now().strftime("%Y-%m-%d")
    agro = await api.get_agro_stats_bulk(end_date=today)
    harvest_status_map = await api.get_harvest_status_bulk(sorted(unique_plot_ids), end_date=today)

    for r in rows:
        pid = r.get("plot_id") or data_point_to_plot_id.get(r.get("data_point_id", ""))
        pdata = _lookup_plot_payload(agro, str(pid)) if pid else {}

        if pdata:
            sugar = pdata.get("brix_sugar", {}) or {}
            r["brix"] = (sugar.get("brix", {}) or {}).get("mean")
            r["recovery"] = (sugar.get("recovery", {}) or {}).get("mean")
            r["predicted_yield"] = (sugar.get("sugar_yield", {}) or {}).get("mean")

        api_status = harvest_status_map.get(str(pid)) if pid else None
        fallback_agro_status = (
            (pdata.get("Sugarcane_Status") if isinstance(pdata, dict) else None)
            or (pdata.get("harvest_status") if isinstance(pdata, dict) else None)
            or (((pdata.get("harvest_summary") or {}).get("harvest_status")) if isinstance(pdata, dict) else None)
        )
        r["status"] = _normalize_status(api_status or fallback_agro_status)

    # -------- FILTER -------- #
    def match(key, value, row):
        if not value or value == "All":
            return True
        return str(row.get(key)).lower() == str(value).lower()

    rows = [
        r for r in rows
        if match("region", filters.get("region"), r)
        and match("representative", filters.get("representative"), r)
        and match("sugarcane_type", filters.get("sugarcane_type"), r)
        and match("variety", filters.get("variety"), r)
    ]

    return rows


# ---------------- DASHBOARD BUILDER ---------------- #

def build_dashboard_like_response(rows):
    total_area = sum(r["area"] for r in rows)

    distance_vals = [float(r["distance"]) for r in rows if r.get("distance") is not None]
    yield_vals = [float(r["predicted_yield"]) for r in rows if r.get("predicted_yield") is not None]
    recovery_vals = [float(r["recovery"]) for r in rows if r.get("recovery") is not None]
    avg_distance = (sum(distance_vals) / len(distance_vals)) if distance_vals else None
    avg_yield = (sum(yield_vals) / len(yield_vals)) if yield_vals else None
    avg_recovery = (sum(recovery_vals) / len(recovery_vals)) if recovery_vals else None

    summary = {
        "total_area": round(total_area, 2),
        "avg_distance": round(avg_distance, 2) if avg_distance is not None else None,
        "expected_yield": round(avg_yield, 2) if avg_yield is not None else None,
        "recovery": round(avg_recovery, 2) if avg_recovery is not None else None,
    }

    # STATUS
    status_counts = {}
    for r in rows:
        status = r.get("status") or "Unknown"
        status_counts[status] = status_counts.get(status, 0) + 1

    # BRIX
    brix_map = {}
    for r in rows:
        day = r.get("days")
        area = r.get("area", 0)
        if day is not None:
            brix_map[day] = brix_map.get(day, 0) + area

    brix_data = [{"day": k, "value": v} for k, v in sorted(brix_map.items())]

    # HARVEST
    harvest_map = {}
    for r in rows:
        day = r.get("days")
        yield_val = r.get("predicted_yield")
        if day is not None and yield_val is not None:
            harvest_map.setdefault(day, []).append(yield_val)

    harvest_data = [
        {
            "day": day,
            "area": sum(vals) / len(vals),
            "count": len(vals),
            "totalYield": sum(vals),
        }
        for day, vals in harvest_map.items()
    ]

    # STAGE
    stage_counts = {}
    for r in rows:
        stage = r.get("stage")
        stage_counts[stage] = stage_counts.get(stage, 0) + 1

    stage_distribution = [{"stage": k, "plots": v} for k, v in stage_counts.items()]

    return {
        "summary": summary,
        "status": status_counts,
        "brix_chart": brix_data,
        "harvest_chart": harvest_data,
        "stage_distribution": stage_distribution,
        "total_plots": len(rows),
    }


# ---------------- MAIN FUNCTIONS ---------------- #

def _set_analysis(state, query_type, data):
    state["analysis"] = {
        "harvesting": {
            "query_type": query_type,
            "result": data
        }
    }
    return state


async def get_harvest_overview(state):
    rows = await get_filtered_dataset(state)
    return _set_analysis(state, "overview", build_dashboard_like_response(rows))


async def get_crop_status(state):
    rows = await get_filtered_dataset(state)
    return _set_analysis(state, "crop_status", build_dashboard_like_response(rows))


async def get_ready_fields(state):
    rows = await get_filtered_dataset(state)
    ready = [r for r in rows if r["status"] in ["Ready to Harvest", "Partially Harvested"]]
    return _set_analysis(state, "ready_fields", build_dashboard_like_response(ready))


async def get_harvest_schedule(state):
    rows = await get_filtered_dataset(state)
    return _set_analysis(state, "harvest_schedule", build_dashboard_like_response(rows))


async def get_crop_maturity_distribution(state):
    rows = await get_filtered_dataset(state)
    return _set_analysis(state, "crop_maturity", build_dashboard_like_response(rows))


async def get_priority_fields(state):
    rows = await get_filtered_dataset(state)
    return _set_analysis(state, "priority_fields", build_dashboard_like_response(rows))


# ---------------- ROUTER ---------------- #

async def harvesting_planner_agent(state: Dict[str, Any]) -> Dict[str, Any]:

    query_type = state.get("entities", {}).get("query_type")

    if query_type == "ready_fields":
        return await get_ready_fields(state)

    elif query_type == "harvest_schedule":
        return await get_harvest_schedule(state)

    elif query_type == "crop_maturity":
        return await get_crop_maturity_distribution(state)

    elif query_type == "priority_fields":
        return await get_priority_fields(state)

    elif query_type == "crop_status_check":
        return await get_crop_status(state)

    else:
        return await get_harvest_overview(state)

async def agroclimatic_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    entities = state.get("entities", {})
    filters = entities.get("filters") or {}
    query_type = entities.get("query_type") or "weather_impact"

    api = get_api_service()
    today = datetime.now().strftime("%Y-%m-%d")
    print("\n🌤️ [MANAGER AGROCLIMATIC] Started")
    print("   query_type=", query_type)
    print("   filters=", filters)
    try:
        resp = await api.client.get(
            f"{EVENTS_API_URL}/plots/agroStats",
            params={"end_date": today},
            headers=api._get_headers(),
        )
        raw = resp.json() if resp.status_code == 200 else {}
    except Exception:
        raw = {}

    rows = []
    for plot_name, plot_data in (raw.items() if isinstance(raw, dict) else []):
        soil = plot_data.get("soil", {})
        sugar = plot_data.get("brix_sugar", {})
        rows.append(
            {
                "plot_id": str(plot_name).replace('"', ""),
                "soil_ph": soil.get("phh2o"),
                "organic_carbon": soil.get("organic_carbon_stock"),
                "brix": sugar.get("brix", {}).get("min"),
                "yield_forecast": (sugar.get("sugar_yield", {}).get("min") or 0) / 10.0,
                "biomass": plot_data.get("biomass", {}).get("min"),
            }
        )

    rows = [
        r for r in rows
        if _in_range(r.get("soil_ph"), filters.get("soil_ph_range"))
        and _in_range(r.get("brix"), filters.get("brix_range"))
        and _in_range(r.get("yield_forecast"), filters.get("yield_range"))
        and _in_range(r.get("organic_carbon"), filters.get("organic_carbon_range"))
    ]

    biomass_band = (filters.get("biomass_range") or "").lower()
    if biomass_band:
        def _bm_ok(v: Optional[float]) -> bool:
            if v is None:
                return False
            if biomass_band == "very low":
                return v <= 20
            if biomass_band == "low":
                return 20 < v <= 30
            if biomass_band == "medium":
                return 30 < v <= 40
            if biomass_band == "high":
                return 40 < v <= 50
            if biomass_band == "very high":
                return v > 50
            return True
        rows = [r for r in rows if _bm_ok(r.get("biomass"))]

    print(f"   Filtered agroclimatic rows: {len(rows)}")

    def _avg(key: str) -> float:
        vals = [float(r[key]) for r in rows if r.get(key) is not None]
        return round(sum(vals) / len(vals), 2) if vals else 0.0

    risk_flags = {
        "low_ph_risk": len([r for r in rows if (r.get("soil_ph") or 0) < 6.0]),
        "high_ph_risk": len([r for r in rows if (r.get("soil_ph") or 0) > 8.0]),
        "low_organic_carbon": len([r for r in rows if (r.get("organic_carbon") or 0) < 1.0]),
        "low_brix": len([r for r in rows if (r.get("brix") or 0) < 15]),
        "low_biomass": len([r for r in rows if (r.get("biomass") or 0) <= 20]),
    }

    state["analysis"] = {
        "agroclimatic": {
            "query_type": query_type,
            "filters": filters,
            "totals": {"plots": len(rows)},
            "averages": {
                "soil_ph": _avg("soil_ph"),
                "organic_carbon": _avg("organic_carbon"),
                "brix": _avg("brix"),
                "yield_forecast_t_ha": _avg("yield_forecast"),
                "biomass": _avg("biomass"),
            },
            "risk_indicators": risk_flags,
            "priority_watchlist": [
                r for r in rows
                if (
                    (r.get("soil_ph") is not None and (r["soil_ph"] < 6.0 or r["soil_ph"] > 8.0))
                    or (r.get("organic_carbon") is not None and r["organic_carbon"] < 1.0)
                    or (r.get("biomass") is not None and r["biomass"] <= 20)
                )
            ][:15],
        }
    }
    print("   risk_indicators=", risk_flags)
    return state


def _lookup_plot_in_agro_map(agro_by_plot: Any, plot_id: str) -> Optional[Dict[str, Any]]:
    """Match plot_id to events-style keys (e.g. 123_12); tolerate quoted keys."""
    if not isinstance(agro_by_plot, dict) or plot_id is None:
        return None
    pid = str(plot_id).strip()
    if pid in agro_by_plot:
        v = agro_by_plot[pid]
        return v if isinstance(v, dict) else None
    for k, v in agro_by_plot.items():
        if str(k).replace('"', "").strip() == pid:
            return v if isinstance(v, dict) else None
    return None


def get_cached_agro_for_manager_plot(
    user_id: Any,
    field_officer_id: Any,
    plot_id: Optional[str],
    cached_data: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Prefer per-plot Redis slice (initialize-manager dashboard path), else
    combined FO agro from mgr_agro_stats:{user_id} (field-officer /agroStats).
    """
    if not plot_id:
        return None
    cached_data = cached_data or {}
    direct = cached_data.get("agro")
    if isinstance(direct, dict) and direct:
        return direct

    raw = redis_manager.get(f"mgr_agro_stats:{user_id}")
    if not isinstance(raw, list):
        return None
    fo_key = str(field_officer_id).strip() if field_officer_id is not None else ""
    for row in raw:
        if not isinstance(row, dict):
            continue
        rid = row.get("field_officer_id")
        if rid is None:
            continue
        if fo_key and str(rid).strip() != fo_key:
            continue
        agro_map = row.get("agro_stats")
        found = _lookup_plot_in_agro_map(agro_map, str(plot_id))
        if found:
            return found
    return None


def resolve_manager_plot_cache(
    user_id: Any,
    plot_id: Optional[str],
    field_officer_id: Any = None,
    cached_data: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    """
    Resolve manager cached agro for a requested plot_id.
    Returns (resolved_field_officer_id, agro_for_plot_or_none).
    """
    if not plot_id:
        return field_officer_id, None

    cached_data = cached_data or {}
    direct = cached_data.get("agro")
    if isinstance(direct, dict) and direct:
        return field_officer_id, direct

    raw = redis_manager.get(f"mgr_agro_stats:{user_id}")
    if not isinstance(raw, list):
        return field_officer_id, None

    fo_key = str(field_officer_id).strip() if field_officer_id is not None else ""
    for row in raw:
        if not isinstance(row, dict):
            continue
        rid = row.get("field_officer_id")
        if rid is None:
            continue
        if fo_key and str(rid).strip() != fo_key:
            continue
        agro_map = row.get("agro_stats")
        found = _lookup_plot_in_agro_map(agro_map, str(plot_id))
        if found:
            return rid, found

    return field_officer_id, None


def manager_has_usable_plot_dashboard_data(
    user_id: Any,
    field_officer_id: Any,
    plot_id: Optional[str],
    plot_cached: Optional[Dict[str, Any]],
) -> bool:
    """True if manager dashboard can answer from cache and/or live API fallbacks."""
    if not plot_id:
        return False
    pc = plot_cached or {}
    if any(pc.get(k) for k in ("agro", "harvest", "stress", "indices")):
        return True
    return get_cached_agro_for_manager_plot(
        user_id, field_officer_id, str(plot_id), pc
    ) is not None


async def dashboard_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Same dashboard query_types as field officer, but data sources:
    1) context.cached_data (per-plot Redis from initialize-manager)
    2) mgr_agro_stats:{user_id} for this field_officer_id + plot_id
    No direct API calls are used here; cache-only mode.
    """
    entities = state.get("entities", {})
    dashboard_type = entities.get("query_type")
    ctx = state.get("context") or {}
    plot_id = ctx.get("plot_id")
    user_id = ctx.get("user_id")
    field_officer_id = ctx.get("field_officer_id")
    cached = ctx.get("cached_data") or {}

    analysis: Dict[str, Any] = {"dashboard": {}}

    if not plot_id:
        state["analysis"] = {
            "error": "plot_id is required. Pass plot_id with the manager chat request."
        }
        return state

    def agro_for_plot() -> Dict[str, Any]:
        got = get_cached_agro_for_manager_plot(
            user_id, field_officer_id, str(plot_id), cached
        )
        if isinstance(got, dict) and got:
            return got
        return {}

    if dashboard_type == "stress_check":
        stress = cached.get("stress")
        data: Dict[str, Any] = {"stress": stress if isinstance(stress, dict) else {}}

    elif dashboard_type == "area_check":
        data = {"agro": agro_for_plot()}

    elif dashboard_type == "organic_carbon_check":
        data = {"agro": agro_for_plot()}

    elif dashboard_type == "sugar_content_check":
        data = {"agro": agro_for_plot()}

    elif dashboard_type == "yield_info":
        data = {"agro": agro_for_plot()}

    elif dashboard_type == "biomass_check":
        data = {"agro": agro_for_plot()}

    elif dashboard_type == "crop_status_check":
        agro = agro_for_plot()
        data = {"agro": agro}

    elif dashboard_type == "indices_check":
        raw_indices = cached.get("indices")
        if isinstance(raw_indices, dict) and raw_indices.get("error"):
            raw_indices = []
        elif not isinstance(raw_indices, list):
            raw_indices = []
        data = {"indices": raw_indices}

    elif dashboard_type == "recovery_rate_check":
        data = {"agro": agro_for_plot()}

    else:
        data = {}

    if not data:
        state["analysis"] = {
            "error": "Dashboard data not available in cache. Run POST /initialize-manager first."
        }
        return state

    # Cache-only validation by query type
    missing: List[str] = []
    if dashboard_type in {"area_check", "organic_carbon_check", "sugar_content_check", "yield_info", "biomass_check", "recovery_rate_check"}:
        if not isinstance(data.get("agro"), dict) or not data.get("agro"):
            missing.append("agro")
    elif dashboard_type == "crop_status_check":
        if not isinstance(data.get("agro"), dict) or not data.get("agro"):
            missing.append("agro")
    elif dashboard_type == "stress_check":
        if not isinstance(data.get("stress"), dict) or not data.get("stress"):
            missing.append("stress")
    elif dashboard_type == "indices_check":
        if not isinstance(data.get("indices"), list) or not data.get("indices"):
            missing.append("indices")

    if missing:
        state["analysis"] = {
            "error": "Dashboard cache is missing required sections.",
            "missing_sections": missing,
            "plot_id": plot_id,
            "hint": "Run POST /initialize-manager to refresh manager cache.",
        }
        return state

    if dashboard_type == "crop_status_check":
        agro = data.get("agro", {})
        status_val = agro.get("Sugarcane_Status")
        analysis["dashboard"]["crop"] = {
            "status": status_val,
            "days_to_harvest": agro.get("days_to_harvest"),
            "growth_stage": agro.get("current_growth_stage"),
            "plantation_type": agro.get("plantation_type"),
        }

    elif dashboard_type == "biomass_check":
        agro = data.get("agro", {})
        biomass = agro.get("biomass", {})
        analysis["dashboard"]["biomass"] = {
            "mean": biomass.get("mean"),
            "min": biomass.get("min"),
            "max": biomass.get("max"),
        }

    elif dashboard_type == "yield_info":
        agro = data.get("agro", {})
        yield_data = agro.get("brix_sugar", {}).get("sugar_yield", {})
        analysis["dashboard"]["yield"] = {
            "mean": yield_data.get("mean"),
            "min": yield_data.get("min"),
            "max": yield_data.get("max"),
        }

    elif dashboard_type == "stress_check":
        stress_data = data.get("stress", {})
        analysis["dashboard"]["stress"] = {
            "stress_events": stress_data.get("total_events"),
            "index_type": stress_data.get("index_type"),
            "threshold": stress_data.get("threshold_used"),
        }

    elif dashboard_type == "sugar_content_check":
        agro = data.get("agro", {})
        brix = agro.get("brix_sugar", {}).get("brix", {})
        analysis["dashboard"]["sugar_content"] = {
            "mean": brix.get("mean"),
            "min": brix.get("min"),
            "max": brix.get("max"),
        }

    elif dashboard_type == "area_check":
        agro = data.get("agro", {})
        analysis["dashboard"]["area"] = {
            "plot_area_acres": agro.get("area_acres"),
            "soil_area_acres": (agro.get("soil") or {}).get("area_acres"),
        }

    elif dashboard_type == "organic_carbon_check":
        agro = data.get("agro", {})
        soil = agro.get("soil", {}) if isinstance(agro, dict) else {}
        analysis["dashboard"]["soil"] = {
            "organic_carbon_stock": soil.get("organic_carbon_stock"),
            "phh2o": soil.get("phh2o"),
            "area_acres": soil.get("area_acres"),
        }

    elif dashboard_type == "indices_check":
        raw = data.get("indices", [])
        raw = raw if isinstance(raw, list) else []
        indices_logic = FieldIndices()
        result = await indices_logic.fetch(
            {"indices": raw},
            period=entities.get("time_period", "weekly"),
        )
        analysis["dashboard"]["indices"] = result

    elif dashboard_type == "recovery_rate_check":
        agro = data.get("agro", {})
        recovery = agro.get("brix_sugar", {}).get("recovery", {})
        analysis["dashboard"]["recovery_rate"] = {
            "mean": recovery.get("mean"),
            "min": recovery.get("min"),
            "max": recovery.get("max"),
        }

    state["analysis"] = analysis
    return state


async def guide_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    return await fo_guide_agent(state)


async def general_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    return await fo_general_agent(state)


async def response_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    entities = state.get("entities", {})
    intent = entities.get("intent", "general")
    language = entities.get("language", "english")
    user_input = state.get("input", "")
    analysis = state.get("analysis") or {}

    print("\n🤖 [MANAGER RESPONSE AGENT] Started")
    print("   intent=", intent)
    print("   language=", language)
    print("   user_input=", user_input)
    analysis_json = json.dumps(analysis, ensure_ascii=False)
    # print("   analysis chars=", len(analysis_json))
    # print("   analysis bytes=", len(analysis_json.encode("utf-8")))
    # print("   analysis top-level keys=", list(analysis.keys()) if isinstance(analysis, dict) else type(analysis).__name__)
    # Keep log readable for large payloads.
    preview_limit = 8000
    analysis_preview = analysis_json if len(analysis_json) <= preview_limit else analysis_json[:preview_limit] + " ... [truncated]"
    print("\n📦 Data goes to LLM:\n", analysis_preview)

    prompt = f"""
        You are CropEye Manager Assistant.
        Generate a short, decision-oriented response using only provided analysis.
        Use memory context implicitly from conversation.

        Rules:
        - Reply in user's language.
        - Keep it short but meaningful (2-4 lines).
        - Insightful and decision-focused.
        - No hallucination.

        Return JSON only:
        {{
        "intent": "{intent}",
        "language": "{language}",
        "response": "manager-facing response",
        "data": {{}}
        }}

        User question: {user_input}
        Analysis: {analysis_json}
        """
    print("\n🧠RESPONSE Prompt length:", len(prompt))
    # print("🧠 [MANAGER RESPONSE AGENT] Prompt bytes:", len(prompt.encode("utf-8")))
    start = time.perf_counter()
    res_text = await call_llm(prompt)
    # print("🧠 [MANAGER RESPONSE AGENT] Response chars:", len(res_text))
    # print("🧠 [MANAGER RESPONSE AGENT] Response bytes:", len(res_text.encode("utf-8")))
    print(f"⏱ [MANAGER RESPONSE AGENT] LLM time: {time.perf_counter() - start:.3f}s")
    parsed = extract_json(res_text)

    final_json = {
        "intent": parsed.get("intent", intent),
        "language": parsed.get("language", language),
        "response": parsed.get("response") or "Data processed successfully.",
    }
    if isinstance(parsed.get("data"), dict):
        final_json["data"] = parsed["data"]
    elif isinstance(analysis, dict) and analysis:
        final_json["data"] = analysis

    state["final_output"] = final_json["response"]
    state["final_json"] = final_json
    if "messages" in state and isinstance(state["messages"], list):
        state["messages"].append(AIMessage(content=final_json["response"]))
    print("   final response preview=", final_json["response"][:120])
    return state
