"""JobTrack Pro — FastAPI Backend Server & RESTful API Gateway.

Orchestrates the JobTrack Pro web platform using modern FastAPI & Python patterns:
- JWT Authentication & Authorization (`src/core/security.py`, `src/services/auth_service.py`)
- SQLite + SQLAlchemy 2.0 Persistence (`src/storage/database.py`, `src/storage/sqlite_storage.py`)
- Lifespan Event Manager (`@asynccontextmanager`): Database initialization & shutdown logging.
- HTTP Observability Middleware: Correlation IDs (`ContextVar`), latency headers, & request logs.
- Global Exception Handlers (`@app.exception_handler`): Consistent REST error contracts.
- Modular `APIRouter` Architecture: Auth, System, Dashboard, Applications, Interviews,
  Analytics/Exports, and Settings routers.
- Dependency Injection (`Depends`): JWT user resolution, DB sessions, & user-scoped services.
"""

from contextlib import asynccontextmanager
from pathlib import Path
import sys
import time
import uuid

# Ensure JobTrack root and 'src' package are importable regardless of launch folder
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import make_url

from src.api.routers import analytics, applications, auth, dashboard, interviews, settings, system
from src.core.config import get_database_url
from src.services.application_service import RecordNotFoundError
from src.services.auth_service import DuplicateEmailError, InvalidCredentialsError
from src.storage.database import init_db
from src.storage.json_storage import StorageError
from src.storage.sqlite_storage import UnauthorizedAccessError
from src.utils.logger import configure_logging, get_active_log_file, get_logger, request_id_ctx
from src.utils.validators import ValidationError

configure_logging()
logger = get_logger("api.server")


OPENAPI_TAGS = [
    {"name": "Authentication", "description": "User registration, JWT login, profile lookup, and logout."},
    {"name": "System", "description": "Health checks, enum metadata, and live structured log inspection."},
    {"name": "Dashboard", "description": "User-scoped KPIs, stage distributions, and urgent reminders."},
    {"name": "Applications", "description": "User-owned CRUD, keyword search, and multi-criteria filtering."},
    {"name": "Interviews", "description": "Round scheduling, updates, outcomes, and cancellations."},
    {"name": "Reminders", "description": "Today's schedule, upcoming rounds, and overdue deadlines."},
    {"name": "Analytics", "description": "User-specific funnel conversion ratios and breakdown metrics."},
    {"name": "Exports", "description": "Spreadsheet-safe CSV streaming with formula injection defense."},
    {"name": "Settings", "description": "Candidate preferences and reminder lookahead configuration."},
    {"name": "Demo", "description": "Sample dataset seeding for the authenticated user."},
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """FastAPI lifespan context manager executed on startup and shutdown."""
    init_db()
    masked_db = make_url(get_database_url()).render_as_string(hide_password=True)
    logger.info(
        "JobTrack Pro API starting | database=%s | log_file=%s",
        masked_db,
        get_active_log_file() or "memory-only",
    )
    yield
    logger.info("JobTrack Pro API shutting down cleanly.")


app = FastAPI(
    title="JobTrack Pro API",
    description=(
        "Production-grade RESTful API for JobTrack Pro — Personal Job Application "
        "& Interview Pipeline Manager with JWT Authentication, User Isolation, SQLite ORM, and Pydantic v2."
    ),
    version="2.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_tags=OPENAPI_TAGS,
    lifespan=lifespan,
)

# ------------------------------------------------------------------------------
# 1. Middleware Stack (CORS + Request Correlation & Latency Observability)
# ------------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_observability_middleware(request: Request, call_next):
    """Attach correlation ID, measure HTTP latency, log request outcome, and set headers."""
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    token = request_id_ctx.set(req_id)
    start = time.perf_counter()

    try:
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"

        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
            logger.info(
                "%s %s -> %d (%.2f ms)",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
            )
        return response
    except Exception:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        logger.error(
            "Unhandled error during %s %s (%.2f ms)",
            request.method,
            request.url.path,
            elapsed_ms,
            exc_info=True,
        )
        raise
    finally:
        request_id_ctx.reset(token)


# ------------------------------------------------------------------------------
# 2. Global Exception Handlers (Consistent REST Error Contracts)
# ------------------------------------------------------------------------------


def _error_response(status_code: int, error_code: str, detail: str, headers=None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "success": False,
            "error_code": error_code,
            "detail": detail,
            "request_id": request_id_ctx.get("-"),
        },
    )


