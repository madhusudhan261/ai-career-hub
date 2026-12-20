import os
import sys
import json
import subprocess
import textwrap
import http.client
from pathlib import Path
from urllib.parse import urlencode, urlparse

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
VENV_DIR = BACKEND_DIR / "venv"
STREAMLIT_DIR = ROOT / ".streamlit"
SECRETS_FILE = STREAMLIT_DIR / "secrets.toml"
APP_FILE = ROOT / "app.py"
REQUIREMENTS_FILE = ROOT / "requirements.txt"
README_FILE = ROOT / "README.md"
GITIGNORE_FILE = ROOT / ".gitignore"
API_HOST = "jobs.indianapi.in"
API_PATH = "/jobs"

PYTHON_EXE = (
    VENV_DIR / "Scripts" / "python.exe"
    if os.name == "nt"
    else VENV_DIR / "bin" / "python"
)


def title(message):
    print()
    print("=" * 70)
    print(message)
    print("=" * 70)


def info(message):
    print(f"[INFO] {message}")


def success(message):
    print(f"[OK]   {message}")


def warning(message):
    print(f"[WARN] {message}")


def error(message):
    print(f"[ERROR] {message}")


def write_file(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")
    try:
        display = path.relative_to(ROOT)
    except ValueError:
        display = path
    success(f"Created: {display}")


def run_command(command, cwd=None):
    info("Running: " + " ".join(str(x) for x in command))
    result = subprocess.run(command, cwd=str(cwd) if cwd else None)
    if result.returncode != 0:
        raise RuntimeError(f"Command failed with exit code {result.returncode}")
    return result


REQUIREMENTS = """
streamlit>=1.40,<2
fastapi>=0.115
uvicorn[standard]>=0.30
sqlalchemy>=2.0
pypdf>=5.0
python-docx>=1.1
requests>=2.32
"""

GITIGNORE = """
__pycache__/
*.py[cod]
venv/
.venv/
backend/venv/
.env
.env.*
.streamlit/secrets.toml
*.db
*.sqlite
*.sqlite3
live_jobs_cache.json
.vscode/
.idea/
*.log
"""

DATABASE_PY = """
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./careerai.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base = declarative_base()
"""

MODELS_PY = """
from sqlalchemy import Column, Integer, String, Text
from database import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    external_id = Column(String(200), unique=True, index=True, nullable=True)
    title = Column(String(500), nullable=False)
    company = Column(String(500), nullable=True)
    location = Column(String(500), nullable=True)
    job_type = Column(String(200), nullable=True)
    experience = Column(String(200), nullable=True)
    skills = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    apply_url = Column(Text, nullable=True)
    posted_date = Column(String(100), nullable=True)
    source = Column(String(300), nullable=True)
    about_company = Column(Text, nullable=True)
"""

BACKEND_MAIN_PY = r'''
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
'''

APP_PY = r'''
import io
import json
import os
import re
import http.client
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse

import streamlit as st

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None

try:
    from docx import Document
except Exception:
    Document = None

APP_NAME = "CareerAI-Hub"
BASE_DIR = Path(__file__).resolve().parent
CACHE_FILE = BASE_DIR / "live_jobs_cache.json"
API_HOST = "jobs.indianapi.in"
API_PATH = "/jobs"
DEFAULT_LIMIT = 100

st.set_page_config(page_title=APP_NAME, page_icon="🚀", layout="wide")

st.markdown("""
<style>
.stApp { background: radial-gradient(circle at 10% 0%, rgba(87,92,255,.10), transparent 28%), radial-gradient(circle at 90% 0%, rgba(145,75,255,.09), transparent 25%), #f6f8fc; }
.block-container { max-width: 1450px; padding-top: 1.2rem; }
.hero { border-radius: 24px; padding: 32px; margin-bottom: 24px; color: white; background: linear-gradient(135deg,#11162f,#253b94 48%,#7245cb); box-shadow: 0 20px 55px rgba(25,35,80,.18); }
.hero-title { font-size: 42px; line-height: 1.05; font-weight: 850; }
.hero-subtitle { font-size: 16px; margin-top: 10px; color: rgba(255,255,255,.88); }
.metric-card,.job-card,.company-card { background:white; border:1px solid #e6e9f2; border-radius:18px; box-shadow:0 8px 28px rgba(28,39,72,.055); }
.metric-card { padding:20px; }
.metric-number { font-size:31px; font-weight:850; color:#3145b6; }
.metric-label { color:#707789; font-size:13px; }
.job-card { padding:20px; margin-bottom:15px; }
.job-title { font-size:21px; font-weight:820; color:#161b2c; }
.company-line { color:#626a7c; margin:7px 0 11px; }
.badge { display:inline-block; border-radius:999px; padding:5px 10px; margin:2px 5px 2px 0; background:#eef1ff; color:#3649ad; font-size:12px; font-weight:750; }
.match-high { color:#13824b; font-size:18px; font-weight:850; }
.match-mid { color:#ae7200; font-size:18px; font-weight:850; }
.match-low { color:#b13a3a; font-size:18px; font-weight:850; }
.company-card { padding:18px; min-height:130px; }
.footer { margin-top:35px; padding-top:20px; border-top:1px solid #e5e8ef; text-align:center; color:#8b91a0; font-size:12px; }
div[data-testid="stSidebar"] { background:#12172f; }
div[data-testid="stSidebar"] * { color:#f7f8ff; }
</style>
""", unsafe_allow_html=True)


def html(value):
    st.markdown(value, unsafe_allow_html=True)


def get_api_key():
    try:
        key = str(st.secrets["INDIAN_API_KEY"]).strip()
        if key:
            return key
    except Exception:
        pass
    return os.getenv("INDIAN_API_KEY", "").strip()


def save_cache(jobs):
    CACHE_FILE.write_text(json.dumps({"saved_at": datetime.now(timezone.utc).isoformat(), "jobs": jobs}, indent=2, ensure_ascii=False), encoding="utf-8")


def load_cache():
    if not CACHE_FILE.exists():
        return [], None
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        jobs = data.get("jobs", [])
        return jobs if isinstance(jobs, list) else [], data.get("saved_at")
    except Exception:
        return [], None


def source_from_url(url):
    try:
        host = urlparse(url or "").netloc.lower()
        return host[4:] if host.startswith("www.") else host or "IndianAPI"
    except Exception:
        return "IndianAPI"


def first(raw, *names, default=""):
    for name in names:
        value = raw.get(name)
        if value not in (None, ""):
            return value
    return default


def normalize_job(raw, index=0):
    apply_link = str(first(raw, "apply_link", "apply_url", "url", default=""))
    external_id = first(raw, "id", "job_id", default=f"{index}-{first(raw, 'company', default='company')}-{first(raw, 'title', 'job_title', default='job')}")
    responsibilities = str(first(raw, "role_and_responsibility", "responsibilities", default=""))
    description = str(first(raw, "job_description", "description", default=""))
    return {
        "id": str(external_id),
        "title": str(first(raw, "title", "job_title", default="Job opportunity")),
        "company": str(first(raw, "company", "company_name", default="Company not specified")),
        "location": str(first(raw, "location", default="Location not specified")),
        "job_type": str(first(raw, "job_type", default="Not specified")),
        "experience": str(first(raw, "experience", default="Not specified")),
        "skills": str(first(raw, "education_and_skills", "skills", default="")),
        "description": description + (("\n\nResponsibilities:\n" + responsibilities) if responsibilities else ""),
        "job_description": description,
        "responsibilities": responsibilities,
        "about_company": str(first(raw, "about_company", default="Company information not supplied.")),
        "apply_link": apply_link,
        "posted_date": str(first(raw, "posted_date", "date_posted", default="")),
        "source": source_from_url(apply_link),
        "live": True,
    }


@st.cache_data(ttl=300, show_spinner=False)
def fetch_live_jobs(limit=100):
    key = get_api_key()
    if not key:
        return {"status": "missing_key", "jobs": [], "message": "IndianAPI key is missing."}
    connection = http.client.HTTPSConnection(API_HOST, timeout=30)
    try:
        connection.request("GET", f"{API_PATH}?{urlencode({'limit': str(limit)})}", headers={"x-api-key": key, "Accept": "application/json"})
        response = connection.getresponse()
        body = response.read().decode("utf-8", errors="ignore")
        if response.status != 200:
            return {"status": "api_error", "jobs": [], "message": f"IndianAPI HTTP {response.status}: {body[:500]}"}
        payload = json.loads(body)
        if isinstance(payload, list):
            raw_jobs = payload
        elif isinstance(payload, dict):
            raw_jobs = next((payload[k] for k in ("jobs", "data", "results") if isinstance(payload.get(k), list)), None)
            if raw_jobs is None:
                return {"status": "invalid_response", "jobs": [], "message": "IndianAPI response does not contain a jobs list."}
        else:
            return {"status": "invalid_response", "jobs": [], "message": "Unexpected API response."}
        jobs = [normalize_job(raw, i) for i, raw in enumerate(raw_jobs) if isinstance(raw, dict)]
        if not jobs:
            return {"status": "empty", "jobs": [], "message": "IndianAPI returned zero jobs."}
        save_cache(jobs)
        return {"status": "live", "jobs": jobs, "message": f"Received {len(jobs)} live jobs."}
    except Exception as exc:
        return {"status": "connection_error", "jobs": [], "message": f"Could not connect to IndianAPI: {exc}"}
    finally:
        connection.close()


def get_jobs():
    result = fetch_live_jobs(DEFAULT_LIMIT)
    if result["status"] == "live":
        st.session_state["jobs_mode"] = "live"
        st.session_state["jobs_message"] = result["message"]
        return result["jobs"]
    cached, saved_at = load_cache()
    if cached:
        st.session_state["jobs_mode"] = "cached"
        st.session_state["jobs_message"] = "Live API unavailable. Showing the last fetched real API jobs."
        st.session_state["cached_time"] = saved_at
        return cached
    st.session_state["jobs_mode"] = "unavailable"
    st.session_state["jobs_message"] = result["message"]
    return []


def extract_resume_text(uploaded_file):
    if uploaded_file is None:
        return ""
    name = uploaded_file.name.lower()
    data = uploaded_file.getvalue()
    if name.endswith(".txt"):
        return data.decode("utf-8", errors="ignore")
    if name.endswith(".pdf") and PdfReader:
        try:
            reader = PdfReader(io.BytesIO(data))
            return "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception:
            return ""
    if name.endswith(".docx") and Document:
        try:
            document = Document(io.BytesIO(data))
            return "\n".join(p.text for p in document.paragraphs)
        except Exception:
            return ""
    return ""


KNOWN_SKILLS = [
    "python", "java", "javascript", "typescript", "react", "node", "node.js", "fastapi", "django",
    "sql", "mysql", "postgresql", "mongodb", "machine learning", "deep learning", "artificial intelligence",
    "data science", "pandas", "numpy", "tensorflow", "pytorch", "git", "github", "docker", "aws", "azure",
    "power bi", "excel", "html", "css", "rest api", "c++", "opencv", "nlp", "linux", "spark"
]


def extract_skills(text):
    low = text.lower()
    return sorted({skill for skill in KNOWN_SKILLS if skill in low})


def calculate_match(resume_text, job):
    resume_skills = set(extract_skills(resume_text))
    job_skills = {x.strip().lower() for x in re.split(r",|;|\n", job.get("skills", "")) if x.strip()}
    matched = sorted(resume_skills & job_skills)
    missing = sorted(job_skills - resume_skills)
    skill_score = (len(matched) / len(job_skills) * 100) if job_skills else 0
    job_text = f"{job.get('title','')} {job.get('description','')}".lower()
    common = set(re.findall(r"[a-zA-Z0-9+#.]+", resume_text.lower())) & set(re.findall(r"[a-zA-Z0-9+#.]+", job_text))
    bonus = min(len(common) * 2, 15)
    score = round(min(skill_score * 0.85 + bonus, 100))
    return score, matched, missing


def match_jobs(resume_text, jobs):
    results = []
    for job in jobs:
        score, matched, missing = calculate_match(resume_text, job)
        item = dict(job)
        item.update(match_score=score, matched_skills=matched, missing_skills=missing)
        results.append(item)
    return sorted(results, key=lambda x: x["match_score"], reverse=True)


def filter_jobs(jobs, keyword="", location="All", job_type="All", source="All"):
    keyword = keyword.strip().lower()
    out = []
    for job in jobs:
        searchable = " ".join([job.get("title", ""), job.get("company", ""), job.get("location", ""), job.get("skills", ""), job.get("description", "")]).lower()
        if keyword and keyword not in searchable:
            continue
        if location != "All" and job.get("location") != location:
            continue
        if job_type != "All" and job.get("job_type") != job_type:
            continue
        if source != "All" and job.get("source") != source:
            continue
        out.append(job)
    return out


def render_job(job, show_match=False):
    skills = [x.strip() for x in re.split(r",|;|\n", job.get("skills", "")) if x.strip()][:12]
    badges = "".join(f'<span class="badge">{s}</span>' for s in skills)
    score_html = ""
    if show_match:
        score = job.get("match_score", 0)
        css = "match-high" if score >= 70 else "match-mid" if score >= 45 else "match-low"
        score_html = f'<div class="{css}">AI Match: {score}%</div>'
    html(f"""
    <div class="job-card">
      <div class="job-title">{job.get('title','Job opportunity')}</div>
      <div class="company-line">🏢 {job.get('company','Company not specified')} &nbsp;•&nbsp; 📍 {job.get('location','Location not specified')}</div>
      <span class="badge">{job.get('job_type','Not specified')}</span>
      <span class="badge">{job.get('experience','Not specified')}</span>
      <span class="badge">Source: {job.get('source','IndianAPI')}</span>
      {score_html}
      <div style="margin-top:12px;">{job.get('description','')[:700]}</div>
      <div style="margin-top:10px;">{badges}</div>
    </div>
    """)
    left, right = st.columns([5, 1])
    with left:
        with st.expander("View full job details"):
            st.markdown("### Job description")
            st.write(job.get("job_description", "") or job.get("description", ""))
            st.markdown("### Responsibilities")
            st.write(job.get("responsibilities", "") or "Not provided")
            st.markdown("### Education / Skills")
            st.write(job.get("skills", "") or "Not provided")
            st.markdown("### About company")
            st.write(job.get("about_company", "") or "Not provided")
            if show_match:
                st.markdown("### Resume match")
                st.write("Matched: " + (", ".join(job.get("matched_skills", [])) or "None detected"))
                st.write("Not detected: " + (", ".join(job.get("missing_skills", [])) or "None"))
    with right:
        url = job.get("apply_link", "")
        st.link_button("🚀 Apply", url, use_container_width=True) if url else st.button("No link", disabled=True, use_container_width=True)


def show_header(title_text, subtitle):
    html(f'<div class="hero"><div class="hero-title">{title_text}</div><div class="hero-subtitle">{subtitle}</div></div>')


jobs = get_jobs()
mode = st.session_state.get("jobs_mode", "unavailable")
message = st.session_state.get("jobs_message", "")

with st.sidebar:
    st.markdown("<div style='font-size:29px;font-weight:850;'>🚀 CareerAI-Hub</div><div style='color:#aeb7d1;font-size:13px;margin-bottom:22px;'>AI-powered career discovery</div>", unsafe_allow_html=True)
    page = st.radio("Navigate", ["🏠 Dashboard", "🔎 Find Jobs", "📄 Resume AI", "🏢 Companies", "ℹ️ About"])
    st.divider()
    if st.button("🔄 Refresh Live Jobs", use_container_width=True):
        fetch_live_jobs.clear()
        st.rerun()
    st.divider()
    if mode == "live":
        st.success("🟢 LIVE API DATA")
    elif mode == "cached":
        st.warning("🟡 CACHED REAL API DATA")
    else:
        st.error(message)
    st.caption("Job listings are requested from IndianAPI. No demo jobs are generated.")


if page == "🏠 Dashboard":
    show_header("Find your next opportunity with AI.", "Real job listings, smart filtering and resume matching.")
    if not jobs:
        st.error(message)
    else:
        companies = sorted({j["company"] for j in jobs})
        locations = sorted({j["location"] for j in jobs})
        sources = sorted({j["source"] for j in jobs})
        c1, c2, c3, c4 = st.columns(4)
        for col, number, label in [(c1, len(jobs), "Live jobs"), (c2, len(companies), "Companies"), (c3, len(locations), "Locations"), (c4, len(sources), "Sources")]:
            with col:
                html(f'<div class="metric-card"><div class="metric-number">{number}</div><div class="metric-label">{label}</div></div>')
        st.markdown("## Latest live opportunities")
        for job in jobs[:10]:
            render_job(job)

elif page == "🔎 Find Jobs":
    show_header("Find Jobs", "Search the real IndianAPI job feed.")
    if not jobs:
        st.error(message)
    else:
        locations = ["All"] + sorted({j["location"] for j in jobs})
        job_types = ["All"] + sorted({j["job_type"] for j in jobs})
        sources = ["All"] + sorted({j["source"] for j in jobs})
        keyword = st.text_input("Search jobs", placeholder="Python, AI, Data Analyst, Bengaluru...")
        c1, c2, c3 = st.columns(3)
        with c1: location = st.selectbox("Location", locations)
        with c2: job_type = st.selectbox("Job type", job_types)
        with c3: source = st.selectbox("Source", sources)
        filtered = filter_jobs(jobs, keyword, location, job_type, source)
        st.markdown(f"### {len(filtered)} result(s)")
        for job in filtered:
            render_job(job)

elif page == "📄 Resume AI":
    show_header("AI Resume Matcher", "Compare your resume against real job listings.")
    if not jobs:
        st.error("Live jobs are unavailable.")
    else:
        uploaded = st.file_uploader("Upload your resume", type=["pdf", "docx", "txt"])
        if uploaded:
            resume_text = extract_resume_text(uploaded)
            if not resume_text.strip():
                st.error("Could not extract text from your resume.")
            else:
                skills = extract_skills(resume_text)
                st.success(f"Loaded: {uploaded.name}")
                st.markdown("### Detected skills")
                st.write(" • ".join(s.title() for s in skills) if skills else "No recognized technical skills were detected.")
                if st.button("🤖 Analyze Live Jobs", use_container_width=True):
                    matches = match_jobs(resume_text, jobs)
                    st.success("Analysis completed.")
                    st.markdown("## Best matches")
                    for job in matches[:10]:
                        render_job(job, show_match=True)
                    report = ["CAREERAI-HUB", "LIVE JOB MATCH REPORT", "=" * 50, f"Resume: {uploaded.name}", ""]
                    for i, job in enumerate(matches[:10], 1):
                        report += [f"{i}. {job['title']}", f"Company: {job['company']}", f"Location: {job['location']}", f"Match: {job['match_score']}%", f"Apply: {job['apply_link']}", ""]
                    st.download_button("⬇️ Download Match Report", "\n".join(report), file_name="careerai_match_report.txt", mime="text/plain", use_container_width=True)

elif page == "🏢 Companies":
    show_header("Companies", "Companies represented in the current live job feed.")
    if not jobs:
        st.error(message)
    else:
        companies = {}
        for job in jobs:
            companies.setdefault(job["company"], []).append(job)
        columns = st.columns(3)
        for i, company in enumerate(sorted(companies)):
            with columns[i % 3]:
                items = companies[company]
                html(f'<div class="company-card"><div style="font-size:23px;">🏢</div><div style="font-size:18px;font-weight:800;">{company}</div><div style="color:#7a8190;font-size:13px;margin-top:7px;">{len(items)} live opening(s)</div></div>')
                with st.expander("View openings"):
                    for job in items:
                        st.write(f"**{job['title']}** — {job['location']}")

else:
    show_header("About CareerAI-Hub", "AI-powered career discovery using real job data.")
    st.markdown("### Project")
    st.write("CareerAI-Hub is a final-year AI project connecting a Streamlit frontend and FastAPI backend to the IndianAPI Jobs API. It provides live job search, filtering, company browsing and local resume matching.")
    st.markdown("### Data")
    st.write("No hard-coded demo jobs are created. The app requests job listings from IndianAPI using your API key and may use the last successfully fetched real API data as a local cache when the service is temporarily unavailable.")
    st.markdown("### Technology")
    st.write("Python • Streamlit • FastAPI • SQLAlchemy • SQLite • IndianAPI • PDF/DOCX resume parsing • local resume matching")

html('<div class="footer">CareerAI-Hub • Real IndianAPI Job Data</div>')
'''

README = r"""
# CareerAI-Hub

AI-powered career discovery platform using the IndianAPI Jobs API.

## Features

- Real API job listings
- Job search and filters
- Company browser
- Application links from returned listings
- PDF, DOCX and TXT resume upload
- Local resume skill matching
- FastAPI backend
- SQLite database
- GitHub-ready structure

## Project structure

```text
CareerAI-Hub/
├── setup.py
├── app.py
├── requirements.txt
├── README.md
├── .gitignore
├── start.ps1
├── .streamlit/
│   └── secrets.toml
└── backend/
    ├── main.py
    ├── database.py
    ├── models.py
    └── venv/
```

## API

IndianAPI Jobs API base URL:
`https://jobs.indianapi.in`

Endpoint:
`GET /jobs`

Authentication uses the `x-api-key` request header.

## Run frontend

```powershell
.\backend\venv\Scripts\python.exe -m streamlit run app.py
```

Frontend: `http://localhost:8501`

## Run backend

```powershell
cd backend
..\backend\venv\Scripts\python.exe -m uvicorn main:app --reload
```

Backend: `http://127.0.0.1:8000`

## Security

Your API key is stored in `.streamlit/secrets.toml`, which is excluded by `.gitignore`. Do not commit or publish that file.

## Data note

This project does not generate fake job records. Listings are dependent on the IndianAPI service, your API plan/key and the data returned by the provider.
"""

START_PS1 = r'''
Write-Host ""
Write-Host "============================================"
Write-Host "           CareerAI-Hub"
Write-Host "============================================"
Write-Host ""
& ".\backend\venv\Scripts\python.exe" -m streamlit run app.py
'''


def configure_api_key():
    title("IndianAPI KEY CONFIGURATION")
    STREAMLIT_DIR.mkdir(parents=True, exist_ok=True)
    existing = ""
    if SECRETS_FILE.exists():
        for line in SECRETS_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("INDIAN_API_KEY") and "=" in line:
                existing = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if existing:
        answer = input("An IndianAPI key already exists. Keep it? [Y/n]: ").strip().lower()
        if answer in ("", "y", "yes"):
            success("Existing API key kept.")
            return existing
    key = input("IndianAPI key: ").strip()
    if not key:
        warning("No API key entered. Live jobs will not load until you add one.")
        return ""
    write_file(SECRETS_FILE, f'INDIAN_API_KEY = "{key}"\n')
    success("IndianAPI key saved to .streamlit/secrets.toml")
    return key


def test_indianapi(api_key):
    title("Testing IndianAPI connection")
    if not api_key:
        warning("API test skipped because no key was provided.")
        return False
    connection = http.client.HTTPSConnection(API_HOST, timeout=20)
    try:
        connection.request("GET", f"{API_PATH}?{urlencode({'limit': '3'})}", headers={"x-api-key": api_key, "Accept": "application/json"})
        response = connection.getresponse()
        body = response.read().decode("utf-8", errors="ignore")
        if response.status != 200:
            warning(f"IndianAPI returned HTTP {response.status}: {body[:500]}")
            return False
        payload = json.loads(body)
        if isinstance(payload, list):
            count = len(payload)
        elif isinstance(payload, dict):
            rows = next((payload[k] for k in ("jobs", "data", "results") if isinstance(payload.get(k), list)), [])
            count = len(rows)
        else:
            count = 0
        success(f"IndianAPI connection works. Received {count} record(s) in the test request.")
        return True
    except Exception as exc:
        warning(f"IndianAPI connection test failed: {exc}")
        return False
    finally:
        connection.close()


def create_venv():
    title("1. Creating Python environment")
    BACKEND_DIR.mkdir(parents=True, exist_ok=True)
    if PYTHON_EXE.exists():
        success("Existing virtual environment found.")
        return
    run_command([sys.executable, "-m", "venv", str(VENV_DIR)], cwd=ROOT)
    success("Virtual environment created.")


def install_packages():
    title("2. Installing Python packages")
    run_command([str(PYTHON_EXE), "-m", "pip", "install", "--upgrade", "pip"], cwd=ROOT)
    run_command([str(PYTHON_EXE), "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)], cwd=ROOT)
    success("All packages installed.")


def create_project_files():
    title("3. Creating CareerAI-Hub files")
    write_file(REQUIREMENTS_FILE, REQUIREMENTS)
    write_file(GITIGNORE_FILE, GITIGNORE)
    write_file(README_FILE, README)
    write_file(APP_FILE, APP_PY)
    write_file(BACKEND_DIR / "database.py", DATABASE_PY)
    write_file(BACKEND_DIR / "models.py", MODELS_PY)
    write_file(BACKEND_DIR / "main.py", BACKEND_MAIN_PY)
    write_file(ROOT / "start.ps1", START_PS1)
    success("Project files created.")


def initialize_database():
    title("4. Initializing SQLite database")
    run_command([
        str(PYTHON_EXE), "-c",
        "from database import Base, engine; Base.metadata.create_all(bind=engine); print('Database initialized successfully.')",
    ], cwd=BACKEND_DIR)
    success("SQLite database ready.")


def syntax_check():
    title("5. Checking generated Python files")
    for file in [APP_FILE, BACKEND_DIR / "main.py", BACKEND_DIR / "database.py", BACKEND_DIR / "models.py"]:
        run_command([str(PYTHON_EXE), "-m", "py_compile", str(file)], cwd=ROOT)
        success(f"Syntax OK: {file.name}")


def main():
    title("CAREERAI-HUB COMPLETE SETUP")
    print(f"Project location: {ROOT}")
    print("Real IndianAPI job data will be used; no demo jobs are inserted.")
    print()
    try:
        BACKEND_DIR.mkdir(parents=True, exist_ok=True)
        STREAMLIT_DIR.mkdir(parents=True, exist_ok=True)
        api_key = configure_api_key()
        create_project_files()
        create_venv()
        install_packages()
        initialize_database()
        syntax_check()
        api_ok = test_indianapi(api_key)
        title("SETUP COMPLETE")
        success("CareerAI-Hub has been created.")
        print("Frontend: http://localhost:8501")
        print("Backend:  http://127.0.0.1:8000")
        if api_ok:
            success("REAL IndianAPI connection verified.")
        else:
            warning("IndianAPI could not be verified. The project is still created.")
        print()
        print(r"Start frontend: .\backend\venv\Scripts\python.exe -m streamlit run app.py")
        print(r"Or run:        .\start.ps1")
    except KeyboardInterrupt:
        warning("Setup cancelled by user.")
    except Exception as exc:
        error(f"SETUP FAILED: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()


