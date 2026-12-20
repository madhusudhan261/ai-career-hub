import json
import os
from pathlib import Path
from urllib.parse import urlencode
import http.client

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import Base, engine, SessionLocal
from models import Job

BASE_DIR = Path(__file__).resolve().parent.parent
SECRETS_FILE = BASE_DIR / ".streamlit" / "secrets.toml"
API_HOST = "jobs.indianapi.in"
API_PATH = "/jobs"

Base.metadata.create_all(bind=engine)

app = FastAPI(title="CareerAI-Hub API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_api_key():
    key = os.getenv("INDIAN_API_KEY", "").strip()
    if key:
        return key
    if SECRETS_FILE.exists():
        for line in SECRETS_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("INDIAN_API_KEY") and "=" in line:
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def first(raw, *names, default=""):
    for name in names:
        value = raw.get(name)
        if value not in (None, ""):
            return value
    return default


def normalize_job(raw, index=0):
    apply_url = str(first(raw, "apply_link", "apply_url", "url", default=""))
    source = "IndianAPI"
    try:
        host = urlparse(apply_url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            source = host
    except Exception:
        pass
    external_id = first(raw, "id", "job_id", default="")
    if external_id == "":
        external_id = f"{index}-{first(raw, 'company', default='company')}-{first(raw, 'title', 'job_title', default='job')}"
    return {
        "external_id": str(external_id),
        "title": str(first(raw, "title", "job_title", default="Job opportunity")),
        "company": str(first(raw, "company", "company_name", default="Company not specified")),
        "location": str(first(raw, "location", default="Location not specified")),
        "job_type": str(first(raw, "job_type", default="Not specified")),
        "experience": str(first(raw, "experience", default="Not specified")),
        "skills": str(first(raw, "education_and_skills", "skills", default="")),
        "description": str(first(raw, "job_description", "description", default="")),
        "apply_url": apply_url,
        "posted_date": str(first(raw, "posted_date", "date_posted", default="")),
        "source": source,
        "about_company": str(first(raw, "about_company", default="")),
    }


def fetch_indianapi_jobs(limit=100):
    api_key = get_api_key()
    if not api_key:
        raise RuntimeError("INDIAN_API_KEY is not configured.")
    connection = http.client.HTTPSConnection(API_HOST, timeout=30)
    try:
        query = urlencode({"limit": str(limit)})
        connection.request(
            "GET",
            f"{API_PATH}?{query}",
            headers={"x-api-key": api_key, "Accept": "application/json"},
        )
        response = connection.getresponse()
        body = response.read().decode("utf-8", errors="ignore")
        if response.status != 200:
            raise RuntimeError(f"IndianAPI HTTP {response.status}: {body[:500]}")
        payload = json.loads(body)
        if isinstance(payload, list):
            raw_jobs = payload
        elif isinstance(payload, dict):
            raw_jobs = next((payload[k] for k in ("jobs", "data", "results") if isinstance(payload.get(k), list)), None)
            if raw_jobs is None:
                raise RuntimeError("IndianAPI response did not contain a jobs list.")
        else:
            raise RuntimeError("Unexpected IndianAPI response.")
        return [normalize_job(job, i) for i, job in enumerate(raw_jobs) if isinstance(job, dict)]
    finally:
        connection.close()


@app.get("/")
def home():
    return {"message": "CareerAI-Hub backend is running!"}


@app.get("/health")
def health():
    return {"status": "ok", "service": "CareerAI-Hub backend"}


@app.get("/jobs/live")
def live_jobs(limit: int = 100):
    jobs = fetch_indianapi_jobs(max(1, min(limit, 500)))
    return {"count": len(jobs), "source": "IndianAPI", "live": True, "jobs": jobs}


@app.post("/jobs/sync")
def sync_jobs(limit: int = 100):
    jobs = fetch_indianapi_jobs(max(1, min(limit, 500)))
    db = SessionLocal()
    inserted = updated = 0
    try:
        for data in jobs:
            existing = db.query(Job).filter(Job.external_id == data["external_id"]).first()
            if existing:
                for key, value in data.items():
                    setattr(existing, key, value)
                updated += 1
            else:
                db.add(Job(**data))
                inserted += 1
        db.commit()
        return {"success": True, "source": "IndianAPI", "received": len(jobs), "inserted": inserted, "updated": updated}
    finally:
        db.close()


@app.get("/jobs")
def database_jobs(limit: int = 100):
    db = SessionLocal()
    try:
        rows = db.query(Job).order_by(Job.id.desc()).limit(max(1, min(limit, 500))).all()
        return [
            {
                "id": row.id,
                "external_id": row.external_id,
                "title": row.title,
                "company": row.company,
                "location": row.location,
                "job_type": row.job_type,
                "experience": row.experience,
                "skills": row.skills,
                "description": row.description,
                "apply_url": row.apply_url,
                "posted_date": row.posted_date,
                "source": row.source,
                "about_company": row.about_company,
            }
            for row in rows
        ]
    finally:
        db.close()
