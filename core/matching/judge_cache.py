"""Stored judge replies (core.database.models.JudgeResponseCache): load the
ones a run needs up front, save the new ones at the end."""

from __future__ import annotations

from sqlalchemy import select

from core.database.models import JudgeResponseCache
from core.database.session import session_scope


def load_cached_responses(keys: set[str]) -> dict[str, str]:
    if not keys:
        return {}
    found: dict[str, str] = {}
    key_list = sorted(keys)
    with session_scope() as session:
        for start in range(0, len(key_list), 500):
            for row in session.scalars(
                select(JudgeResponseCache).where(JudgeResponseCache.key.in_(key_list[start : start + 500]))
            ):
                found[row.key] = row.response_text
    return found


def save_cached_responses(model: str, responses: dict[str, str]) -> None:
    if not responses:
        return
    with session_scope() as session:
        for key, text in responses.items():
            session.merge(JudgeResponseCache(key=key, model=model, response_text=text))
