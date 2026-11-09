"""Application entry point.  Run with:  uvicorn app.main:app"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import __version__, config
from .admin_api import router as admin_router
from .api import router
from .auth_api import router as auth_router
from .db import initialize_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()  # create tables on first start
    yield


app = FastAPI(
    title="MediCare Pro API",
    version=__version__,
    description="Healthcare-management API with role-based access, audit logging and explainable clinical-risk support.",
    lifespan=lifespan,
    # interactive docs are handy in development but are not exposed in production
    docs_url=None if config.IS_PRODUCTION else "/docs",
    redoc_url=None,
    openapi_url=None if config.IS_PRODUCTION else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"  # never cache patient data in browsers/proxies
    if config.IS_PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(router)


@app.get("/", include_in_schema=False)
def root():
    return {"service": "MediCare Pro API", "version": __version__, "health": "/api/health"}
