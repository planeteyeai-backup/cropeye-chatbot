# import asyncio
# import json
# import time
# from datetime import datetime
# from typing import Any, Dict, List, Optional, Tuple

# from langchain_core.messages import AIMessage

# from app.field_officer.agents import (
#     call_llm,
#     extract_json,
#     dashboard_agent as fo_dashboard_agent,
#     guide_agent as fo_guide_agent,
#     general_agent as fo_general_agent,
# )
# from app.services.api_service import get_api_service
# from app.services.api_service import EVENTS_API_URL


# HARVEST_STAGES = (
#     (150, "Maturity Stage"),
#     (90, "Grand Growth Stage"),
#     (30, "Tillering Stage"),
# )


# def _normalize_status(raw_status: Optional[str], days: int) -> str:
#     if not raw_status:
#         if days > 300:
#             return "Ready to Harvest"
#         if days > 270:
#             return "Partially Harvested"
#         return "Growing"

#     normalized = raw_status.lower().replace("_", " ").strip()
#     if "partially" in normalized and "harvested" in normalized:
#         return "Partially Harvested"
#     if "harvested" in normalized and "partially" not in normalized:
#         return "Harvested"
#     if "ready" in normalized:
#         return "Ready to Harvest"
#     if "growing" in normalized:
#         return "Growing"
#     return raw_status.strip()


# def _to_stage(days: int) -> str:
#     for threshold, stage_name in HARVEST_STAGES:
#         if days > threshold:
#             return stage_name
#     return "Germination Stage"


# def _parse_range(value: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
#     if not value or value.lower() == "all":
#         return None, None
#     cleaned = value.strip().replace(" ", "")
#     if cleaned.endswith("+"):
#         lower = cleaned[:-1]
#         try:
#             return float(lower), None
#         except ValueError:
#             return None, None
#     if "-" in cleaned:
#         low, high = cleaned.split("-", 1)
#         try:
#             return float(low), float(high)
#         except ValueError:
#             return None, None
#     return None, None


# def _in_range(num: Optional[float], range_text: Optional[str]) -> bool:
#     if num is None:
#         return False
#     low, high = _parse_range(range_text)
#     if low is None and high is None:
#         return True
#     if low is not None and num < low:
#         return False
#     if high is not None and num > high:
#         return False
#     return True


# async def intent_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     user_input = state.get("input", "")
#     messages = state.get("messages", [])

#     history_text = ""
#     if messages:
#         for m in messages[-8:-1]:
#             role = "Owner" if m.__class__.__name__ == "HumanMessage" else "Assistant"
#             history_text += f"{role}: {m.content}\n"

#     previous = state.get("conversation_state") or {}
#     print("\n🧠 [OWNER INTENT AGENT] Started")
#     print(f"   User input: {user_input}")
#     print(f"   Previous intent: {previous.get('intent') if isinstance(previous, dict) else None}")
#     prompt = f"""
# You are an intent + language + entity extractor for CropEye OWNER Assistant.
# Return ONLY valid JSON.

# Intents:
# - harvesting
# - agroclimatic
# - dashboard
# - guide
# - general

# Routing rule:
# - harvesting -> harvest planning and readiness
# - agroclimatic -> weather/soil/brix/yield/organic-carbon/biomass climate analysis
# - dashboard -> crop data, indices, stress, brix, yield, recovery
# - guide -> app usage/navigation help
# - general -> greeting and other

# Also extract:
# - query_type (owner-level sub-intent)
# - filters (structured object)

# query_type examples:
# - harvesting: ready_fields, harvest_schedule, crop_maturity, priority_fields
# - agroclimatic: weather_impact, agro_risk, irrigation_suggestion, seasonal_insight
# - dashboard: crop_status_check, biomass_check, yield_info, stress_check, sugar_content_check, indices_check, recovery_rate_check

# Language:
# - Detect actual user language name (not restricted to fixed list)

# Follow-up rule:
# - If message is short/ambiguous, continue previous intent unless clearly changed.

