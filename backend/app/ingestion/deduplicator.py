from supabase import Client

from backend.app.models.job import JobListing


class JobDeduplicator:
    """Insert jobs only when their provider ID or content hash is new."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def add_if_new(self, job: JobListing) -> bool:
        """Return True when the job was inserted, or False when its hash already exists."""
        if not job.content_hash:
            raise ValueError("Job must have a content_hash before it can be stored.")

        query = self._client.table("jobs").select("id")
        if job.source_job_id:
            existing = (
                query.eq("source", job.source)
                .eq("source_job_id", job.source_job_id)
                .limit(1)
                .execute()
            )
            if existing.data:
                return False

        existing = (
            self._client.table("jobs")
            .select("id")
            .eq("content_hash", job.content_hash)
            .limit(1)
            .execute()
        )
        if existing.data:
            return False

        self._client.table("jobs").insert(
            job.model_dump(mode="json", exclude={"job_id", "adzuna_id"})
            | ({"adzuna_id": job.source_job_id} if job.source == "adzuna" else {})
        ).execute()
        return True
