# JobTrack Pro — Advanced Python Project Review & Complete Workflow Guide

This guide connects every Advanced Python concept (**Logging**, **Decorators**, **Pydantic v2**, **REST API Design**, and **FastAPI**) directly to the live implementation inside **JobTrack Pro**.

---

## 1. Complete End-to-End Request Workflow

When a user interacts with the dashboard (React SPA) or Swagger UI (`/docs`), every request follows a structured **7-stage pipeline**:

```text
1. Client (React SPA / Swagger UI / curl)
       │  HTTP JSON Request (e.g. POST /api/applications)
       ▼
2. FastAPI ASGI Server & Observability Middleware (`server.py`)
       │  - Assigns unique `request_id` in `ContextVar` (`request_id_ctx`)
       │  - Starts `time.perf_counter()` timer
       │  - Sets `X-Request-ID`, `X-Process-Time-Ms`, and `Cache-Control` headers
       ▼
3. Modular APIRouter (`src/api/routers/applications.py`)
       │  - Routes `/api/applications` to `create_application(...)`
       ▼
4. Pydantic v2 Request Validation (`src/models/schemas.py`)
       │  - Validates `ApplicationCreateRequest` via `Field`, `@field_validator`, `@model_validator`
       │  - Invalid inputs trigger `@app.exception_handler(RequestValidationError)` -> HTTP 422
       ▼
5. FastAPI Dependency Injection (`src/api/dependencies.py`)
       │  - `Depends(get_app_service)` reloads state & injects `ApplicationService`
       ▼
6. Decorated Domain Service & Storage (`src/services/`, `src/storage/`, `src/utils/decorators.py`)
       │  - `@audit_action("CREATE_APPLICATION")` records success/failure + target ID
       │  - `@measure_time(...)` benchmarks execution latency
       │  - `@retry_on_error(...)` wraps `JSONStorage._atomic_write()` (`os.replace`)
       │  - Structured logs flow to Console, `logs/jobtrack.log`, and `MemoryLogHandler`
       ▼
7. Pydantic Response Serialization + BackgroundTasks (`server.py`, `src/api/routers/`)
       │  - `response_model=ApplicationMutationResponse` serializes output + `@computed_field` (`salary_display`)
       │  - `BackgroundTasks` logs async audit event after returning HTTP 201 Created
```

---

## 2. How Each Advanced Python Concept Is Implemented

### A. Logging (`src/utils/logger.py`)
* **Hierarchical Loggers:** Rooted at `"jobtrack"` (`jobtrack.api.server`, `jobtrack.service.application`, `jobtrack.storage.json`, `jobtrack.audit`, `jobtrack.perf.*`).
* **Request Correlation via `ContextVar` + `logging.Filter`:**
  * `request_id_ctx` stores the current HTTP `request_id` safely across async tasks.
  * `RequestContextFilter.filter()` injects `record.request_id` into **every** log entry — even deep inside `JSONStorage` or `ApplicationService` — without passing `request_id` manually as a parameter.
* **Three Output Handlers:**
  1. `StreamHandler`: Clean developer console logs.
  2. `RotatingFileHandler`: Writes detailed logs to `logs/jobtrack.log` (1 MB max, 3 backups), with automatic `/tmp/jobtrack_logs` fallback on serverless/read-only environments like Vercel.
  3. `MemoryLogHandler`: Thread-safe `collections.deque(maxlen=250)` ring buffer exposed at `GET /api/logs` for live inspection during project reviews.

### B. Decorators (`src/utils/decorators.py`)
All decorators preserve wrapped function signatures and docstrings using `@functools.wraps(func)` and include parameterized decorator factories (3-level closures):
1. **`@log_execution(level, include_args)`** — Logs entry, truncated arguments, completion, or caught exception. Applied to `JSONStorage.save_applications` and `ApplicationService.search_applications`.
2. **`@measure_time(slow_threshold_ms)`** — Benchmarks latency using `time.perf_counter()` inside a `try ... finally` block; emits `WARNING` if above threshold, `DEBUG` otherwise. Applied across services, storage, and CSV exports.
3. **`@retry_on_error(max_attempts, delay_seconds, backoff, exceptions)`** — Exponential-backoff retry logic protecting `JSONStorage._atomic_write` from transient filesystem locks.
4. **`@audit_action(action_name)`** — Uses `inspect.signature` (`sig.bind_partial`) to extract the affected record ID (`application_id` / `interview_id`) and logs `AUDIT | action=... | target=... | status=SUCCESS/FAILED`.
5. **`@require_non_empty_id(*param_names)`** — Uses `inspect.signature` (`sig.bind`) to validate and strip ID arguments before a method runs, raising `ValidationError` early on blank IDs.