# Previous conversation:
# {json.dumps(previous, ensure_ascii=False)}

# History:
# {history_text}

# Output format:
# {{
#   "intent": "harvesting|agroclimatic|dashboard|guide|general",
#   "language": "detected language",
#   "query_type": "string or null",
#   "filters": {{
#     "region": null,
#     "manager": null,
#     "representative": null,
#     "sugarcane_type": null,
#     "variety": null,
#     "soil_ph_range": null,
#     "brix_range": null,
#     "yield_range": null,
#     "organic_carbon_range": null,
#     "biomass_range": null
#   }}
# }}

# User: {user_input}
# """
#     print("\n🧠 [OWNER INTENT AGENT] Prompt length:", len(prompt))
#     start = time.perf_counter()
#     res_text = await call_llm(prompt)
#     print(f"⏱ [OWNER INTENT AGENT] LLM time: {time.perf_counter() - start:.3f}s")
#     parsed = extract_json(res_text)

#     intent = parsed.get("intent") or previous.get("intent") or "general"
#     language = parsed.get("language") or state.get("user_language") or "english"
#     filters = parsed.get("filters") or {}
#     query_type = parsed.get("query_type")

#     print("🧭 [OWNER INTENT AGENT] Parsed intent=", intent)
#     print("   language=", language)
#     print("   query_type=", query_type)
#     print("   filters keys=", list(filters.keys()) if isinstance(filters, dict) else None)

#     state["intent"] = intent
#     state["user_language"] = language
#     state["entities"] = {
#         "intent": intent,
#         "language": language,
#         "query_type": query_type,
#         "filters": filters,
#         "plot_id": state.get("context", {}).get("plot_id"),
#     }
#     state["conversation_state"] = {"intent": intent, "entities": state["entities"]}
#     return state


# def _build_owner_plot_metadata(public_plots: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
#     """
#     Build plot-level metadata with owner hierarchy:
#     manager -> field officer -> farmer -> plot.
#     """
#     plot_meta: Dict[str, Dict[str, str]] = {}
#     managers = public_plots.get("managers", [])
#     for manager in managers:
#         manager_name = f"{manager.get('first_name', '')} {manager.get('last_name', '')}".strip() or "Unknown"
#         for officer in manager.get("field_officers", []):
#             rep_name = f"{officer.get('first_name', '')} {officer.get('last_name', '')}".strip() or "Unknown"
#             for farmer in officer.get("farmers", []):
#                 for plot in farmer.get("plots", []):
#                     plot_id = str(plot.get("fastapi_plot_id") or plot.get("id") or "")
#                     if not plot_id:
#                         continue
#                     first_farm = (plot.get("farms") or [{}])[0]
#                     plot_meta[plot_id] = {
#                         "manager": manager_name,
#                         "representative": rep_name,
#                         "region": plot.get("taluka") or "Unknown",
#                         "sugarcane_type": first_farm.get("plantation_type") or "Unknown",
#                         "variety": first_farm.get("variety") or "Unknown",
#                     }
#     return plot_meta


# async def _fetch_harvest_dataset() -> List[Dict[str, Any]]:
#     api = get_api_service()
#     print("\n🌾 [OWNER HARVEST] Fetching harvest dataset (public plots -> status/yield enrichment)...")
#     public_plots = await api.get_public_plots()
#     managers = public_plots.get("managers", [])
#     rows: List[Dict[str, Any]] = []
#     plot_ids: set[str] = set()

