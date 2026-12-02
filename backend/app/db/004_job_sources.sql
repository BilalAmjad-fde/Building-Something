ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'adzuna',
    ADD COLUMN IF NOT EXISTS source_job_id text;

UPDATE public.jobs
SET source_job_id = adzuna_id
WHERE source_job_id IS NULL AND adzuna_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS jobs_source_source_job_id_uidx
    ON public.jobs (source, source_job_id)
    WHERE source_job_id IS NOT NULL;