### C. Pydantic v2 (`src/models/schemas.py`)
* **`ConfigDict`**: Enforces `str_strip_whitespace=True` and embeds OpenAPI `json_schema_extra` examples in Swagger UI.
* **`Field` Constraints**: Length bounds (`min_length`, `max_length`) and numeric bounds (`ge=1, le=90` on `reminder_window_days`).
* **`@field_validator(..., mode="before" / "after")`**:
  * Normalizes `job_url` and `meeting_link` (auto-adds `https://`, maps blanks to `None`).
  * Parses numeric/string salaries cleanly and rejects negatives.
  * Validates ISO dates (`YYYY-MM-DD`) and 24-hour times (`HH:MM`).
  * Coerces case-insensitive enums (`ApplicationStatus`, `InterviewStatus`, `InterviewOutcome`).
* **`@model_validator(mode="after")`**: Cross-field invariant ensuring `min_salary <= max_salary` when both are provided.
* **`@computed_field`**: Automatically derives `salary_display` (e.g. `"$90,000 - $120,000"`) on `ApplicationResponse` serialization.
* **Response Contracts (`response_model=...`)**: Every API endpoint defines explicit Pydantic response models (`DashboardResponse`, `ApplicationResponse`, `AnalyticsResponse`, `LogsResponse`, etc.).

### D. RESTful API Architecture (`src/api/` & `server.py`)
* Proper **HTTP Verbs & Semantics**: `GET` (read/query), `POST` (create/action), `PUT` (update), `DELETE` (idempotent deletion).
* **Meaningful Status Codes**: `200 OK`, `201 Created`, `400 Bad Request` (domain rule), `404 Not Found` (missing ID), `422 Unprocessable Entity` (Pydantic schema error), `500 Internal Server Error` (storage/unexpected error).
* **Query & Path Parameters**: Filtering (`?search=&status=&job_type=`), log inspection (`?limit=50&level=INFO`), and path IDs (`/api/applications/{app_id}`).
* **Observability Headers**: `X-Request-ID`, `X-Process-Time-Ms`, and `Cache-Control: no-cache, no-store, must-revalidate`.
* **Interactive OpenAPI Docs**: Automatically generated at `/docs` (Swagger UI) and `/redoc` (ReDoc).

### E. FastAPI Framework Features (`server.py`, `src/api/dependencies.py`, `src/api/routers/`)
1. **Modular `APIRouter` Splitting**: Routes grouped cleanly in `system.py`, `dashboard.py`, `applications.py`, `interviews.py`, `analytics.py`, and `settings.py`.
2. **Dependency Injection (`Depends`)**: `ServiceRegistry` + `Annotated[..., Depends(...)]` aliases (`AppServiceDep`, `InterviewServiceDep`, `StorageDep`) + class dependency `ApplicationQueryParams`.
3. **Lifespan Manager (`@asynccontextmanager`)**: Replaces deprecated startup/shutdown events to log boot metrics and clean shutdown.
4. **Custom Middleware (`@app.middleware("http")`)**: Correlates logs via `ContextVar` and tracks end-to-end request latency.
5. **Global Exception Handlers (`@app.exception_handler`)**: Translates `RecordNotFoundError`, `ValidationError`, `StorageError`, and `RequestValidationError` into uniform `APIErrorResponse` payloads without try/except repetition in route handlers.
6. **`BackgroundTasks`**: Offloads mutation audit logging and optional CSV disk archival so HTTP responses return immediately.

---

## 3. Quick Live Demo Commands for Project Review

1. **Start the FastAPI Server:**
   ```powershell
   python server.py
   ```
2. **Explore OpenAPI / Swagger UI:** Open `http://localhost:8000/docs`
3. **Inspect Live Structured Logs:** Open `http://localhost:8000/api/logs`
4. **Trigger Pydantic Cross-Field Validation (`422`):**
   Send `POST /api/applications` with `min_salary: 200000` and `max_salary: 100000` -> returns structured `PYDANTIC_VALIDATION_ERROR`.
5. **Trigger Global `404` Exception Handler:**
   Request `GET /api/applications/APP-INVALID` -> returns `RECORD_NOT_FOUND` JSON with matching `request_id`.