#     for manager in managers:
#         manager_name = f"{manager.get('first_name', '')} {manager.get('last_name', '')}".strip() or "Unknown"
#         for officer in manager.get("field_officers", []):
#             rep_name = f"{officer.get('first_name', '')} {officer.get('last_name', '')}".strip() or "Unknown"
#             for farmer in officer.get("farmers", []):
#                 for plot in farmer.get("plots", []):
#                     plot_id = str(plot.get("fastapi_plot_id") or plot.get("id") or "")
#                     if plot_id:
#                         plot_ids.add(plot_id)
#                     region = plot.get("taluka") or "Unknown"
#                     for farm in plot.get("farms", []):
#                         plantation_date = farm.get("plantation_date")
#                         days = 0
#                         if plantation_date:
#                             try:
#                                 pdt = datetime.fromisoformat(str(plantation_date).replace("Z", "+00:00"))
#                                 days = (datetime.now(pdt.tzinfo) - pdt).days
#                             except Exception:
#                                 days = 0
#                         rows.append(
#                             {
#                                 "plot_id": plot_id,
#                                 "plot_no": plot.get("plot_number") or "",
#                                 "manager": manager_name,
#                                 "region": region,
#                                 "representative": rep_name,
#                                 "sugarcane_type": farm.get("plantation_type") or "Unknown",
#                                 "variety": farm.get("variety") or "Unknown",
#                                 "days": days,
#                                 "stage": _to_stage(days),
#                                 "area": float(farm.get("area_size") or 0),
#                                 "status": _normalize_status(None, days),
#                                 "predicted_yield": None,
#                                 "brix": None,
#                                 "recovery": None,
#                             }
#                         )

#     print(f"   Collected raw plot rows: {len(rows)}")
#     print(f"   Unique plot_ids: {len(plot_ids)}")

#     today = datetime.now().strftime("%Y-%m-%d")
#     agro_stats = {}
#     try:
#         agro_resp = await api.client.get(
#             f"{EVENTS_API_URL}/plots/agroStats",
#             params={"end_date": today},
#             headers=api._get_headers(),
#         )
#         agro_stats = agro_resp.json() if agro_resp.status_code == 200 else {}
#     except Exception:
#         agro_stats = {}

#     for row in rows:
#         pdata = agro_stats.get(row["plot_id"], {}) if isinstance(agro_stats, dict) else {}
#         if pdata:
#             sugar = pdata.get("brix_sugar", {})
#             y = sugar.get("sugar_yield", {})
#             b = sugar.get("brix", {})
#             r = sugar.get("recovery", {})
#             row["predicted_yield"] = y.get("mean", y.get("min"))
#             row["brix"] = b.get("mean", b.get("min"))
#             row["recovery"] = r.get("mean", r.get("min"))

#     semaphore = asyncio.Semaphore(15)

#     async def _fetch_status(pid: str) -> Tuple[str, Optional[str]]:
#         async with semaphore:
#             try:
#                 hs = await api.get_harvest_status(pid)
#                 status = hs.get("harvest_status") or hs.get("harvest_summary", {}).get("harvest_status")
#                 return pid, status
#             except Exception:
#                 return pid, None

#     statuses = dict(await asyncio.gather(*[_fetch_status(pid) for pid in plot_ids])) if plot_ids else {}
#     for row in rows:
#         row["status"] = _normalize_status(statuses.get(row["plot_id"]), row["days"])
#     print("   Enrichment done: yield/brix/recovery + harvest status computed.")
#     return rows


# def _apply_harvest_filters(rows: List[Dict[str, Any]], filters: Dict[str, Any]) -> List[Dict[str, Any]]:
#     def _match_text(key: str, value: Optional[str], row: Dict[str, Any]) -> bool:
#         if not value or str(value).lower() == "all":
#             return True
#         return str(row.get(key, "")).strip().lower() == str(value).strip().lower()

#     return [
#         r for r in rows
#         if _match_text("manager", filters.get("manager"), r)
#         and _match_text("region", filters.get("region"), r)
#         and _match_text("representative", filters.get("representative"), r)
#         and _match_text("sugarcane_type", filters.get("sugarcane_type"), r)
#         and _match_text("variety", filters.get("variety"), r)
#     ]


