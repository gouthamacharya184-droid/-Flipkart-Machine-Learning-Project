"""FastAPI application entrypoint for the Flipkart CSAT Intelligence Platform."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import init_db
from app.routers import analytics, cleaning, datasets, eda, health, insights, models, reports
from app.services.gdrive_service import ensure_default_dataset_async


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("flipkart_csat")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_storage_dirs()
    init_db()
    logger.info("Initialized database and storage directories at %s", settings.storage_root)
    if (
        not os.environ.get("VERCEL")
        and settings.AUTO_INITIALIZE_DEFAULT_DATASET
        and settings.DEFAULT_DATASET_SOURCE == "google_drive"
    ):
        ensure_default_dataset_async(force_refresh=False)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Machine Learning and Generative AI Powered Customer Experience Intelligence API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class DatasetNotFoundError(Exception):
    """Structured 404 carrying active_dataset_id for one-step client recovery."""

    def __init__(self, dataset_id: str, active_dataset_id: str | None = None):
        self.dataset_id = dataset_id
        self.active_dataset_id = active_dataset_id
        super().__init__(f"Dataset '{dataset_id}' not found.")


@app.exception_handler(DatasetNotFoundError)
async def dataset_not_found_handler(_request: Request, exc: DatasetNotFoundError):
    return JSONResponse(
        status_code=404,
        content={
            "detail": f"Dataset '{exc.dataset_id}' not found.",
            "code": "DATASET_NOT_FOUND",
            "active_dataset_id": exc.active_dataset_id,
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server exception")
    return JSONResponse(status_code=500, content={"detail": "Internal server error occurred."})


app.include_router(health.router)
app.include_router(datasets.router)
app.include_router(eda.router)
app.include_router(cleaning.router)
app.include_router(analytics.router)
app.include_router(analytics.fast_router)
app.include_router(models.router)
app.include_router(insights.router)
app.include_router(reports.router)
