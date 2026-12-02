from typing import Any

from supabase import Client

from backend.app.rag.embedding import embed_cv_text


def retrieve_jobs_by_embedding(
    supabase: Client, cv_embedding: list[float], limit: int = 10
) -> list[dict[str, Any]]:
    """Database ke match_jobs function se sab se milti julti jobs lo."""
    response = supabase.rpc(
        "match_jobs",
        {"query_embedding": cv_embedding, "match_count": limit},
    ).execute()
    return response.data or []


def retrieve_jobs(supabase: Client, cv_text: str, limit: int = 10) -> list[dict[str, Any]]:
    """CV text ka embedding bana kar top `limit` jobs wapas do."""
    if not cv_text.strip():
        raise ValueError("cv_text must not be empty.")
    cv_embedding = embed_cv_text(cv_text)
    return retrieve_jobs_by_embedding(supabase, cv_embedding, limit)