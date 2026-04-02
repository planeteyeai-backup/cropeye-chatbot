# Shapes context returned to API clients (no secrets, no huge Redis blobs).

from typing import Any, Dict, Optional

from app.graph.router import LLM_MINIMAL_CONTEXT_INTENTS, MAP_INTENTS


def sanitize_farmer_context_for_api(
    context: Optional[Dict[str, Any]],
    *,
    intent: Optional[str] = None,
    analysis: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if not context:
        return context
    out = {k: v for k, v in context.items() if k not in ("auth_token", "cached_data")}

    # soil_moisture_agent stores the same payload on context for in-graph reuse; clients read analysis.
    if analysis and isinstance(analysis, dict) and analysis.get("soil_moisture") is not None:
        out.pop("soil_moisture_analysis", None)
        out.pop("soil_moisture_cached_at", None)

    # Match LLM_MINIMAL_CONTEXT_INTENTS: farm metadata lives in analysis, not the envelope.
    if intent and intent in LLM_MINIMAL_CONTEXT_INTENTS:
        keys = ["plot_id", "user_id", "error"]
        if intent in MAP_INTENTS:
            keys.extend(["lat", "lon"])
        out = {k: out[k] for k in keys if k in out}

    return out
