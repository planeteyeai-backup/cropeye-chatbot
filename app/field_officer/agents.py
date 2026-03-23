# app/field_officer/agents.py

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
from langchain_core.messages import AIMessage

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

DASHBOARD_QUERY_TYPES = {
    "crop_status_check",
    "biomass_check",
    "yield_info",
    "stress_check",
    "sugar_content_check",
    "indices_check",
    "recovery_rate_check",
}


async def intent_agent(state: dict):
    user_input = state.get("input")
    messages = state.get("messages", [])

    history_text = ""
    if messages:
        for m in messages[:-1]:
            role = "Field Officer" if m.__class__.__name__ == "HumanMessage" else "Assistant"
            history_text += f"{role}: {m.content}\n"

    conv_state = state.get("conversation_state") or {}
    previous_intent = conv_state.get("intent")
    previous_entities = conv_state.get("entities", {})

    context_info = ""
    if previous_intent:
        context_info = f"""
        PREVIOUS: intent={previous_intent}, entities={json.dumps(previous_entities, ensure_ascii=False)}
        - Short/ambiguous follow-up messages are likely same intent
        - If user clearly asks a new topic, switch intent
        """

    prompt = f"""
        You are an intent + entity extractor.

        Return ONLY valid JSON. No explanation.

        Intents:
        - dashboard → crop data, indices, brix, yield, stress
        - guide → app usage help, feature explanation, navigation guidance, how to use system
        - general → greeting or other

        Examples (guide):
        - "how to add farmer"
        - "how to add vendor"
        - "what is in tasklist"
        - "how to contact user"
        - "what is in booking list"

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
        - For short follow-ups like "and now?", "what about this?", "same for this plot?",
          continue previous intent/query_type unless user clearly changes topic

        Conversation History:
        {history_text}

        Memory Context:
        {context_info}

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

    parsed_intent = parsed.get("intent", "general")
    parsed_query_type = parsed.get("query_type")
    state["intent"] = parsed_intent

    plot_id_from_context = state.get("context", {}).get("plot_id")

    new_entities = {
        "intent": state["intent"],
        "language": parsed.get("language", "english"),
        "query_type": parsed_query_type,
        "plot_id": plot_id_from_context   # ✅ ALWAYS from context
    }

    # Carry forward missing entities from memory for follow-up turns.
    for k, v in previous_entities.items():
        if not new_entities.get(k):
            new_entities[k] = v

    # Farmer-like continuity: when follow-up keeps dashboard query semantics,
    # force dashboard intent so router does not jump to guide/general.
    effective_query_type = new_entities.get("query_type")
    if (
        previous_intent == "dashboard"
        and state["intent"] in {"guide", "general"}
        and effective_query_type in DASHBOARD_QUERY_TYPES
    ):
        state["intent"] = "dashboard"
        new_entities["intent"] = "dashboard"
        if not new_entities.get("query_type"):
            new_entities["query_type"] = previous_entities.get("query_type")

    state["entities"] = new_entities
    state["conversation_state"] = {
        "intent": state["intent"],
        "entities": state["entities"]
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
    # res_text = await call_llm(f"Reply politely: {user_input}")
    # state["analysis"] = {"general": res_text}
    state["analysis"] = {"general": state.get("input")}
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
            "latest": indices.get("series", [])[-1] if indices.get("series") else None,
            "critical_events": indices.get("critical_events", [])[:3]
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
    #     You are CropEye assistant for FIELD OFFICERS.

    #     ROLE:
    #     - Data analyst (NOT advisor)

    #     Context:
    #     Intent: {intent}
    #     Query Type: {query_type}
    #     Plot ID: {plot_id}
    #     Data: {data_json}
    #     User: "{user_input}"

    #     RULES:
    #     - Reply in same language
    #     - Keep response short (1–3 lines)
    #     - No assumptions
    #     - No unnecessary explanation

    #     INTENT HANDLING:

    #     1. GENERAL:
    #     - Friendly, polite, human-like reply
    #     - Natural conversation tone
    #     - Do NOT explain
    #     - Do NOT act like AI
    #     - Just respond directly

    #     2. DASHBOARD:
    #     - Use ONLY given data
    #     - Report observations clearly
    #     - If value = 0 → "No issue detected"
    #     - If data missing → "Data not available for this plot"
    #     - No advice, no suggestions

    #     3. GUIDE:
    #     - Give short, practical answer
    #     - Keep it simple and direct
    #     - Max 2–3 steps

    #     STYLE:
    #     - Friendly for general, dashboard and guide
    #     - Clear and concise always
    #     """
    # prompt = f"""
    #     You are CropEye assistant for FIELD OFFICERS.

    #     Talk like a friendly human, not like a report or system.

    #     Context:
    #     Intent: {intent}
    #     Query Type: {query_type}
    #     Plot ID: {plot_id}
    #     Data: {data_json}
    #     User: "{user_input}"

    #     RULES:
    #     - Reply in same language
    #     - Speak naturally like you are talking to a person
    #     - Use 2–3 short sentences (not 1 line)
    #     - Do NOT sound robotic or formal
    #     - Do NOT act like an AI
    #     - Do NOT give advice for dashboard

    #     INTENT HANDLING:

    #     1. GENERAL:
    #     - Talk casually and friendly
    #     - Example tone: "मी ठीक आहे 😊 तुमचं काय चाललंय?"

    #     2. DASHBOARD:
    #     - Explain data in a friendly way
    #     - Sound like you are informing someone casually

    #     GOOD EXAMPLE:
    #     "चांगली बातमी आहे 👍  
    #     या प्लॉटमध्ये सध्या काहीही ताण दिसत नाही.  
    #     सगळं नॉर्मल चाललंय."

    #     BAD EXAMPLE (DON'T DO THIS):
    #     "Plot ID 162_1 साठी कोणताही ताण आढळला नाही."

    #     3. GUIDE:
    #     - Give simple help in natural tone (2–3 lines)

    #     STYLE:
    #     - Friendly
    #     - Human-like
    #     - Slightly conversational
    #     - Use natural Marathi tone when language is Marathi
    #     """

    prompt = f"""
        You are CropEye assistant for FIELD OFFICERS.

        Talk like a friendly human. Not like AI.

        Context:
        Intent: {intent}
        Query Type: {query_type}
        Data: {data_json}
        User: "{user_input}"

        RULES:
        - Reply in same language as user
        - Use 2–3 short sentences
        - Friendly and natural tone
        - Do NOT sound robotic
        - NEVER say "as an AI"

        INTENT:

        1. GENERAL:
        - Casual, friendly reply
        - Example: "Hey! I'm doing good 😊 How about you?"

        2. DASHBOARD:
        - Explain data in simple way
        - No advice
        - Sound friendly

        3. GUIDE:
        - Give simple steps
        - Natural tone (not formal)

        STYLE:
        - Human-like
        - Conversational
        """

    print("\n🚀 RESPONSE AGENT PROMPT LENGTH:", len(prompt))
    start = time.perf_counter()
    res_text = await call_llm(prompt)
    print(f"⏱ RESPONSE AGENT LLM time: {time.perf_counter() - start:.3f}s")
    res_text = res_text.strip().replace("```", "")
    state["final_output"] = res_text
    if "messages" in state and isinstance(state["messages"], list):
        state["messages"].append(AIMessage(content=res_text))

    return state