
from google import genai
import os
from dotenv import load_dotenv
import json
import asyncio
import time
from app.domain.dashboard.indices import FieldIndices

from collections import defaultdict
from datetime import datetime
from statistics import mean

# from app.field_officer.dashboard_api_service import fetch_dashboard_data
from app.services.api_service import get_api_service

from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


async def call_llm(prompt: str):
    loop = asyncio.get_event_loop()

    response = await loop.run_in_executor(
        None,
        lambda: client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )
    )
    return response.text


def extract_json(text: str):
    text = text.strip()
    text = text.replace("```json", "").replace("```", "")

    start = text.find("{")
    end = text.rfind("}")

    if start != -1 and end != -1:
        text = text[start:end+1]

    try:
        return json.loads(text)
    except:
        return {}

def load_vector_db():
    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))

    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )

    db = FAISS.load_local(
        os.path.join(CURRENT_DIR, "guide_vector_db"),
        embeddings,
        allow_dangerous_deserialization=True
    )
    return db 
db = load_vector_db()


async def intent_agent(state: dict):
    user_input = state.get("input")

    prompt = f"""
        You are an intent + entity extractor.

        Return ONLY valid JSON. No explanation.

        Intents:
        - dashboard → crop data, indices, brix, yield, stress
        - guide → advice, steps, recommendations
        - general → greeting or other

        If dashboard, map query_type:
        - crop_status_check
        - biomass_check
        - yield_info
        - stress_check
        - sugar_content_check
        - indices_check
        - recovery_rate_check

        Language:
        - english / marathi / kannada

        Rules:
        - Always return all fields
        - query_type only for dashboard, else null
        - plot_id only if explicitly mentioned, else null
        - If unclear → general

        Format:
        {{
        "intent": "...",
        "language": "...",
        "query_type": "... or null",
        "plot_id": "... or null"
        }}

        User: {user_input}
        """

    print("\n🧠 PROMPT LENGTH:", len(prompt))
    start = time.perf_counter()
    res_text = await call_llm(prompt)
    print(f"⏱ INTENT AGENT LLM time: {time.perf_counter() - start:.3f}s")

    parsed = extract_json(res_text)

    state["intent"] = parsed.get("intent", "general")

    plot_id_from_context = state.get("context", {}).get("plot_id")

    state["entities"] = {
        "intent": state["intent"],
        "language": parsed.get("language", "english"),
        "query_type": parsed.get("query_type"),
        "plot_id": plot_id_from_context   # ✅ ALWAYS from context
    }

    return state


