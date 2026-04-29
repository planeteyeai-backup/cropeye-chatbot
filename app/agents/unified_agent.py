# unified_agent.py
from app.utils.json_utils import safe_json
from app.config import call_intent_llm, call_response_llm
# from app.config import call_llm 
import json
from app.prompts.intent_prompt import INTENT_SYSTEM_PROMPT
from app.prompts.response_prompt import RESPONSE_PROMPT
from app.utils.cache_filter import filter_cache_by_intent
from app.graph.router import LLM_MINIMAL_CONTEXT_INTENTS
import time

from langchain_core.messages import AIMessage

def _clean_llm_response(content: str) -> str:
    """Remove prompt artifact labels that sometimes leak into model output."""
    if not content:
        return ""

    cleaned_lines = []
    skip_prefixes = (
        "user message:",
        "conversation history:",
        "context:",
        "analysis:",
        "intent:",
        "language:",
    )

    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            cleaned_lines.append(line)
            continue
        lowered = stripped.lower()
        if any(lowered.startswith(prefix) for prefix in skip_prefixes):
            continue
        cleaned_lines.append(line)

    cleaned = "\n".join(cleaned_lines).strip()

    # If the model returned only labels/empty text after cleanup, fall back.
    return cleaned or content.strip()

async def unified_agent(state: dict) -> dict:
    
    messages = state["messages"]
    history_text = ""
    for m in messages[:-1]: 
        role = "Farmer" if m.__class__.__name__ == "HumanMessage" else "Assistant"
        history_text += f"{role}: {m.content}\n"

    user_message = messages[-1].content

    existing_intent = state.get("intent")
    language = state.get("user_language")
    analysis = state.get("analysis", {})
    context = state.get("context", {})

    if not language:
        language = state.get("detected_lang") or "en"
        state["user_language"] = language

    if not existing_intent:
        message_lower = user_message.lower().strip()
        greeting_responses = {
            "hi": "Hello! How can I help you with your farm today?",
            "hello": "Hello! How can I help you with your farm today?",
            "hey": "Hey! How can I assist you with your crops?",
            "namaste": "नमस्ते! मी तुमच्या शेतासाठी कशी मदत करू शकतो?",
            "नमस्ते": "नमस्ते! मी तुमच्या शेतासाठी कशी मदत करू शकतो?",
            "thanks": "You're welcome! Feel free to ask if you need anything else.",
            "thank you": "You're welcome! Feel free to ask if you need anything else.",
            "bye": "Goodbye! Take care of your crops!",
            "goodbye": "Goodbye! Take care of your crops!",
            "ok": "Got it! Anything else you'd like to know?",
            "okay": "Got it! Anything else you'd like to know?",
            "yes": "Understood. What would you like to know?",
            "no": "No problem. How can I help you?",
            "help": "I can help you with soil analysis, weather forecasts, irrigation advice, fertilizer recommendations, pest detection, and crop monitoring. What do you need?",
            "who are you": "I'm CropEye, your agriculture intelligence assistant. I help farmers with crop management, soil analysis, weather forecasts, and farming advice."
        }
 
        if message_lower in greeting_responses:
            state["intent"] = "general_explanation"
            state["final_response"] = greeting_responses[message_lower]
            state["user_language"] = language or "en"
            return state
      
        for key, response in greeting_responses.items():
            if key in message_lower and len(message_lower.split()) <= 3:
                state["intent"] = "general_explanation"
                state["final_response"] = response
                state["user_language"] = language or "en"
                return state

    if not existing_intent:
        conv_state = state.get("conversation_state") or {}
        previous_intent = conv_state.get("intent")
        previous_entities = conv_state.get("entities", {})
        

        context_info = ""
        if previous_intent:
            context_info = f"""
                PREVIOUS: intent={previous_intent}, entities={json.dumps(previous_entities, ensure_ascii=False)}
                - Short/ambiguous messages → likely same intent
                - New concept mentioned → choose matching intent
                """

        intent_prompt = f"""{INTENT_SYSTEM_PROMPT}
            {context_info}
            HISTORY:
            {history_text}

            MESSAGE: "{user_message}"
            """
        try:
            start = time.perf_counter()
            # response = await call_llm(intent_prompt)
            # content = await call_llm(intent_prompt)
            content = await call_intent_llm(intent_prompt)
            print(f"⏱ Intent LLM time: {time.perf_counter() - start:.3f}s")
   
            # content = ""
            # if hasattr(response, 'content'):
            #     content = response.content
            # elif hasattr(response, 'text'):
            #     content = response.text
            # elif isinstance(response, str):
            #     content = response
            # else:
            #     content = str(response)
            
            result = safe_json(content)
            
            intent = result.get("intent")
            entities = result.get("entities")
            
            if not intent:
                intent = intent or "general_explanation"
            
            state["intent"] = intent

            new_entities = entities if isinstance(entities, dict) else {}

            conv_state = state.get("conversation_state") or {}

            prev_entities = conv_state.get("entities", {})

            for k, v in prev_entities.items():
                if not new_entities.get(k):
                    new_entities[k] = v

            state["entities"] = new_entities
            conv_state["intent"] = state["intent"]
            conv_state["entities"] = state["entities"]

            state["conversation_state"] = conv_state
            
            if intent == "general_explanation":
                existing_intent = intent
            else:
                return state
            
        except Exception as e:
            print(f"UNIFIED_AGENT_ERROR (INTENT): {str(e)}")
            state["intent"] = "general_explanation"
            state["entities"] = {}
      
            if state["intent"] == "general_explanation":
                existing_intent = state["intent"]
            else:
                return state
    
    response_intent = existing_intent or state.get("intent", "general_explanation")
    response_mode = (state.get("entities") or {}).get("response_mode")

    cached_data = context.get("cached_data")

    if cached_data:
        filtered_cache = filter_cache_by_intent(response_intent, cached_data)

        filtered_cache = {k: v for k, v in filtered_cache.items() if v is not None}

        if filtered_cache:
            context["cached_data"] = filtered_cache
        else:
            context.pop("cached_data", None)


    analysis_str = "No analysis data available"
    if analysis:
        try:
            if isinstance(analysis, dict):
                analysis_str = json.dumps(analysis, indent=2, ensure_ascii=False)
            else:
                analysis_str = str(analysis)
        except Exception:
            analysis_str = str(analysis)
    
    context_str = "No context available"
    if context:
        try:
            if response_intent == "general_explanation":
                minimal_context = {
                    "plot_id": context.get("plot_id"),
                    "user_id": context.get("user_id")
                }
                context_str = json.dumps(minimal_context, indent=2, ensure_ascii=False)
                print(f"CONTEXT SENT TO LLM: {context_str}")

            elif response_intent in LLM_MINIMAL_CONTEXT_INTENTS:
                context.pop("cached_data", None)
                minimal_context = {"plot_id": context.get("plot_id")}
                context_str = json.dumps(minimal_context, indent=2, ensure_ascii=False)
                print(f"LLM CONTEXT (minimal): {context_str}")

            else:
                minimal_context = {
                    "plot_id": context.get("plot_id"),
                    "crop_stage": context.get("crop_stage"),
                    "plantation_date": context.get("plantation_date"),
                }
                context.pop("cached_data", None)
              
                context_str = json.dumps(minimal_context, indent=2, ensure_ascii=False)
                print(f"FARM CONTEXT SENT TO LLM: {context_str}")

        except Exception:
            context_str = str(context)
    
    # response_prompt = f"""{RESPONSE_PROMPT}
    #     User message: "{user_message}"
    #     context: {context_str}
    #     analysis: {analysis_str}
    #     """
    response_prompt = RESPONSE_PROMPT.format(
        intent=response_intent,
        language=language,
        context=context_str,
        analysis=analysis_str,
        user_message=user_message
    )
    response_prompt += f"\nQuestion response mode: {response_mode or 'null'}"
    response_prompt += (
        "\nInstruction: Use 'Question response mode' as the primary answer style. "
        "Do not default to generic summary when the mode is evaluation/impact/advice/comparison."
    )
    if history_text.strip():
        response_prompt += f"\nConversation History:\n{history_text}"
        history_lines = [line for line in history_text.splitlines() if line.strip()]
        print(f"HISTORY SENT TO RESPONSE LLM: lines={len(history_lines)}")
        print(f"HISTORY PREVIEW: {history_lines[-2:] if len(history_lines) >= 2 else history_lines}")
    else:
        print("HISTORY SENT TO RESPONSE LLM: lines=0")
    print(f"QUESTION RESPONSE MODE: {response_mode}")
    
    try:
        print("PROMPT LENGTH:", len(response_prompt))
        start = time.perf_counter()
        # response = await call_llm(response_prompt)
        # content = await call_llm(response_prompt)
        content = await call_response_llm(response_prompt)
        print(f"⏱ LLM call took {time.perf_counter()-start:.3f}s")
        # content = ""
        # if hasattr(response, 'content'):
        #     content = response.content
        # elif hasattr(response, 'text'):
        #     content = response.text
        # elif isinstance(response, str):
        #     content = response
        # else:
        #     content = str(response)
        
        content = content.strip()
        if content.startswith("```"):
            lines = content.split("\n")
            content = "\n".join([l for l in lines if not l.strip().startswith("```")])
        content = _clean_llm_response(content)
        
        state["final_response"] = content.strip()
        state["messages"].append(
            AIMessage(content=content.strip())
        )
        
    except Exception as e:
        print(f"UNIFIED_AGENT_ERROR (RESPONSE): {str(e)}")
        state["final_response"] = "I'm having trouble right now. Please try again."
    
    return state
