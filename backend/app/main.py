"""FastAPI application entry point."""
from contextlib import asynccontextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.routes.health import router as health_router
from app.api.routes.auth import router as auth_router
from app.api.routes.proctor import router as proctor_router
from app.api.routes.complaints import router as complaints_router
from app.api.routes.workflow import router as workflow_router
from app.services.scheduler import run_priority_maintenance


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and stop periodic AI retry and priority reassessment jobs."""
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        run_priority_maintenance,
        "interval",
        minutes=max(1, settings.reassess_interval_minutes),
        id="priority-and-ai-reassessment",
        replace_existing=True,
    )
    scheduler.start()
    app.state.scheduler = scheduler
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)

app = FastAPI(
    title="AI-Based College Complaint Management System",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(proctor_router)
app.include_router(complaints_router)
app.include_router(workflow_router)