# async def harvesting_planner_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     entities = state.get("entities", {})
#     filters = entities.get("filters") or {}
#     query_type = entities.get("query_type") or "ready_fields"
#     print("\n🗺️ [OWNER HARVEST PLANNER] Started")
#     print("   query_type=", query_type)
#     print("   filters=", filters)
#     start = time.perf_counter()
#     dataset = await _fetch_harvest_dataset()
#     rows = _apply_harvest_filters(dataset, filters)
#     print(f"⏱ [OWNER HARVEST PLANNER] Dataset+filter time: {time.perf_counter() - start:.3f}s")
#     print(f"   Filtered rows: {len(rows)}")

#     status_counts: Dict[str, int] = {}
#     for row in rows:
#         status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1

#     stage_counts: Dict[str, int] = {}
#     for row in rows:
#         stage_counts[row["stage"]] = stage_counts.get(row["stage"], 0) + 1

#     ready_rows = [r for r in rows if r["status"] in {"Ready to Harvest", "Partially Harvested"}]
#     ready_rows.sort(key=lambda x: (x["status"] != "Ready to Harvest", -(x.get("days") or 0)))

#     schedule = {
#         "immediate": len([r for r in rows if r["status"] == "Ready to Harvest"]),
#         "next_30_days": len([r for r in rows if 240 <= (r.get("days") or 0) < 300]),
#         "monitoring_pool": len([r for r in rows if (r.get("days") or 0) < 240]),
#     }

#     def _priority_score(row: Dict[str, Any]) -> float:
#         status_bonus = 20 if row["status"] == "Ready to Harvest" else 10 if row["status"] == "Partially Harvested" else 0
#         maturity = min(max((row.get("days") or 0), 0), 365) / 365 * 60
#         yield_bonus = float(row.get("predicted_yield") or 0) * 0.4
#         return round(status_bonus + maturity + yield_bonus, 2)

#     priorities = sorted(
#         [
#             {
#                 "plot_id": r["plot_id"],
#                 "plot_no": r["plot_no"],
#                 "manager": r["manager"],
#                 "region": r["region"],
#                 "status": r["status"],
#                 "days": r["days"],
#                 "predicted_yield": r["predicted_yield"],
#                 "priority_score": _priority_score(r),
#             }
#             for r in rows
#         ],
#         key=lambda x: x["priority_score"],
#         reverse=True,
#     )[:10]

#     state["analysis"] = {
#         "harvesting": {
#             "query_type": query_type,
#             "filters": filters,
#             "totals": {
#                 "plots": len(rows),
#                 "total_area": round(sum(float(r.get("area") or 0) for r in rows), 2),
#             },
#             "status_distribution": status_counts,
#             "stage_distribution": stage_counts,
#             "harvest_schedule": schedule,
#             "ready_fields": ready_rows[:15],
#             "priority_fields": priorities,
#         }
#     }
#     print("   status_distribution=", status_counts)
#     print("   top priority_fields[0]=", priorities[0] if priorities else None)
#     return state


# async def agroclimatic_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     entities = state.get("entities", {})
#     filters = entities.get("filters") or {}
#     query_type = entities.get("query_type") or "weather_impact"

#     api = get_api_service()
#     today = datetime.now().strftime("%Y-%m-%d")
#     print("\n🌤️ [OWNER AGROCLIMATIC] Started")
#     print("   query_type=", query_type)
#     print("   filters=", filters)
#     try:
#         resp = await api.client.get(
#             f"{EVENTS_API_URL}/plots/agroStats",
#             params={"end_date": today},
#             headers=api._get_headers(),
#         )
#         raw = resp.json() if resp.status_code == 200 else {}
#     except Exception:
#         raw = {}