async def dashboard_agent(state: dict):

    entities = state.get("entities", {})
    dashboard_type = entities.get("query_type")
    plot_id = state.get("context", {}).get("plot_id")

    analysis = {"dashboard": {}}

    if not plot_id:
        state["analysis"] = {
            "error": "plot_id is required. Please select the farmer in 'View Farmer Plot' and share the plot_id."
        }
        return state

    # data = await fetch_dashboard_data(plot_id)
    # api_service = get_api_service()

    # agro, harvest, stress, indices = await asyncio.gather(
    #     api_service.get_agro_stats(plot_id),
    #     api_service.get_harvest_status(plot_id),
    #     api_service.get_stress_events(plot_id),
    #     api_service.get_field_indices(plot_id),
    #     return_exceptions=True  
    # )

    api_service = get_api_service()

    if dashboard_type == "stress_check":
        stress = await api_service.get_stress_events(plot_id)

        data = {
            "stress": stress if isinstance(stress, dict) else {}
        }

    elif dashboard_type == "sugar_content_check":
        agro = await api_service.get_agro_stats(plot_id)

        data = {
            "agro": agro if isinstance(agro, dict) else {}
        }

    elif dashboard_type == "yield_info":
        agro = await api_service.get_agro_stats(plot_id)

        data = {
            "agro": agro if isinstance(agro, dict) else {}
        }

    elif dashboard_type == "biomass_check":
        agro = await api_service.get_agro_stats(plot_id)

        data = {
            "agro": agro if isinstance(agro, dict) else {}
        }

    elif dashboard_type == "crop_status_check":
        agro = await api_service.get_agro_stats(plot_id)
        harvest = await api_service.get_harvest_status(plot_id)

        data = {
            "agro": agro if isinstance(agro, dict) else {},
            "harvest": harvest if isinstance(harvest, dict) else {}
        }

    elif dashboard_type == "indices_check":
        indices = await api_service.get_field_indices(plot_id)

        data = {
            "indices": indices if isinstance(indices, list) else []
        }

    elif dashboard_type == "recovery_rate_check":
        agro = await api_service.get_agro_stats(plot_id)

        data = {
            "agro": agro if isinstance(agro, dict) else {}
        }

    else:
        data = {}

    # 👇 ADD THIS DEBUG
    # print("AGRO DATA:", agro)
    # print("HARVEST DATA:", harvest)
    # print("STRESS DATA:", stress)
    # print("INDICES DATA:", indices)

    # def safe_data(res):
    #     return res if isinstance(res, dict) else {}

    # data = {
    #     "agro": safe_data(agro),
    #     "harvest": safe_data(harvest),
    #     "stress": safe_data(stress),
    #     "indices": indices if isinstance(indices, list) else []
    # }

    if not data:
        state["analysis"] = {"error": "Dashboard data not available"}
        return state

    if dashboard_type == "crop_status_check":

        harvest = data.get("harvest", {})
        agro = data.get("agro", {})

        summary = harvest.get("harvest_summary", {})

        analysis["dashboard"]["crop"] = {
            "status": summary.get("harvest_status"),
            "days_to_harvest": agro.get("days_to_harvest"),
            "growth_stage": agro.get("current_growth_stage"),
            "plantation_type": agro.get("plantation_type")
        }

    elif dashboard_type == "biomass_check":

        agro = data.get("agro", {})
        biomass = agro.get("biomass", {})

        analysis["dashboard"]["biomass"] = {
            "mean": biomass.get("mean"),
            "min": biomass.get("min"),
            "max": biomass.get("max")
        }

    elif dashboard_type == "yield_info":

        agro = data.get("agro", {})
        yield_data = agro.get("brix_sugar", {}).get("sugar_yield", {})

        analysis["dashboard"]["yield"] = {
            "mean": yield_data.get("mean"),
            "min": yield_data.get("min"),
            "max": yield_data.get("max")
        }

    elif dashboard_type == "stress_check":

        stress_data = data.get("stress", {})

        analysis["dashboard"]["stress"] = {
            "stress_events": stress_data.get("total_events"),
            "index_type": stress_data.get("index_type"),
            "threshold": stress_data.get("threshold_used")
        }

    elif dashboard_type == "sugar_content_check":

        agro = data.get("agro", {})
        brix = agro.get("brix_sugar", {}).get("brix", {})

        analysis["dashboard"]["sugar_content"] = {
            "mean": brix.get("mean"),
            "min": brix.get("min"),
            "max": brix.get("max")
        }

    # elif dashboard_type == "indices_check":

    #     raw = data.get("indices", [])
    #     period = entities.get("time_period", "weekly")

    #     grouped = defaultdict(list)

    #     for item in raw:
    #         dt = datetime.fromisoformat(item["date"])
    #         key = f"{dt.year}-W{dt.isocalendar()[1]}"
    #         grouped[key].append(item)

    #     result = []

    #     for key, items in grouped.items():
    #         result.append({
    #             "date": key,
    #             "growth": mean([i["growth"] for i in items]),
    #             "stress": mean([i["stress"] for i in items]),
    #             "water": mean([i["water"] for i in items]),
    #             "moisture": mean([i["moisture"] for i in items]),
    #         })

    #     analysis["dashboard"]["indices"] = {
    #         "period": period,
    #         "series": result
    #     }
    elif dashboard_type == "indices_check":

        raw = await api_service.get_field_indices(plot_id)

        raw = raw if isinstance(raw, list) else []

        indices_logic = FieldIndices()

        result = await indices_logic.fetch(
            {"indices": raw},   # 👈 IMPORTANT
            period=entities.get("time_period", "weekly")
        )

        analysis["dashboard"]["indices"] = result

    elif dashboard_type == "recovery_rate_check":

        agro = data.get("agro", {})
        recovery = agro.get("brix_sugar", {}).get("recovery", {})

        analysis["dashboard"]["recovery_rate"] = {
            "mean": recovery.get("mean"),
            "min": recovery.get("min"),
            "max": recovery.get("max")
        }

    state["analysis"] = analysis
    return state


async def guide_agent(state: dict):

    query = state.get("input")
    docs = db.similarity_search(query, k=3)
    context = "\n".join([d.page_content for d in docs])

    state["rag_context"] = context
    state["analysis"] = {"guide": context, "source": "RAG"}

    return state


async def general_agent(state: dict):

    user_input = state.get("input")
    res_text = await call_llm(f"Reply politely: {user_input}")
    state["analysis"] = {"general": res_text}

    return state


