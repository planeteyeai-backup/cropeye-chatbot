
# app/main.py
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
from app.utils.timer import Timer
from app.graph.graph import build_graph   
from app.services.api_service import get_api_service
from app.services.farm_context_service import get_farm_context
from app.memory.redis_manager import redis_manager
from app.services.voice_service import ( transcribe_audio_base64, text_to_speech, get_tts_lang, clean_text_for_tts  )
import logging

from app.field_officer.graph import field_officer_graph
from app.manager.graph import manager_graph
from app.owner.graph import owner_graph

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

class ChatResponse(BaseModel):
    response: str
    intent: Optional[str] = None

class InitializePlotRequest(BaseModel):
    plot_id: str  

class VoiceChatRequest(BaseModel):
    message: Optional[str] = None
    audio_base64: Optional[str] = None
    content_type: Optional[str] = None 
    user_id: Optional[int] = None
    plot_id: Optional[str] = None
    include_audio: Optional[bool] = True 

@app.on_event("startup")
async def preload_public_plots():
    print("\n🚀 Preloading public plots into cache...\n")

    api = get_api_service(None)

    try:
        data = await api.get_public_plots()
        if "error" not in data:
            redis_manager.set("public_plots", data, ttl=86400)
            print("✅ Public plots cached successfully")
        else:
            print("❌ Failed to preload plots:", data)
    except Exception as e:
        print("❌ Startup preload failed:", str(e))
        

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


async def run_initialization(plot_id, token):
    api = get_api_service(token)
    try:
        plots = redis_manager.get("public_plots")
        if not plots:
            logger.error("❌ public_plots not found in cache")
            redis_manager.set_plot_status(plot_id, "failed")
            return

        lat, lon = None, None

        for plot in plots.get("results", []):
            pid = plot.get("fastapi_plot_id")

            if str(pid) == str(plot_id):
                loc = plot.get("location", {})
                lat = loc.get("latitude")
                lon = loc.get("longitude")
                break

        if lat is None or lon is None:
            redis_manager.set_plot_status(plot_id, "failed")
            return
       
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

        farm_context = await get_farm_context(
            plot_name=plot_id,
            user_id=None,
            auth_token=None
        )
        redis_manager.set_farm_context(plot_id, farm_context)
        print(f"\n🎉 ALL API DATA FETCHED FOR PLOT {plot_id} AT {datetime.now().strftime('%H:%M:%S')}\n")
        redis_manager.set_plot_status(plot_id, "ready")

    except Exception as e:
        logger.exception("Initialization failed")
        redis_manager.set_plot_status(plot_id, "failed")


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


@app.post("/initialize-plot")
async def initialize_plot(request: InitializePlotRequest):
    plot_id = request.plot_id
    redis_manager.set_plot_status(plot_id, "processing")

    await run_initialization(plot_id, None)

    return {
        "status": "initializing",
        "message": "All APIs are being fetched in background"
    }

@app.post("/chat/farmer")
async def chat(request: ChatRequest):
    auth_token = None
    timer = Timer()

    user_id = request.user_id 
    plot_id = request.plot_id 
    plot_id = str(plot_id)

    message_lower = request.message.lower().strip()
    simple_greetings = {
        "hi", "hello", "hey", "namaste", "नमस्ते", "thanks", "thank you", "bye", 
        "goodbye", "ok", "okay", "yes", "no", "hmm", "help", "who are you", "how are you", "how are you doing"
    }
    is_simple_greeting = message_lower in simple_greetings or (
        len(message_lower.split()) <= 2 and any(word in message_lower for word in ["hi", "hello", "hey", "thanks", "bye", "how are you", "how are you doing"])
    )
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
        "user_language": previous_language, 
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

    farm_context = redis_manager.get_farm_context(plot_id)
    timer.step("farm context fetch")
    if not farm_context:
        return {"error": "Farm context not initialized. Please run /initialize-plot first."}

    state["context"].update(farm_context)

    logger.info(f"PLOT DEBUG → plot_id={state['context'].get('plot_id')} "
                f"lat={state['context'].get('lat')} "
                f"lon={state['context'].get('lon')}")

    if state["context"].get("lat") is None:
        return {"error": "Plot location missing"}
      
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

    user_message = (request.message or "").strip()

    detected_lang = None
    if not user_message and request.audio_base64:
        transcribed, detected_lang = transcribe_audio_base64(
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
        "user_language": previous_language,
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

    farm_context = redis_manager.get_farm_context(plot_id)
    if not farm_context:
        return {"error": "Farm context not initialized. Please run /initialize-plot first."}

    state["context"].update(farm_context)

    if state["context"].get("lat") is None:
        return {"error": "Plot location missing"}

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

    final_response = result.get("final_response") or ""
    user_language = result.get("user_language")
    # tts_lang = get_tts_lang(user_language)
    tts_lang = get_tts_lang(detected_lang or user_language)

    # speak_text = final_response
    speak_text = clean_text_for_tts(final_response)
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
        "transcribed": user_message if request.audio_base64 else None,
        "error": None,
    }

@app.post("/refresh-plot")
async def refresh_plot(request: InitializePlotRequest):
    plot_id = request.plot_id

    logger.info(f"🔄 Refreshing plot {plot_id} (safe refresh)")

    redis_manager.set_plot_status(plot_id, "processing")

    await run_initialization(plot_id, None)

    return {
        "status": "refreshing",
        "message": "Refreshing with safe update (old cache preserved if API fails)"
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

        return { 
            "response": result.get("final_output", "No response generated"),
            "intent":result.get("intent"),
            "analysis": result.get("analysis") 
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/voicebot/field-officer")
async def voice_chat_field_officer(request: VoiceChatRequest):
    user_id = request.user_id
    plot_id = str(request.plot_id) if request.plot_id is not None else None
    include_audio = request.include_audio is not False
    detected_lang = None

    user_message = (request.message or "").strip()

    if not user_message and request.audio_base64:
        transcribed, detected_lang = transcribe_audio_base64(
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
    # Use Whisper-detected language for better matching of TTS voice.
    tts_lang = get_tts_lang(detected_lang or user_language)

    # speak_text = final_response
    speak_text = clean_text_for_tts(final_response)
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
async def chat_manager(req: ChatRequest):
    try:
        user_id = req.user_id
        thread_id = f"mgr_{user_id}"
        config = {"configurable": {"thread_id": thread_id}}

        snapshot = mgr_graph.get_state(config)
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
    detected_lang = None
    user_message = (request.message or "").strip()

    if not user_message and request.audio_base64:
        transcribed, detected_lang = transcribe_audio_base64(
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
        "context": {"user_id": user_id, "plot_id": request.plot_id},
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

    tts_lang = get_tts_lang(detected_lang or payload.get("language"))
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
    detected_lang = None
    user_message = (request.message or "").strip()

    if not user_message and request.audio_base64:
        transcribed, detected_lang = transcribe_audio_base64(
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

    tts_lang = get_tts_lang(detected_lang or payload.get("language"))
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


