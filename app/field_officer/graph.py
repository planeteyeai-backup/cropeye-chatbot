# app/field_officer/graph.py

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from app.field_officer.agents import intent_agent, general_agent, response_agent, dashboard_agent, guide_agent

def router(state):

    intent = state.get("intent")

    if intent == "dashboard":
        return "dashboard"

    elif intent == "guide":
        return "guide"

    else:
        return "general"


def field_officer_graph():

    builder = StateGraph(dict)

    builder.add_node("intent", intent_agent)
    builder.add_node("dashboard", dashboard_agent)
    builder.add_node("guide", guide_agent)
    builder.add_node("general", general_agent)
    builder.add_node("response", response_agent)

    builder.set_entry_point("intent")

    builder.add_conditional_edges(
        "intent",
        router,
        {
            "dashboard": "dashboard",
            "guide": "guide",
            "general": "general"
        }
    )

    builder.add_edge("dashboard", "response")
    builder.add_edge("guide", "response")
    builder.add_edge("general", "response")

    builder.add_edge("response", END)

    memory = MemorySaver()

    return builder.compile(checkpointer=memory)