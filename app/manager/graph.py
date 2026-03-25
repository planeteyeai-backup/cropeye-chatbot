from langgraph.graph import END, StateGraph
from langgraph.checkpoint.memory import MemorySaver

from app.manager.agents import (
    intent_agent,
    dashboard_agent,
    guide_agent,
    general_agent,
    harvesting_planner_agent,
    agroclimatic_agent,
    manager_profile_agent,
    response_agent,
)


def router(state: dict) -> str:
    intent = state.get("intent")
    print("🧭 [MANAGER ROUTER] intent=", intent)

    if intent == "harvesting":
        return "harvesting"
    if intent == "agroclimatic":
        return "agroclimatic"
    if intent == "dashboard":
        return "dashboard"
    if intent == "manager_profile":
        return "manager_profile"
    if intent == "guide":
        return "guide"
    return "general"


def manager_graph():
    builder = StateGraph(dict)

    builder.add_node("intent", intent_agent)
    builder.add_node("harvesting", harvesting_planner_agent)
    builder.add_node("agroclimatic", agroclimatic_agent)
    builder.add_node("dashboard", dashboard_agent)
    builder.add_node("manager_profile", manager_profile_agent)
    builder.add_node("guide", guide_agent)
    builder.add_node("general", general_agent)
    builder.add_node("response", response_agent)

    builder.set_entry_point("intent")
    builder.add_conditional_edges(
        "intent",
        router,
        {
            "harvesting": "harvesting",
            "agroclimatic": "agroclimatic",
            "dashboard": "dashboard",
            "manager_profile": "manager_profile",
            "guide": "guide",
            "general": "general",
        },
    )

    builder.add_edge("harvesting", "response")
    builder.add_edge("agroclimatic", "response")
    builder.add_edge("dashboard", "response")
    builder.add_edge("manager_profile", "response")
    builder.add_edge("guide", "response")
    builder.add_edge("general", "response")
    builder.add_edge("response", END)

    return builder.compile(checkpointer=MemorySaver())