#     public_plots = await api.get_public_plots()
#     plot_meta = _build_owner_plot_metadata(public_plots if isinstance(public_plots, dict) else {})
#     rows = []
#     for plot_name, plot_data in (raw.items() if isinstance(raw, dict) else []):
#         normalized_plot_id = str(plot_name).replace('"', "")
#         meta = plot_meta.get(normalized_plot_id, {})
#         soil = plot_data.get("soil", {})
#         sugar = plot_data.get("brix_sugar", {})
#         rows.append(
#             {
#                 "plot_id": normalized_plot_id,
#                 "manager": meta.get("manager", "Unknown"),
#                 "region": meta.get("region", "Unknown"),
#                 "representative": meta.get("representative", "Unknown"),
#                 "sugarcane_type": meta.get("sugarcane_type", "Unknown"),
#                 "variety": meta.get("variety", "Unknown"),
#                 "soil_ph": soil.get("phh2o"),
#                 "organic_carbon": soil.get("organic_carbon_stock"),
#                 "brix": sugar.get("brix", {}).get("min"),
#                 "yield_forecast": (sugar.get("sugar_yield", {}).get("min") or 0) / 10.0,
#                 "biomass": plot_data.get("biomass", {}).get("min"),
#             }
#         )

#     rows = [
#         r for r in rows
#         if (not filters.get("manager") or str(filters.get("manager")).lower() == "all" or str(r.get("manager", "")).lower() == str(filters.get("manager")).lower())
#         and (not filters.get("region") or str(filters.get("region")).lower() == "all" or str(r.get("region", "")).lower() == str(filters.get("region")).lower())
#         and (not filters.get("representative") or str(filters.get("representative")).lower() == "all" or str(r.get("representative", "")).lower() == str(filters.get("representative")).lower())
#         and (not filters.get("sugarcane_type") or str(filters.get("sugarcane_type")).lower() == "all" or str(r.get("sugarcane_type", "")).lower() == str(filters.get("sugarcane_type")).lower())
#         and (not filters.get("variety") or str(filters.get("variety")).lower() == "all" or str(r.get("variety", "")).lower() == str(filters.get("variety")).lower())
#         and _in_range(r.get("soil_ph"), filters.get("soil_ph_range"))
#         and _in_range(r.get("brix"), filters.get("brix_range"))
#         and _in_range(r.get("yield_forecast"), filters.get("yield_range"))
#         and _in_range(r.get("organic_carbon"), filters.get("organic_carbon_range"))
#     ]

#     biomass_band = (filters.get("biomass_range") or "").lower()
#     if biomass_band:
#         def _bm_ok(v: Optional[float]) -> bool:
#             if v is None:
#                 return False
#             if biomass_band == "very low":
#                 return v <= 20
#             if biomass_band == "low":
#                 return 20 < v <= 30
#             if biomass_band == "medium":
#                 return 30 < v <= 40
#             if biomass_band == "high":
#                 return 40 < v <= 50
#             if biomass_band == "very high":
#                 return v > 50
#             return True
#         rows = [r for r in rows if _bm_ok(r.get("biomass"))]

#     print(f"   Filtered agroclimatic rows: {len(rows)}")

#     def _avg(key: str) -> float:
#         vals = [float(r[key]) for r in rows if r.get(key) is not None]
#         return round(sum(vals) / len(vals), 2) if vals else 0.0

#     risk_flags = {
#         "low_ph_risk": len([r for r in rows if (r.get("soil_ph") or 0) < 6.0]),
#         "high_ph_risk": len([r for r in rows if (r.get("soil_ph") or 0) > 8.0]),
#         "low_organic_carbon": len([r for r in rows if (r.get("organic_carbon") or 0) < 1.0]),
#         "low_brix": len([r for r in rows if (r.get("brix") or 0) < 15]),
#         "low_biomass": len([r for r in rows if (r.get("biomass") or 0) <= 20]),
#     }

#     state["analysis"] = {
#         "agroclimatic": {
#             "query_type": query_type,
#             "filters": filters,
#             "totals": {"plots": len(rows)},
#             "averages": {
#                 "soil_ph": _avg("soil_ph"),
#                 "organic_carbon": _avg("organic_carbon"),
#                 "brix": _avg("brix"),
#                 "yield_forecast_t_ha": _avg("yield_forecast"),
#                 "biomass": _avg("biomass"),
#             },
#             "risk_indicators": risk_flags,
#             "priority_watchlist": [
#                 r for r in rows
#                 if (
#                     (r.get("soil_ph") is not None and (r["soil_ph"] < 6.0 or r["soil_ph"] > 8.0))
#                     or (r.get("organic_carbon") is not None and r["organic_carbon"] < 1.0)
#                     or (r.get("biomass") is not None and r["biomass"] <= 20)
#                 )
#             ][:15],
#         }
#     }
#     print("   risk_indicators=", risk_flags)
#     return state


