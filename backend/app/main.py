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