@app.exception_handler(DuplicateEmailError)
async def handle_duplicate_email(_request: Request, exc: DuplicateEmailError):
    logger.warning("409 DuplicateEmailError: %s", exc)
    return _error_response(409, "DUPLICATE_EMAIL", str(exc))


@app.exception_handler(InvalidCredentialsError)
async def handle_invalid_credentials(_request: Request, exc: InvalidCredentialsError):
    logger.warning("401 InvalidCredentialsError: %s", exc)
    return _error_response(
        401,
        "INVALID_CREDENTIALS",
        str(exc),
        headers={"WWW-Authenticate": "Bearer"},
    )


@app.exception_handler(UnauthorizedAccessError)
async def handle_unauthorized_access(_request: Request, exc: UnauthorizedAccessError):
    logger.warning("403 UnauthorizedAccessError: %s", exc)
    return _error_response(403, "FORBIDDEN", str(exc))


@app.exception_handler(RecordNotFoundError)
async def handle_not_found(_request: Request, exc: RecordNotFoundError):
    logger.warning("404 RecordNotFoundError: %s", exc)
    return _error_response(404, "RECORD_NOT_FOUND", str(exc))


@app.exception_handler(ValidationError)
async def handle_domain_validation(_request: Request, exc: ValidationError):
    logger.warning("400 ValidationError: %s", exc)
    return _error_response(400, "VALIDATION_ERROR", str(exc))


@app.exception_handler(StorageError)
async def handle_storage_error(_request: Request, exc: StorageError):
    logger.error("500 StorageError: %s", exc)
    return _error_response(500, "STORAGE_ERROR", str(exc))


@app.exception_handler(RequestValidationError)
async def handle_pydantic_validation(_request: Request, exc: RequestValidationError):
    """Format Pydantic v2 validation errors with both readable `detail` and structured `errors`."""
    messages = []
    for err in exc.errors():
        loc = " -> ".join(str(part) for part in err.get("loc", []) if part != "body")
        msg = err.get("msg", "Invalid input")
        messages.append(f"{loc}: {msg}" if loc else msg)
    summary = "; ".join(messages) or "Request payload validation failed."
    logger.warning("422 RequestValidationError: %s", summary)
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error_code": "PYDANTIC_VALIDATION_ERROR",
            "detail": summary,
            "errors": jsonable_encoder(exc.errors()),
            "request_id": request_id_ctx.get("-"),
        },
    )


# ------------------------------------------------------------------------------
# 3. Modular APIRouter Registration (/api/* + root aliases)
# ------------------------------------------------------------------------------

_ROUTERS = [
    auth.router,
    system.router,
    dashboard.router,
    applications.router,
    interviews.router,
    analytics.router,
    settings.router,
]

for router in _ROUTERS:
    app.include_router(router, prefix="/api")
    app.include_router(router, include_in_schema=False)


# ------------------------------------------------------------------------------
# 4. Static Assets & Single Page Application (SPA) Serving
# ------------------------------------------------------------------------------

FRONTEND_DIR = PROJECT_ROOT / "frontend"
if not FRONTEND_DIR.exists() and (PROJECT_ROOT.parent / "frontend").exists():
    FRONTEND_DIR = PROJECT_ROOT.parent / "frontend"

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def serve_frontend_index():
    """Serve the interactive single-page dashboard."""
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return HTMLResponse("<h1>JobTrack Pro Dashboard</h1>")


@app.get("/styles.css", include_in_schema=False)
def serve_styles():
    css_file = FRONTEND_DIR / "styles.css"
    if css_file.exists():
        return FileResponse(css_file, media_type="text/css")
    raise HTTPException(status_code=404)


@app.get("/app.jsx", include_in_schema=False)
def serve_app_jsx():
    jsx_file = FRONTEND_DIR / "app.jsx"
    if jsx_file.exists():
        return FileResponse(jsx_file, media_type="application/javascript")
    raise HTTPException(status_code=404)


if __name__ == "__main__":
    import uvicorn

    print("=" * 72)
    print("  JobTrack Pro — Web Dashboard & FastAPI Backend Starting")
    print("  Dashboard UI        : http://localhost:8000")
    print("  Interactive API Docs: http://localhost:8000/docs")
    print("  Live Logs Endpoint  : http://localhost:8000/api/logs")
    print("=" * 72)
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