# async def dashboard_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     return await fo_dashboard_agent(state)


# async def guide_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     return await fo_guide_agent(state)


# async def general_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     return await fo_general_agent(state)


# async def response_agent(state: Dict[str, Any]) -> Dict[str, Any]:
#     entities = state.get("entities", {})
#     intent = entities.get("intent", "general")
#     language = entities.get("language", "english")
#     user_input = state.get("input", "")
#     analysis = state.get("analysis") or {}

#     print("\n🤖 [OWNER RESPONSE AGENT] Started")
#     print("   intent=", intent)
#     print("   language=", language)
#     print("   user_input=", user_input)
#     analysis_json = json.dumps(analysis, ensure_ascii=False)
#     print("   analysis chars=", len(analysis_json))

#     prompt = f"""
#         You are CropEye Owner Assistant.
#         Generate a short, decision-oriented response using only provided analysis.
#         Use memory context implicitly from conversation.

#         Rules:
#         - Reply in user's language.
#         - Keep it short but meaningful (2-4 lines).
#         - Insightful and decision-focused.
#         - No hallucination.

#         Return JSON only:
#         {{
#         "intent": "{intent}",
#         "language": "{language}",
#         "response": "owner-facing response",
#         "data": {{}}
#         }}

#         User question: {user_input}
#         Analysis: {json.dumps(analysis, ensure_ascii=False)}
#         """
#     print("\n🧠 [OWNER RESPONSE AGENT] Prompt length:", len(prompt))
#     start = time.perf_counter()
#     res_text = await call_llm(prompt)
#     print(f"⏱ [OWNER RESPONSE AGENT] LLM time: {time.perf_counter() - start:.3f}s")
#     parsed = extract_json(res_text)

#     final_json = {
#         "intent": parsed.get("intent", intent),
#         "language": parsed.get("language", language),
#         "response": parsed.get("response") or "Data processed successfully.",
#     }
#     if isinstance(parsed.get("data"), dict):
#         final_json["data"] = parsed["data"]
#     elif isinstance(analysis, dict) and analysis:
#         final_json["data"] = analysis

#     state["final_output"] = final_json["response"]
#     state["final_json"] = final_json
#     if "messages" in state and isinstance(state["messages"], list):
#         state["messages"].append(AIMessage(content=final_json["response"]))
#     print("   final response preview=", final_json["response"][:120])
#     return state



import asyncio
import json
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import AIMessage, HumanMessage

from app.field_officer.agents import (
    call_llm,
    extract_json,
    dashboard_agent as fo_dashboard_agent,
    guide_agent as fo_guide_agent,
    general_agent as fo_general_agent,
)
from app.services.api_service import get_api_service, EVENTS_API_URL
    

# HARVEST_STAGES = (
#     (150, "Maturity Stage"),
#     (90, "Grand Growth Stage"),
#     (30, "Tillering Stage"),
# )


# def _normalize_status(raw_status: Optional[str], days: int) -> str:
#     if not raw_status:
#         if days > 300:
#             return "Ready to Harvest"
#         if days > 270:
#             return "Partially Harvested"
#         return "Growing"

#     normalized = raw_status.lower().replace("_", " ").strip()
#     if "partially" in normalized and "harvested" in normalized:
#         return "Partially Harvested"
#     if "harvested" in normalized and "partially" not in normalized:
#         return "Harvested"
#     if "ready" in normalized:
#         return "Ready to Harvest"
#     if "growing" in normalized:
#         return "Growing"
#     return raw_status.strip()