def filter_analysis_for_llm(query_type: str, analysis: dict):
    dashboard = analysis.get("dashboard", {})

    if query_type == "stress_check":
        return {
            "stress_events": dashboard.get("stress", {}).get("stress_events"),
            "index_type": dashboard.get("stress", {}).get("index_type"),
        }

    elif query_type == "sugar_content_check":
        brix = dashboard.get("sugar_content", {})
        return {
            "mean_brix": brix.get("mean"),
            "min_brix": brix.get("min"),
            "max_brix": brix.get("max"),
        }

    elif query_type == "yield_info":
        y = dashboard.get("yield", {})
        return {
            "mean_yield": y.get("mean"),
            "min_yield": y.get("min"),
            "max_yield": y.get("max"),
        }

    elif query_type == "biomass_check":
        b = dashboard.get("biomass", {})
        return {
            "mean_biomass": b.get("mean"),
            "min_biomass": b.get("min"),
            "max_biomass": b.get("max"),
        }

    elif query_type == "crop_status_check":
        c = dashboard.get("crop", {})
        return {
            "status": c.get("status"),
            "growth_stage": c.get("growth_stage"),
            "days_to_harvest": c.get("days_to_harvest"),
        }
    elif query_type == "indices_check":
        indices = dashboard.get("indices", {})
        return {
            "period": indices.get("period"),
            "points": len(indices.get("series", []))
        }

    return dashboard  # fallback

async def response_agent(state: dict):

    data = state.get("analysis", {})
    entities = state.get("entities", {})
    lang = entities.get("language", "english")

    user_input = state.get("input", "")
    intent = entities.get("intent")
    query_type = entities.get("query_type")
    plot_id = entities.get("plot_id") or state.get("context", {}).get("plot_id")

    # data_json = json.dumps(data, ensure_ascii=False, default=str)

    filtered_data = filter_analysis_for_llm(query_type, data)
    data_json = json.dumps(filtered_data, ensure_ascii=False)

    # 🔍 DEBUG: DATA GOING TO LLM
    print("\n================ LLM DEBUG =================")
    print("INTENT:", intent)
    print("QUERY TYPE:", query_type)
    print("PLOT ID:", plot_id)

    print("\n📊 ANALYSIS DATA SENT TO LLM:")
    print(data_json)

    print("\n📏 ANALYSIS SIZE (chars):", len(data_json))

    # prompt = f"""
    #     You are CropEye assistant for field officers.

    #     IMPORTANT:
    #     - Respond ONLY in {lang}
    #     - Keep response short and clear

    #     User message: {user_input}
    #     Intent: {intent}
    #     Query type: {query_type}
    #     Plot ID: {plot_id or "not provided"}

    #     Data:
    #     {data_json}

    #     Rules:
    #     1. Short summary
    #     2. 2-3 practical steps
    #     3. If error → apologize + suggest next step
    #     4. End with a question
    #     """
    prompt = f"""
        You are CropEye assistant for FIELD OFFICERS.

        ROLE:
        - You are a data analyst, NOT a farming advisor
        - Your job is to analyze and report crop data
        - Do NOT give suggestions or recommendations

        IMPORTANT RULES:
        - Respond ONLY in {lang}
        - Be short, factual, and professional
        - Use ONLY the provided data
        - DO NOT add assumptions
        - DO NOT give advice (no irrigation, fertilizer, monitoring suggestions)

        User Query:
        {user_input}

        Intent: {intent}
        Query Type: {query_type}
        Plot ID: {plot_id or "not provided"}

        DATA:
        {data_json}

        RESPONSE RULES:

        1. If data is available:
        - Clearly state the observation
        - Use simple factual language
        - Example: "No stress detected", "Average brix is 21.1"

        2. If value = 0:
        - Clearly say "No issue detected"

        3. If data is missing/null:
        - Say "Data not available for this plot"

        4. DO NOT include:
        - Suggestions
        - Advice
        - Recommendations
        - Instructions to farmer

        5. Keep response:
        - 1–3 lines max
        - Clear and direct

        6. Only include question at end if absolutely needed

        OUTPUT STYLE:
        - Professional
        - Analytical
        - No extra explanation
        """

    print("\n🚀 RESPONSE AGENT PROMPT LENGTH:", len(prompt))
    start = time.perf_counter()
    res_text = await call_llm(prompt)
    print(f"⏱ RESPONSE AGENT LLM time: {time.perf_counter() - start:.3f}s")
    res_text = res_text.strip().replace("```", "")
    state["final_output"] = res_text

    return state