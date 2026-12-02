create or replace function match_jobs(
  query_embedding vector(1024),
  match_count int default 20
)
returns table (
  id uuid,
  title text,
  company text,
  location text,
  description text,
  redirect_url text,
  posting_date date,
  similarity float
)
language sql
stable
as $$
  select
    j.id, j.title, j.company, j.location, j.description,
    j.redirect_url, j.posting_date,
    1 - (j.embedding <=> query_embedding) as similarity
  from public.jobs j
  where j.embedding is not null
  order by j.embedding <=> query_embedding
  limit match_count;
$$;

notify pgrst, 'reload schema';