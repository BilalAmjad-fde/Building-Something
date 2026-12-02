"""Run the Adzuna ingestion pipeline once and report its results.

Run from the repository root with: python -m script.check_ingestion_pipeline
This uses live Adzuna, Mistral, and Supabase credentials from the environment/.env.
"""

import asyncio
import logging

from pydantic import ValidationError

from backend.app.config import get_setting
from backend.app.db.supabase_client import get_supabase
from backend.app.ingestion.api_client import AdzunaClient
from backend.app.ingestion.deduplicator import JobDeduplicator
from backend.app.ingestion.greenhouse_client import GreenhouseClient
from backend.app.ingestion.sanitizer import JobSanitizer
from backend.app.models.job import JobListing
from backend.app.rag.embedding import embed_job_listing

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def required_text(job: dict, field: str) -> str:
    value = job.get(field)
    if isinstance(value, dict):
        value = value.get("display_name")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing required field: {field}")
    return value.strip()


def to_job_listing(raw_job: dict, source: str) -> JobListing:
    source_job_id = raw_job.get("id")
    if source_job_id is None:
        raise ValueError("Missing required field: id")
    if source == "adzuna":
        return JobListing(
            job_id=str(source_job_id), source="adzuna",
            source_job_id=str(source_job_id), adzuna_id=str(source_job_id),
            title=required_text(raw_job, "title"),
            company=required_text(raw_job, "company"),
            location=required_text(raw_job, "location"),
            description=raw_job.get("description"),
            redirect_url=raw_job.get("redirect_url"),
        )

    location = raw_job.get("location")
    if isinstance(location, dict):
        location = location.get("name")
    board = raw_job.get("_greenhouse_board", "")
    company = raw_job.get("company") or board
    return JobListing(
        job_id=f"{board}:{source_job_id}", source="greenhouse",
        source_job_id=f"{board}:{source_job_id}",
        title=required_text(raw_job, "title"),
        company=company,
        location=location if isinstance(location, str) and location else "United States",
        description=raw_job.get("content") or raw_job.get("description"),
        redirect_url=raw_job.get("absolute_url") or raw_job.get("url"),
    )


async def run_pipeline() -> dict[str, int]:
    settings = get_setting()
    # Importing the scheduler confirms the production Celery task and beat schedule load.
    from backend.app.ingestion.scheduler import celery_app

    scheduled_task = celery_app.tasks.get(
        "backend.app.ingestion.scheduler.fetch_and_store_jobs"
    )
    if scheduled_task is None or "fetch-jobs" not in celery_app.conf.beat_schedule:
        raise RuntimeError("The ingestion task is not registered in the Celery schedule")

    async with AdzunaClient() as client:
        adzuna_jobs = await client.fetch_jobs(settings.adzuna_country_code)
    async with GreenhouseClient() as client:
        greenhouse_jobs = await client.fetch_jobs()
    raw_jobs = [("adzuna", job) for job in adzuna_jobs] + [
        ("greenhouse", job) for job in greenhouse_jobs
    ]

    deduplicator = JobDeduplicator(get_supabase())
    counts = {"fetched": len(raw_jobs), "sanitized": 0, "invalid": 0,
              "embedded": 0, "inserted": 0, "duplicates": 0}

    for source, raw_job in raw_jobs:
        cleaned = JobSanitizer.sanitize_job(raw_job)
        counts["sanitized"] += 1
        try:
            job = to_job_listing(cleaned, source)
        except (ValueError, ValidationError) as exc:
            counts["invalid"] += 1
            logger.warning("Skipping invalid job: %s", exc)
            continue

        # Match the embedding input fields used by retrieval: title, description, location.
        embedding = embed_job_listing(job.title, job.description, job.location)
        job = job.model_copy(update={"embedding": embedding})
        counts["embedded"] += 1

        if deduplicator.add_if_new(job):
            counts["inserted"] += 1
            logger.info("Inserted %s — %s", job.title, job.location)
        else:
            counts["duplicates"] += 1
            logger.info("Skipped duplicate %s — %s", job.title, job.location)

    return counts


def main() -> None:
    counts = asyncio.run(run_pipeline())
    logger.info("Pipeline complete: %s", counts)


if __name__ == "__main__":
    main()
