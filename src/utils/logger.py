"""Structured logging infrastructure for JobTrack Pro.

Demonstrates advanced Python ``logging`` concepts:
- Hierarchical loggers rooted under ``jobtrack`` (``jobtrack.api``, ``jobtrack.service.*``, etc.)
- Custom ``logging.Filter`` powered by ``contextvars.ContextVar`` for HTTP request correlation IDs
- Multiple handlers & formatters: Console StreamHandler, RotatingFileHandler, and in-memory ring buffer
- Serverless / read-only filesystem safety (transparent fallback to OS temp directory)
"""

from collections import deque
from contextvars import ContextVar
from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import tempfile
import threading
from typing import Any, Deque, Dict, List, Optional

# ContextVar holds the active HTTP request ID across async/sync call stacks
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="cli")


class RequestContextFilter(logging.Filter):
    """Injects the active request correlation ID into every LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get("-")
        return True


class MemoryLogHandler(logging.Handler):
    """Thread-safe circular buffer handler storing recent logs for API diagnostics."""

    def __init__(self, maxlen: int = 250):
        super().__init__()
        self._records: Deque[Dict[str, Any]] = deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = {
                "timestamp": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S"),
                "level": record.levelname,
                "logger": record.name,
                "request_id": getattr(record, "request_id", "-"),
                "module": record.module,
                "function": record.funcName,
                "line": record.lineno,
                "message": record.getMessage(),
            }
            with self._lock:
                self._records.append(entry)
        except Exception:
            self.handleError(record)

    def get_logs(self, limit: int = 50, level: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return newest-first log entries, optionally filtered by severity level."""
        with self._lock:
            items = list(self._records)

        if level:
            target = level.strip().upper()
            items = [item for item in items if item["level"] == target]

        return list(reversed(items[-limit:]))


_LOG_FORMAT_DETAILED = (
    "%(asctime)s | %(levelname)-8s | req=%(request_id)s | "
    "%(name)s:%(funcName)s:%(lineno)d | %(message)s"
)
_LOG_FORMAT_CONSOLE = (
    "%(asctime)s | %(levelname)-8s | [%(request_id)s] %(name)s - %(message)s"
)

_memory_handler = MemoryLogHandler(maxlen=250)
_configured = False
_config_lock = threading.Lock()
_active_log_file: Optional[Path] = None


def _resolve_log_directory() -> Optional[Path]:
    """Select a writable directory for rotating log files."""
    is_serverless = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
    project_logs = Path(__file__).resolve().parent.parent.parent / "logs"

    candidates = (
        [Path(tempfile.gettempdir()) / "jobtrack_logs"]
        if is_serverless
        else [project_logs, Path(tempfile.gettempdir()) / "jobtrack_logs"]
    )

    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / f".log_probe_{os.getpid()}.tmp"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            continue
    return None


def configure_logging(
    level: Optional[str] = None,
    enable_console: Optional[bool] = None,
) -> logging.Logger:
    """Configure the root ``jobtrack`` logger once in an idempotent, thread-safe way."""
    global _configured, _active_log_file

    with _config_lock:
        root_logger = logging.getLogger("jobtrack")
        if _configured:
            if level:
                root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
            return root_logger

        resolved_level_name = (level or os.environ.get("JOBTRACK_LOG_LEVEL") or "INFO").upper()
        resolved_level = getattr(logging, resolved_level_name, logging.INFO)

        root_logger.setLevel(resolved_level)
        root_logger.propagate = False

        context_filter = RequestContextFilter()

        # 1. In-memory diagnostic ring buffer (always active)
        _memory_handler.setLevel(logging.DEBUG)
        _memory_handler.addFilter(context_filter)
        root_logger.addHandler(_memory_handler)

        # 2. Rotating file handler (persistent audit trail)
        log_dir = _resolve_log_directory()
        if log_dir is not None:
            log_file = log_dir / "jobtrack.log"
            try:
                file_handler = RotatingFileHandler(
                    log_file,
                    maxBytes=1_048_576,  # 1 MB per file
                    backupCount=3,
                    encoding="utf-8",
                )
                file_handler.setLevel(logging.DEBUG)
                file_handler.setFormatter(logging.Formatter(_LOG_FORMAT_DETAILED))
                file_handler.addFilter(context_filter)
                root_logger.addHandler(file_handler)
                _active_log_file = log_file
            except OSError:
                _active_log_file = None

        # 3. Console stream handler (enabled automatically for API/server runs)
        should_console = (
            enable_console
            if enable_console is not None
            else os.environ.get("JOBTRACK_CONSOLE_LOG", "1") == "1"
        )
        if should_console:
            stream_handler = logging.StreamHandler()
            stream_handler.setLevel(resolved_level)
            stream_handler.setFormatter(logging.Formatter(_LOG_FORMAT_CONSOLE, datefmt="%H:%M:%S"))
            stream_handler.addFilter(context_filter)
            root_logger.addHandler(stream_handler)

        _configured = True
        return root_logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the ``jobtrack`` namespace."""
    configure_logging()
    clean_name = name if name.startswith("jobtrack") else f"jobtrack.{name}"
    return logging.getLogger(clean_name)


def get_recent_logs(limit: int = 50, level: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieve recent structured log records captured in memory."""
    configure_logging()
    return _memory_handler.get_logs(limit=limit, level=level)


def get_active_log_file() -> Optional[str]:
    """Return the active rotating log file path, if file logging is active."""
    configure_logging()
    return str(_active_log_file) if _active_log_file else None
