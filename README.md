# JobTrack Pro — Full-Stack Job Application & Interview Pipeline Manager

A production-ready full-stack job application tracker featuring a **responsive React 18 + Tailwind CSS dashboard** with **JWT Authentication**, connected to a **FastAPI REST API** backed by **SQLite + SQLAlchemy 2.0** (with an isolated **Pytest** test suite), alongside the zero-dependency **Python CLI**.

---

## Quick Start (Web Dashboard & FastAPI Backend)

### 1. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and set a strong secret key (never commit `.env` to Git):
```powershell
Copy-Item .env.example .env
# Optional: generate a CSPRNG secret key
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Environment variables supported:
- `JWT_SECRET_KEY`: Cryptographic secret used to sign JWT access tokens (`HS256`).
- `JWT_ALGORITHM`: Signing algorithm (default: `HS256`).
- `ACCESS_TOKEN_EXPIRE_MINUTES`: Token expiration lifetime in minutes (default: `60`).
- `DATABASE_URL`: SQLAlchemy connection string (default: `sqlite:///./data/jobtrack.db`).

### 3. Start the Backend & Web Dashboard
```powershell
python server.py
```
Open in your browser:
- **Web Dashboard & Auth UI:** `http://localhost:8000`
- **FastAPI Interactive Swagger Docs:** `http://localhost:8000/docs`
- **ReDoc API Reference:** `http://localhost:8000/redoc`

*(To run the offline Python Standard Library CLI instead, execute `python main.py`.)*

---

## User Authentication & Multi-User Isolation

### Authentication Features
1. **User Registration (`POST /api/auth/register`):**
   - Validates `full_name`, unique `email`, `password` (6–72 characters), and `confirm_password` via Pydantic v2 (`EmailStr` + `@model_validator`).
   - Prevents duplicate email registrations (case-insensitive check returning HTTP `409 Conflict`).
   - Hashes passwords with **bcrypt** (`bcrypt.gensalt(rounds=12)`) before persisting to SQLite — plain-text passwords are never stored or returned.
2. **User Login (`POST /api/auth/login`):**
   - Verifies email + bcrypt password hash and rejects invalid credentials with HTTP `401 Unauthorized`.
   - Issues a signed **JWT access token** containing `sub` (user ID), `email`, `name`, `iat`, and `exp`.
3. **JWT Authorization & Protected Routes:**
   - All application, interview, reminder, analytics, dashboard, settings, CSV export, and log routes require `Authorization: Bearer <token>` validated by FastAPI's `get_current_user` dependency.
   - Missing, malformed, tampered, or expired tokens are rejected with HTTP `401 Unauthorized`.
4. **Strict Per-User Data Isolation:**
   - Every job application, interview round, and settings record is owned by `user_id` (`ForeignKey("users.id")`).
   - User A can only view, update, delete, export, and compute dashboard metrics over User A's records. Attempting to read, modify, delete, or schedule interviews on another user's application returns HTTP `403 Forbidden`.
5. **Frontend Auth Flow (`frontend/app.jsx`):**
   - `AuthProvider` (`AuthContext`) manages JWT tokens in `localStorage`, validates persisted sessions via `GET /api/auth/me` on startup, and automatically redirects on HTTP `401`.
   - `ProtectedRoute` restricts dashboard access to authenticated users and routes unauthenticated visitors to `LoginPage` (`#/login`) or `RegisterPage` (`#/register`).
   - **Logout (`POST /api/auth/logout`)** clears local session credentials and redirects cleanly to the Login screen.

---

## REST API Endpoints

### Public Endpoints
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health check and database readiness |
| `GET` | `/api/meta` | Standard enums (statuses, job types, interview rounds/modes) |
| `POST` | `/api/auth/register` | Register a new candidate account (HTTP `201`) |
| `POST` | `/api/auth/login` | Authenticate credentials and receive a JWT access token |
| `POST` | `/api/auth/logout` | Confirm logout and clear client session |

### Protected Endpoints (`Authorization: Bearer <token>`)
| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/auth/me` | Retrieve current authenticated user profile |
| `GET` | `/api/dashboard` | User-scoped KPIs, distributions, alerts, and recent applications |
| `GET` | `/api/applications` | List, search, and filter logged-in user's applications |
| `POST` | `/api/applications` | Create a new user-owned job application (HTTP `201`) |
| `GET` | `/api/applications/{app_id}` | Get owned application details (`403` if owned by another user) |
| `PUT` | `/api/applications/{app_id}` | Update owned application (`403` if owned by another user) |
| `DELETE` | `/api/applications/{app_id}` | Delete owned application (`403` if owned by another user) |
| `GET` | `/api/interviews` | List logged-in user's scheduled and completed interviews |
| `POST` | `/api/interviews` | Schedule interview round for an owned application |
| `PUT` | `/api/interviews/{app_id}/{interview_id}` | Update owned interview round |
| `POST` | `/api/interviews/{app_id}/{interview_id}/outcome` | Record Passed/Failed/Pending interview outcome |
| `POST` | `/api/interviews/{app_id}/{interview_id}/cancel` | Cancel an interview round |
| `GET` | `/api/reminders` | Today's interviews, upcoming rounds, and deadline alerts |
| `GET` | `/api/analytics` | User-specific conversion funnel analytics |
| `GET` | `/api/export/{type}` | Stream spreadsheet-safe CSV (`applications`, `interviews`, `analytics`) |
| `GET` / `PUT` | `/api/settings` | Read or update per-user preferences |
| `POST` | `/api/seed` | Populate sample demo records for the logged-in user |
| `GET` | `/api/logs` | Inspect recent structured server logs |

---

## Automated Testing with Pytest

### Installation
```powershell
pip install pytest httpx pytest-cov
```

### Running the Test Suite
```powershell
# Run all tests
pytest

