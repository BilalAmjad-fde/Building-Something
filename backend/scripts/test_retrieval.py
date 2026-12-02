from pathlib import Path

from backend.app.db.supabase_client import get_supabase  # use your real function name
from backend.app.parser.pdf_parser import PdfParser
from backend.app.rag.retriever import retrieve_jobs

supabase = get_supabase()

path = Path(__file__).parent.parent / "testing" / "sample" / "04testcv.pdf"
cv_text = PdfParser.extract_text(path)

jobs = retrieve_jobs(supabase, cv_text, limit=10)
print(f"Found {len(jobs)} jobs\n")
for rank, job in enumerate(jobs, 1):
    print(f"{rank:>2}. {job['similarity']:.3f} | {job['title']} | {job['company']} | {job['location']}")