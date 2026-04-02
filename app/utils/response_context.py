# Shapes context returned to API clients (no secrets, no huge Redis blobs).

from typing import Any, Dict, Optional


def sanitize_farmer_context_for_api(context: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not context:
        return context
    out = {k: v for k, v in context.items() if k not in ("auth_token", "cached_data")}
    return out
