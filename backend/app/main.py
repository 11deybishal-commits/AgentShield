import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers import (
    agents,
    analytics,
    approvals,
    auth,
    evaluations,
    executions,
    security,
)
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.database.seed import seed_database
from app.database.session import Base, SessionLocal, engine
import app.models  # noqa: F401

settings = get_settings()
setup_logging(settings.log_level)
logger = logging.getLogger("agentshield")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
        logger.info(
            "AgentShield initialized (env=%s, runtime_mode=%s, model=%s)",
            settings.app_env,
            settings.runtime_mode,
            settings.gemini_model,
        )
    finally:
        db.close()
    yield


app = FastAPI(
    title="AgentShield Control Plane",
    description="AI Agent Security, Governance, Evaluation & Performance Optimization Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def safe_global_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled application error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Consult server logs for redacted diagnostics."},
    )


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "agentshield-backend",
        "runtime_mode": settings.runtime_mode,
        "model": settings.gemini_model,
    }


app.include_router(auth.router)
app.include_router(agents.router)
app.include_router(executions.router)
app.include_router(approvals.router)
app.include_router(security.router)
app.include_router(evaluations.router)
app.include_router(analytics.router)
