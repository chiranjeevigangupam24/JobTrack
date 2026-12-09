"""Custom Python decorators for JobTrack Pro.

Demonstrates advanced Python decorator design patterns using ``functools.wraps``
and ``inspect.signature``:
1. ``@log_execution``: Parameterized decorator logging call entry, success, and exceptions.
2. ``@measure_time``: Performance timing decorator using ``time.perf_counter()``.
3. ``@retry_on_error``: Exponential-backoff retry decorator for resilient storage I/O.
4. ``@audit_action``: Domain audit-trail decorator recording state-changing operations.
5. ``@require_non_empty_id``: Signature-aware pre-condition guard for identifier arguments.
"""

from functools import wraps
import inspect
import logging
import time
from typing import Any, Callable, Optional, Tuple, Type, TypeVar

from src.utils.logger import get_logger
from src.utils.validators import ValidationError

F = TypeVar("F", bound=Callable[..., Any])


def _format_arg_preview(args: Tuple[Any, ...], kwargs: dict) -> str:
    """Create a concise, safe preview of call arguments (omitting ``self``/``cls``)."""
    positional = args[1:] if args and hasattr(args[0], "__dict__") else args
    parts = [repr(a)[:60] for a in positional[:3]]
    for k, v in list(kwargs.items())[:4]:
        parts.append(f"{k}={repr(v)[:50]}")
    return ", ".join(parts)


def log_execution(
    level: int = logging.DEBUG,
    include_args: bool = False,
    logger_name: Optional[str] = None,
) -> Callable[[F], F]:
    """Parameterized decorator that logs function entry, completion, and failures.

    Args:
        level: Logging severity level for normal entry/exit logs.
        include_args: Whether to include truncated argument previews.
        logger_name: Optional explicit logger name (defaults to target module name).
    """

    def decorator(func: F) -> F:
        log = get_logger(logger_name or func.__module__)
        qualname = func.__qualname__

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            arg_summary = f"({ _format_arg_preview(args, kwargs) })" if include_args else "()"
            log.log(level, "Entering %s%s", qualname, arg_summary)
            try:
                result = func(*args, **kwargs)
                log.log(level, "Completed %s", qualname)
                return result
            except Exception as exc:
                log.warning("Exception in %s: %s: %s", qualname, type(exc).__name__, exc)
                raise

        return wrapper  # type: ignore[return-value]

    return decorator


def measure_time(
    slow_threshold_ms: float = 150.0,
    logger_name: Optional[str] = None,
) -> Callable[[F], F]:
    """Decorator that benchmarks execution duration in milliseconds.

    Emits a ``WARNING`` log when execution exceeds ``slow_threshold_ms``,
    otherwise emits a ``DEBUG`` timing log.
    """

    def decorator(func: F) -> F:
        log = get_logger(logger_name or f"perf.{func.__module__}")
        qualname = func.__qualname__

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                if elapsed_ms >= slow_threshold_ms:
                    log.warning(
                        "Slow execution detected: %s took %.2f ms (threshold=%.1f ms)",
                        qualname,
                        elapsed_ms,
                        slow_threshold_ms,
                    )
                else:
                    log.debug("Timing: %s completed in %.2f ms", qualname, elapsed_ms)

        return wrapper  # type: ignore[return-value]

    return decorator


def retry_on_error(
    max_attempts: int = 3,
    delay_seconds: float = 0.05,
    backoff: float = 2.0,
    exceptions: Tuple[Type[BaseException], ...] = (OSError,),
) -> Callable[[F], F]:
    """Resilience decorator that retries transient failures with exponential backoff."""

    def decorator(func: F) -> F:
        log = get_logger(f"retry.{func.__module__}")
        qualname = func.__qualname__

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            current_delay = delay_seconds
            last_error: Optional[BaseException] = None

            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    last_error = exc
                    if attempt >= max_attempts:
                        log.error(
                            "%s failed permanently after %d attempts: %s",
                            qualname,
                            max_attempts,
                            exc,
                        )
                        raise
                    log.warning(
                        "%s failed on attempt %d/%d (%s). Retrying in %.3fs...",
                        qualname,
                        attempt,
                        max_attempts,
                        exc,
                        current_delay,
                    )
                    time.sleep(current_delay)
                    current_delay *= backoff

            if last_error is not None:
                raise last_error
            return None

        return wrapper  # type: ignore[return-value]

    return decorator


def audit_action(action_name: str) -> Callable[[F], F]:
    """Audit-trail decorator for state-mutating business operations."""

    def decorator(func: F) -> F:
        log = get_logger("audit")
        sig = inspect.signature(func)

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            start = time.perf_counter()
            bound_args = {}
            try:
                bound = sig.bind_partial(*args, **kwargs)
                bound_args = bound.arguments
            except Exception:
                pass

            try:
                result = func(*args, **kwargs)
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                target_id = (
                    getattr(result, "application_id", None)
                    or getattr(result, "interview_id", None)
                    or bound_args.get("interview_id")
                    or bound_args.get("application_id")
                    or "-"
                )
                log.info(
                    "AUDIT | action=%s | target=%s | status=SUCCESS | duration=%.2fms",
                    action_name,
                    target_id,
                    elapsed_ms,
                )
                return result
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                log.warning(
                    "AUDIT | action=%s | target=%s | status=FAILED | error=%s | duration=%.2fms",
                    action_name,
                    bound_args.get("interview_id") or bound_args.get("application_id") or "-",
                    type(exc).__name__,
                    elapsed_ms,
                )
                raise

        return wrapper  # type: ignore[return-value]

    return decorator


def require_non_empty_id(*param_names: str) -> Callable[[F], F]:
    """Pre-condition decorator using ``inspect.signature`` to validate ID arguments."""

    def decorator(func: F) -> F:
        sig = inspect.signature(func)

        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            for pname in param_names:
                if pname in bound.arguments:
                    val = bound.arguments[pname]
                    if val is None or not str(val).strip():
                        raise ValidationError(f"'{pname}' must be a non-empty identifier.")
                    bound.arguments[pname] = str(val).strip()
            return func(*bound.args, **bound.kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
