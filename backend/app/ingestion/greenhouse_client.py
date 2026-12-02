"""Asynchronous client for public Greenhouse job boards."""

from types import TracebackType
from typing import Any

import httpx

from backend.app.config import get_setting


class GreenhouseClient:
    """Fetch published US job posts from configured Greenhouse boards."""

    _BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        setting = get_setting()
        self._board_tokens = [
            token.strip()
            for token in setting.greenhouse_board_tokens.split(",")
            if token.strip()
        ]
        self._client = client if client is not None else httpx.AsyncClient(timeout=30.0)
        self._owns_client = client is None

    async def fetch_jobs(
        self, board_tokens: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """Fetch jobs with descriptions, retaining only jobs explicitly located in the US.

        Greenhouse exposes jobs per company board, so callers may pass board tokens;
        otherwise the comma-separated GREENHOUSE_BOARD_TOKENS setting is used.
        """
        tokens = board_tokens if board_tokens is not None else self._board_tokens
        jobs: list[dict[str, Any]] = []
        for token in tokens:
            token = token.strip()
            if not token:
                continue
            response = await self._client.get(
                f"{self._BASE_URL}/{token}/jobs", params={"content": "true"}
            )
            response.raise_for_status()
            payload = response.json()
            for job in payload.get("jobs", []):
                if isinstance(job, dict) and self._is_us_job(job):
                    jobs.append({**job, "_greenhouse_board": token})
        return jobs

    @staticmethod
    def _is_us_job(job: dict[str, Any]) -> bool:
        locations: list[str] = []
        location = job.get("location")
        if isinstance(location, dict):
            name = location.get("name")
            if isinstance(name, str):
                locations.append(name)
        elif isinstance(location, str):
            locations.append(location)

        for office in job.get("offices", []):
            if isinstance(office, dict):
                for key in ("location", "name"):
                    value = office.get(key)
                    if isinstance(value, str):
                        locations.append(value)

        markers = ("united states", "u.s.a.", "usa", " us", "us ", "(us)")
        return any(
            any(marker in f" {value.lower()} " for marker in markers)
            for value in locations
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> "GreenhouseClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()
