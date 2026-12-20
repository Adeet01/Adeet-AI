"""
Dynamic App Discovery (`search_apps(query)`):
Searches Adeet AI's up-to-250-app registry dynamically using weighted token/alias/category matching
and returns ONLY the top 1-3 most relevant integrations with live user capability state.
Never loads full action schemas for unrelated integrations.
"""

import re
from typing import Any, Dict, List, Optional

from core.universal_control.registry_manager import RegistryManager
from core.universal_control.capability_resolver import CapabilityResolver


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> List[str]:
    return _TOKEN_RE.findall(str(text or "").lower())


def search_apps(
    query: str,
    registry: RegistryManager,
    resolver: Optional[CapabilityResolver] = None,
    user_id: Optional[Any] = None,
    platform: str = "windows",
    limit: int = 3,
) -> List[Dict[str, Any]]:
    raw = str(query or "").strip().lower()
    if not raw:
        return []
    limit = max(1, min(3, int(limit or 3)))
    q_tokens = set(_tokens(raw))
    if not q_tokens:
        return []

    scored: List[tuple] = []
    for item in registry.get_all_apps():
        score = 0.0
        app_id = str(item.get("app_id") or "").lower()
        app_name = str(item.get("app_name") or "").lower()
        aliases = [str(a).lower() for a in (item.get("aliases") or [])]
        cat = str(item.get("category") or "").lower()
        desc = str(item.get("description") or "").lower()
        actions = [str(a).lower().replace("_", " ") for a in (item.get("supported_actions") or [])]

        if app_id in q_tokens or app_id.replace("_", " ") in raw:
            score += 40.0
        if app_name in raw:
            score += 45.0
        for al in aliases:
            if al in raw:
                score += 36.0 if " " in al or len(al) >= 4 else 24.0
            elif any(tok in q_tokens for tok in _tokens(al)):
                score += 14.0

        name_toks = set(_tokens(app_name))
        overlap_name = len(q_tokens & name_toks)
        if overlap_name:
            score += overlap_name * 16.0

        desc_toks = set(_tokens(desc)) | set(_tokens(" ".join(actions))) | set(_tokens(cat))
        overlap_desc = len(q_tokens & desc_toks)
        if overlap_desc:
            score += overlap_desc * 5.0

        if score <= 0:
            continue

        enriched = dict(item)
        if resolver is not None:
            state = resolver.resolve_app_state(item, user_id=user_id, platform=platform)
            enriched.update(state)
            if state.get("availability") == "connected_authorized":
                score += 4.0
            elif state.get("availability") == "unsupported":
                score -= 5.0
        enriched["_match_score"] = round(score, 2)
        scored.append((score, enriched))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:limit]]
