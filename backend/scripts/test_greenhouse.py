"""Check whether configured Greenhouse boards return US job listings.

Run from the repository root with: python -m backend.scripts.test_greenhouse
"""

import asyncio
import logging

from backend.app.config import get_setting
from backend.app.ingestion.greenhouse_client import GreenhouseClient


async def main() -> None:
    settings = get_setting()
    boards = [token.strip() for token in settings.greenhouse_board_tokens.split(",") if token.strip()]

    if not boards:
        print("No Greenhouse boards configured. Set GREENHOUSE_BOARD_TOKENS in .env.")
        return

    print(f"Checking {len(boards)} Greenhouse board(s)...")
    try:
        async with GreenhouseClient() as client:
            jobs = await client.fetch_jobs()
    except Exception:
        logging.exception("Greenhouse job fetch failed")
        raise SystemExit(1)

    if jobs:
        print(f"Success: fetched {len(jobs)} US job(s).")
        for job in jobs[:5]:
            title = job.get("title", "(untitled)")
            board = job.get("_greenhouse_board", "(unknown board)")
            print(f"- [{board}] {title}")
    else:
        print("Fetch completed, but no US jobs were returned by the configured boards.")


if __name__ == "__main__":
    asyncio.run(main())