# Run with verbose test output and code coverage report
pytest --cov=src --cov=server --cov-report=term-missing
```

### Test Database Isolation (`tests/conftest.py`)
- Tests **never** touch the production database (`data/jobtrack.db` or `data/applications.json`).
- Each test initializes a clean temporary SQLite database (`tmp_path / "test_jobtrack.db"`), overrides FastAPI's `get_db` dependency via `app.dependency_overrides[get_db]`, and drops all tables after test completion.

### Test Coverage Breakdown
- **`tests/test_auth.py`:** Registration success & bcrypt verification, duplicate email `409`, invalid Pydantic inputs `422`, login success, wrong password `401`, unregistered email `401`, JWT claims verification, protected routes without token (`401`), valid token (`200`), invalid/expired tokens (`401`), and logout.
- **`tests/test_applications.py`:** Create/Read/Update/Delete job applications, user-scoped list filtering, `403 Forbidden` enforcement preventing access, modification, deletion, and interview creation on another user's records.
- **`tests/test_dashboard.py`:** Total application counts, status distributions, strict per-user dashboard statistics isolation, and user-isolated CSV exports.

Latest test run summary: **33 passed** across `tests/test_auth.py`, `tests/test_applications.py`, and `tests/test_dashboard.py` (**61%** overall backend coverage, with **100%** on `src/services/auth_service.py`, `src/api/routers/auth.py`, and `src/api/routers/dashboard.py`, and **98%** on `src/api/dependencies.py`).

---

## Project Structure

```text
JobTrack/
├── main.py                      # Zero-dependency interactive Terminal CLI
├── server.py                    # FastAPI app entrypoint, middleware, lifespan, exception handlers
├── requirements.txt             # Python dependencies (FastAPI, SQLAlchemy, PyJWT, bcrypt, Pytest)
├── pytest.ini                   # Pytest configuration
├── .env.example                 # Environment variable template (secrets excluded from Git)
├── vercel.json                  # Vercel deployment configuration
├── api/                         # Vercel serverless ASGI entrypoints
│   ├── index.py
│   └── [[...path]].py
├── frontend/                    # React 18 + Tailwind CSS SPA (Auth + Dashboard)
│   ├── index.html
│   ├── styles.css
│   └── app.jsx
├── src/
│   ├── core/
│   │   ├── config.py            # Env-driven JWT & database config
│   │   └── security.py          # bcrypt hashing & PyJWT encode/decode helpers
│   ├── api/
│   │   ├── dependencies.py      # get_db, get_current_user (JWT), user-scoped service DI
│   │   └── routers/             # auth, system, dashboard, applications, interviews, analytics, settings
│   ├── models/
│   │   ├── application.py       # JobApplication & Interview domain models & enums
│   │   └── schemas.py           # Pydantic v2 Auth & API Request/Response schemas
│   ├── services/
│   │   ├── auth_service.py      # Registration, credential verification, JWT issuance
│   │   ├── application_service.py
│   │   ├── interview_service.py
│   │   ├── reminder_service.py
│   │   └── analytics_service.py
│   ├── storage/
│   │   ├── database.py          # SQLAlchemy ORM models (users, applications, interviews, settings)
│   │   ├── sqlite_storage.py    # User-scoped SQLite storage & ownership verification
│   │   └── json_storage.py      # Atomic JSON storage for CLI compatibility
│   ├── reports/
│   │   └── csv_exporter.py      # Formula-injection-safe CSV streaming exporter
│   └── utils/
│       ├── logger.py            # Hierarchical logger, ContextVar request IDs, rotating file & memory logs
│       ├── decorators.py        # @log_execution, @measure_time, @retry_on_error, @audit_action
│       ├── validators.py
│       ├── date_utils.py
│       └── display.py
├── tests/                       # Isolated Pytest suite using temporary SQLite DB
│   ├── conftest.py
│   ├── test_auth.py
│   ├── test_applications.py
│   └── test_dashboard.py
├── data/                        # Local JSON & runtime SQLite DB (gitignored)
├── docs/                        # Project guides & references
└── exports/                     # Local CSV export archive directory
```
