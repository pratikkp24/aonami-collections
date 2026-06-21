"""FastAPI application (§9). Consistent error envelope, CORS for the Vite dev server, OpenAPI."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import accounts, analytics, lenders, metrics, sim
from app.comms.router import router as comms_router
from app.compliance.router import router as compliance_router
from app.connectors.router import router as connectors_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.ml.router import router as ml_router

configure_logging()

app = FastAPI(title=settings.api_title, version=settings.api_version)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StarletteHTTPException)
async def http_exc_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.status_code, "message": exc.detail}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exc_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": 422,
                "message": "validation error",
                "detail": jsonable_encoder(exc.errors()),
            }
        },
    )


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "provider_mode": settings.provider_mode}


app.include_router(lenders.router)
app.include_router(accounts.router)
app.include_router(metrics.router)
app.include_router(analytics.router)
app.include_router(sim.router)
app.include_router(compliance_router)
app.include_router(connectors_router)
app.include_router(ml_router)
app.include_router(comms_router)
