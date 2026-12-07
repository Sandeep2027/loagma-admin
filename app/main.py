"""Main FastAPI application entry point."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routes import router as api_router
from app.database.database import SessionLocal, get_db, init_db
from app.models.models import Job, JobType, Tag

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads")).resolve()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db()
    with SessionLocal() as db:
        seed_initial_data(db)
    yield


def seed_initial_data(db: Session):
    """Seed initial jobs and tags if empty."""
    if db.query(Job).count() == 0:
        jobs = [
            Job(
                title="Founding Engineer",
                department="Engineering",
                job_type=JobType.SOFTWARE,
                description="We're looking for a founding engineer to help build our core product from the ground up.",
                requirements="5+ years experience, Python/Go, distributed systems, startup experience preferred",
                is_active=True,
            ),
            Job(
                title="Senior Sales Lead",
                department="Sales",
                job_type=JobType.SALES,
                description="Drive enterprise sales for our B2B SaaS product.",
                requirements="3+ years B2B sales, SaaS experience, proven track record",
                is_active=True,
            ),
            Job(
                title="Product Designer",
                department="Design",
                job_type=JobType.DESIGN,
                description="Design intuitive user experiences for our developer tools.",
                requirements="4+ years product design, Figma proficiency, portfolio required",
                is_active=True,
            ),
        ]
        db.add_all(jobs)
        db.commit()

    if db.query(Tag).count() == 0:
        tags = [
            Tag(name="Strong Candidate", color="#10B981", description="Excellent fit for role"),
            Tag(name="Referral", color="#8B5CF6", description="Referred by team member"),
            Tag(name="Visa Required", color="#F59E0B", description="Requires visa sponsorship"),
            Tag(name="Remote", color="#06B6D4", description="Prefers remote work"),
            Tag(name="Senior", color="#EF4444", description="Senior level experience"),
            Tag(name="Follow Up", color="#F97316", description="Needs follow-up action"),
        ]
        db.add_all(tags)
        db.commit()


app = FastAPI(
    title="Loagma Admin - Job Applications",
    description="Admin system for managing job applications",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files and templates
Path("app/static").mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# Include API routes
app.include_router(api_router, prefix="/api")


# ============ Web Routes ============

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request, "active_nav": "dashboard"})


@app.get("/applications", response_class=HTMLResponse)
async def applications_page(request: Request):
    return templates.TemplateResponse("applications.html", {"request": request, "active_nav": "applications"})


@app.get("/board", response_class=HTMLResponse)
async def board_page(request: Request):
    return templates.TemplateResponse("board.html", {"request": request, "active_nav": "board"})


@app.get("/applications/{app_id}", response_class=HTMLResponse)
async def application_detail_page(request: Request, app_id: int):
    return templates.TemplateResponse(
        "application_detail.html",
        {"request": request, "app_id": app_id, "active_nav": "applications"},
    )


@app.get("/jobs", response_class=HTMLResponse)
async def jobs_page(request: Request):
    return templates.TemplateResponse("jobs.html", {"request": request, "active_nav": "jobs"})


@app.get("/tags", response_class=HTMLResponse)
async def tags_page(request: Request):
    return templates.TemplateResponse("tags.html", {"request": request, "active_nav": "tags"})


@app.get("/interviews", response_class=HTMLResponse)
async def interviews_page(request: Request):
    return templates.TemplateResponse("interviews.html", {"request": request, "active_nav": "interviews"})


@app.get("/emails", response_class=HTMLResponse)
async def emails_page(request: Request):
    return templates.TemplateResponse("emails.html", {"request": request, "active_nav": "interviews"})


@app.get("/apply", response_class=HTMLResponse)
async def public_apply_page(request: Request):
    return templates.TemplateResponse("apply.html", {"request": request, "active_nav": "apply"})


@app.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """Health check with database connectivity ping."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unreachable: {exc}") from exc


if __name__ == "__main__":
    import uvicorn
import utils.transport
import utils.session
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