# def _to_stage(days: int) -> str:
#     for threshold, stage_name in HARVEST_STAGES:
#         if days > threshold:
#             return stage_name
#     return "Germination Stage"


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
        - guide
        - general

        Routing rule:
        - harvesting -> harvest planning and readiness
        - agroclimatic -> weather/soil/brix/yield/organic-carbon/biomass climate analysis
        - dashboard -> crop data, indices, stress, brix, yield, recovery
        - guide -> app usage/navigation help
        - general -> greeting and other

        Also extract:
        - query_type (manager-level sub-intent)
        - filters (structured object)

        query_type examples:
        - harvesting: ready_fields, harvest_schedule, crop_maturity, priority_fields
        - agroclimatic: weather_impact, agro_risk, irrigation_suggestion, seasonal_insight
        - dashboard: crop_status_check, biomass_check, yield_info, stress_check, sugar_content_check, indices_check, recovery_rate_check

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
        "intent": "harvesting|agroclimatic|dashboard|guide|general",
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
    print(f"⏱ [MANAGER INTENT AGENT] LLM time: {time.perf_counter() - start:.3f}s")
    parsed = extract_json(res_text)

    intent = parsed.get("intent") or previous.get("intent") or "general"
    language = parsed.get("language") or state.get("user_language") or "english"
    filters = parsed.get("filters") or {}
    query_type = parsed.get("query_type")

    print("🧭 [MANAGER INTENT AGENT] Parsed intent=", intent)
    print("   language=", language)
    print("   query_type=", query_type)
    print("   filters keys=", list(filters.keys()) if isinstance(filters, dict) else None)

    prev_entities = previous.get("entities", {}) if isinstance(previous, dict) else {}
    new_entities = {
        "intent": intent,
        "language": language,
        "query_type": query_type,
        "filters": filters,
        "plot_id": state.get("context", {}).get("plot_id"),
    }

    for key, value in prev_entities.items():
        if not new_entities.get(key):
            new_entities[key] = value

    state["intent"] = intent
    state["user_language"] = language
    state["entities"] = new_entities
    state["conversation_state"] = {"intent": intent, "entities": state["entities"]}
    return state

# ================= HARVESTING PLANNER AGENT (FINAL CLEAN) =================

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


def _normalize_status(status: Optional[str], days: int) -> str:
    if not status:
        if days > 300:
            return "Ready to Harvest"
        if days > 270:
            return "Partially Harvested"
        return "Growing"

    s = status.lower()
    if "ready" in s:
        return "Ready to Harvest"
    if "partially" in s:
        return "Partially Harvested"
    if "harvested" in s:
        return "Harvested"
    return "Growing"


# ---------------- DATA FETCH ---------------- #

async def get_filtered_dataset(state: Dict[str, Any]) -> List[Dict]:
    api = get_api_service()
    filters = state.get("entities", {}).get("filters", {})

    public_plots = await api.get_public_plots()

    rows = []
    plot_ids = set()

    for officer in public_plots.get("field_officers", []):
        rep_name = f"{officer.get('first_name','')} {officer.get('last_name','')}".strip()

        for farmer in officer.get("farmers", []):
            for plot in farmer.get("plots", []):

                plot_id = str(plot.get("fastapi_plot_id") or plot.get("id") or "")
                if plot_id:
                    plot_ids.add(plot_id)

                region = plot.get("taluka") or "Unknown"

                for farm in plot.get("farms", []):
                    days = 0
                    if farm.get("plantation_date"):
                        try:
                            dt = datetime.fromisoformat(
                                farm["plantation_date"].replace("Z", "+00:00")
                            )
                            days = (datetime.now(dt.tzinfo) - dt).days
                        except:
                            pass

                    rows.append({
                        "plot_id": plot_id,
                        "plot_no": plot.get("plot_number"),
                        "region": region,
                        "representative": rep_name,
                        "sugarcane_type": farm.get("plantation_type"),
                        "variety": farm.get("variety"),
                        "days": days,
                        "stage": _to_stage(days),
                        "area": float(farm.get("area_size") or 0),
                        "status": _normalize_status(None, days),
                        "predicted_yield": None,
                    })

    # -------- AGRO DATA -------- #
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        resp = await api.client.get(
            f"{EVENTS_API_URL}/plots/agroStats",
            params={"end_date": today},
            headers=api._get_headers(),
        )
        agro = resp.json() if resp.status_code == 200 else {}
    except:
        agro = {}

    for r in rows:
        pdata = agro.get(r["plot_id"], {})
        if pdata:
            r["predicted_yield"] = (
                pdata.get("brix_sugar", {})
                .get("sugar_yield", {})
                .get("mean")
            )

    # -------- STATUS -------- #
    async def fetch_status(pid):
        try:
            res = await api.get_harvest_status(pid)
            return pid, res.get("harvest_status")
        except:
            return pid, None

    semaphore = asyncio.Semaphore(10)

    async def fetch_status(pid):
        async with semaphore:
            try:
                res = await api.get_harvest_status(pid)
                return pid, res.get("harvest_status")
            except:
                return pid, None

    status_map = dict(await asyncio.gather(*[fetch_status(pid) for pid in plot_ids]))
    for r in rows:
        r["status"] = _normalize_status(status_map.get(r["plot_id"]), r["days"])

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


