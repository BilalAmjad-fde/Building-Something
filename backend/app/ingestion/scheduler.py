import asyncio
import logging
from datetime import timedelta
from typing import Any

from celery import Celery
from pydantic import ValidationError

# Load application settings and services used for scheduling and ingestion.
from backend.app.config import get_setting
from backend.app.db.supabase_client import get_supabase
from backend.app.ingestion.api_client import AdzunaClient
from backend.app.ingestion.deduplicator import JobDeduplicator
from backend.app.ingestion.greenhouse_client import GreenhouseClient
from backend.app.ingestion.sanitizer import JobSanitizer
from backend.app.models.job import JobListing

# Configure the module logger and load settings once at startup.
logger = logging.getLogger(__name__)
settings = get_setting()

# Create the Celery application with the configured Redis broker.
celery_app = Celery("job-fetcher", broker=settings.celery_broker_url)

# Register the periodic job-fetch task and run it at the configured interval.
celery_app.conf.beat_schedule = {
    "fetch-jobs": {
        "task": "backend.app.ingestion.scheduler.fetch_and_store_jobs",
        "schedule": timedelta(hours=settings.fetch_interval_hour),
    }
}


def _required_text(job: dict[str, Any], field: str, source: str) -> str:
    value = job.get(field)

    # Some fields contain a display_name value instead of a direct string.
    if isinstance(value, dict):
        value = value.get("display_name")

    # Reject missing, empty, or non-string values so invalid jobs are not stored.
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{source} job is missing required field: {field}")

    # Return the validated text to the caller.
    return value


def _to_adzuna_listing(job: dict[str, Any]) -> JobListing:
    source_job_id = job.get("id")
    if source_job_id is None:
        raise ValueError("Adzuna job is missing required field: id")
    return JobListing(
        job_id=str(source_job_id),
        source="adzuna",
        source_job_id=str(source_job_id),
        adzuna_id=str(source_job_id),
        title=_required_text(job, "title", "Adzuna"),
        company=_required_text(job, "company", "Adzuna"),
        location=_required_text(job, "location", "Adzuna"),
        description=job.get("description"),
        redirect_url=job.get("redirect_url"),
    )


def _to_greenhouse_listing(job: dict[str, Any]) -> JobListing:
    source_job_id = job.get("id")
    if source_job_id is None:
        raise ValueError("Greenhouse job is missing required field: id")
    location = job.get("location")
    if isinstance(location, dict):
        location = location.get("name")
    company = job.get("company") or job.get("_greenhouse_board")
    if not isinstance(company, str) or not company.strip():
        raise ValueError("Greenhouse job is missing required field: company")
    board = job.get("_greenhouse_board", "")
    unique_source_id = f"{board}:{source_job_id}"
    return JobListing(
        job_id=unique_source_id,
        source="greenhouse",
        source_job_id=unique_source_id,
        title=_required_text(job, "title", "Greenhouse"),
        company=company,
        location=location.strip() if isinstance(location, str) else "United States",
        description=job.get("content") or job.get("description"),
        redirect_url=job.get("absolute_url") or job.get("url"),
    )


async def _fetch_and_store_jobs() -> int:
    # Initialize deduplication with the Supabase database client.
    deduplicator = JobDeduplicator(get_supabase())

    # Track how many unique, newly added jobs are found.
    added_count = 0

    # Fetch both sources, then send their records through the same processing path.
    async with AdzunaClient() as adzuna_client:
        adzuna_jobs = await adzuna_client.fetch_jobs(settings.adzuna_country_code)
    async with GreenhouseClient() as greenhouse_client:
        greenhouse_jobs = await greenhouse_client.fetch_jobs()

    source_jobs = [
        ("Adzuna", raw, _to_adzuna_listing) for raw in adzuna_jobs
    ] + [("Greenhouse", raw, _to_greenhouse_listing) for raw in greenhouse_jobs]
    for source, raw_job, to_listing in source_jobs:
        # Sanitize raw job data before validating or storing it.
        cleaned_job = JobSanitizer.sanitize_job(raw_job)
        try:
            # Convert the cleaned response into the application's job model.
            job = to_listing(cleaned_job)
        except (ValueError, ValidationError) as exc:
            # Log malformed jobs and continue processing the remaining results.
            logger.warning("Skipping invalid %s job: %s", source, exc)
            continue

        # Store the job only when it is not already present and increase the count.
        if deduplicator.add_if_new(job):
            added_count += 1

    # Return the number of new jobs for reporting or task monitoring.
    return added_count


@celery_app.task(name="backend.app.ingestion.scheduler.fetch_and_store_jobs")
def fetch_and_store_jobs() -> int:
    # Bridge the async ingestion workflow to the synchronous Celery task interface.
    return asyncio.run(_fetch_and_store_jobs())