# ================= MODULE FUNCTIONS ================= #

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

    data = {
        "total_plots": len(rows),
        "total_area": round(sum(r["area"] for r in rows), 2),
        "avg_yield": round(
            sum((r["predicted_yield"] or 0) for r in rows) / max(len(rows), 1), 2
        ),
    }
    return _set_analysis(state, "overview", data)


async def get_crop_status(state):
    rows = await get_filtered_dataset(state)

    status_counts = {}
    for r in rows:
        status_counts[r["status"]] = status_counts.get(r["status"], 0) + 1
    return _set_analysis(state, "crop_status", status_counts)


async def get_ready_fields(state):
    rows = await get_filtered_dataset(state)

    ready = [
        r for r in rows
        if r["status"] in ["Ready to Harvest", "Partially Harvested"]
    ]
    ready.sort(key=lambda x: -(x["days"] or 0))
    data = {
        "count": len(ready),
        "fields": ready[:15]
    }
    return _set_analysis(state, "ready_fields", data)


async def get_harvest_schedule(state):
    rows = await get_filtered_dataset(state)

    data = {
        "immediate": len([r for r in rows if r["status"] == "Ready to Harvest"]),
        "next_30_days": len([r for r in rows if 240 <= r["days"] < 300]),
        "monitoring": len([r for r in rows if r["days"] < 240]),
    }

    return _set_analysis(state, "harvest_schedule", data)


async def get_crop_maturity_distribution(state):
    rows = await get_filtered_dataset(state)

    stage_counts = {}
    for r in rows:
        stage_counts[r["stage"]] = stage_counts.get(r["stage"], 0) + 1

    return _set_analysis(state, "crop_maturity", stage_counts)


async def get_priority_fields(state):
    rows = await get_filtered_dataset(state)

    def score(r):
        return (
            (20 if r["status"] == "Ready to Harvest" else 0)
            + (r["days"] / 365 * 60)
            + (float(r.get("predicted_yield") or 0) * 0.4)
        )

    top = sorted(rows, key=score, reverse=True)[:10]

    return _set_analysis(state, "priority_fields", top)


# ================= MAIN AGENT ================= #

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


async def dashboard_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    return await fo_dashboard_agent(state)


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
    print("   analysis chars=", len(analysis_json))

    history_text = ""
    messages = state.get("messages", [])
    if isinstance(messages, list):
        for m in messages[-8:-1]:
            role = "Owner" if m.__class__.__name__ == "HumanMessage" else "Assistant"
            history_text += f"{role}: {m.content}\n"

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
        Conversation history:
        {history_text}
        Analysis: {json.dumps(analysis, ensure_ascii=False)}
        """
    print("\n🧠 [MANAGER RESPONSE AGENT] Prompt length:", len(prompt))
    start = time.perf_counter()
    res_text = await call_llm(prompt)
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
