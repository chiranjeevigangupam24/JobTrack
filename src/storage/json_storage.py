"""JSON persistence layer for JobTrack.

Handles resilient atomic file operations, error recovery, data validation,
and settings management.
"""

import json
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from src.models.application import ApplicationStatus, JobApplication
from src.utils.decorators import log_execution, measure_time, retry_on_error
from src.utils.logger import get_logger

logger = get_logger("storage.json")


class StorageError(Exception):
    """Raised when loading or saving data fails unexpectedly."""
    pass


class UnauthorizedAccessError(Exception):
    """Raised when an authenticated user attempts to access another user's record."""
    pass


DEFAULT_SETTINGS: Dict[str, Any] = {
    "applicant_name": "Naga Chiranjeevi",
    "theme_mode": "dark",
    "reminder_window_days": 7,
    "default_application_status": ApplicationStatus.APPLIED.value,
    "date_display_format": "%Y-%m-%d",
}


class JSONStorage:
    """Manages persistent JSON storage for job applications and user settings."""

    def __init__(
        self,
        data_dir: Optional[Union[str, Path]] = None,
        applications_filename: str = "applications.json",
        settings_filename: str = "settings.json",
        users_filename: str = "users.json",
    ):
        self._lock = threading.RLock()
        if data_dir is None:
            # Resolve relative to project root
            base_dir = Path(__file__).resolve().parent.parent.parent
            initial_data_dir = base_dir / "data"
        else:
            initial_data_dir = Path(data_dir)

        self.data_dir = initial_data_dir
        self.applications_path = self.data_dir / applications_filename
        self.settings_path = self.data_dir / settings_filename
        self.users_path = self.data_dir / users_filename

        # Serverless / Read-Only Environment Fallback (e.g., Vercel, AWS Lambda)
        # If the target directory cannot be written to, transparently migrate data to /tmp.
        is_serverless = bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
        if is_serverless or not self._is_writable(self.data_dir):
            temp_data_dir = Path(tempfile.gettempdir()) / "jobtrack_data"
            try:
                temp_data_dir.mkdir(parents=True, exist_ok=True)
                # Seed from bundled JSON files if temp files do not exist yet
                for fname in (applications_filename, settings_filename, users_filename):
                    bundled_file = initial_data_dir / fname
                    temp_file = temp_data_dir / fname
                    if bundled_file.exists() and not temp_file.exists():
                        try:
                            shutil.copy2(bundled_file, temp_file)
                        except Exception:
                            pass
                self.data_dir = temp_data_dir
                self.applications_path = self.data_dir / applications_filename
                self.settings_path = self.data_dir / settings_filename
                self.users_path = self.data_dir / users_filename
                logger.info("Read-only/serverless filesystem detected; storage redirected to %s", temp_data_dir)
            except Exception as exc:
                logger.warning("Failed to prepare temporary storage directory %s: %s", temp_data_dir, exc)

        self._ensure_directory(self.data_dir)
        logger.debug("JSONStorage initialized at data_dir=%s", self.data_dir)

    @staticmethod
    def _is_writable(path: Path) -> bool:
        """Verify whether the directory supports file writes."""
        try:
            path.mkdir(parents=True, exist_ok=True)
            test_file = path / f".write_test_{os.getpid()}.tmp"
            test_file.write_text("ok", encoding="utf-8")
            if test_file.exists():
                test_file.unlink()
            return True
        except Exception:
            return False

    def _ensure_directory(self, path: Path) -> None:
        """Create directory if it does not exist."""
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise StorageError(f"Failed to create data directory at '{path}': {e}") from e

    @retry_on_error(max_attempts=3, delay_seconds=0.04, exceptions=(OSError,))
    @measure_time(slow_threshold_ms=100.0)
    def _atomic_write(self, target_path: Path, data: Any) -> None:
        """Write JSON data to a temporary file and atomically replace target file.

        Prevents file corruption if application crashes or power is lost mid-write.
        """
        self._ensure_directory(target_path.parent)

        # Create temporary file in the same directory to allow atomic rename
        temp_file = target_path.with_name(f"{target_path.name}.{os.getpid()}.tmp")
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())

            # Atomic replace
            os.replace(temp_file, target_path)
        except Exception as e:
            if temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError:
                    pass
            raise StorageError(f"Failed to write data safely to '{target_path}': {e}") from e

    @measure_time(slow_threshold_ms=100.0)
    def load_applications(self) -> List[JobApplication]:
        """Load job applications from JSON file.

        Returns:
            List of JobApplication instances.

        Raises:
            StorageError: If JSON syntax is corrupted, avoiding overwriting with empty data.
        """
        if not self.applications_path.exists():
            return []

        try:
            with open(self.applications_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return []
                raw_data = json.loads(content)
        except json.JSONDecodeError as e:
            raise StorageError(
                f"Corrupted JSON in '{self.applications_path}': {e}. "
                "Data has NOT been overwritten. Please inspect or restore your backup."
            ) from e
        except OSError as e:
            raise StorageError(f"Could not read applications file '{self.applications_path}': {e}") from e

        if not isinstance(raw_data, list):
            raise StorageError(
                f"Invalid format in '{self.applications_path}': expected a JSON array, got {type(raw_data).__name__}."
            )

        applications: List[JobApplication] = []
        for index, item in enumerate(raw_data):
            if not isinstance(item, dict):
                # Skip invalid entries while preserving valid ones
                logger.warning("Skipped non-dict application record at index %d", index)
                continue
            try:
                app = JobApplication.from_dict(item)
                applications.append(app)
            except Exception as exc:
                # Corrupted record skipped, but remainder preserved
                logger.warning("Skipped corrupted application record at index %d: %s", index, exc)
                continue

        logger.debug("Loaded %d application records from %s", len(applications), self.applications_path.name)
        return applications

    @log_execution(include_args=False)
    def save_applications(self, applications: List[JobApplication]) -> bool:
        """Serialize and atomically save applications to JSON.

        Args:
            applications: List of JobApplication instances.

        Returns:
            True upon successful save.

        Raises:
            StorageError: On disk/IO failure.
        """
        data = [app.to_dict() for app in applications]
        self._atomic_write(self.applications_path, data)
        return True

    def load_settings(self) -> Dict[str, Any]:
        """Load settings from JSON with fallback and auto-repair.

        Returns:
            Validated settings dictionary.
        """
        settings = DEFAULT_SETTINGS.copy()
        if not self.settings_path.exists():
            # Save default settings
            self.save_settings(settings)
            return settings

        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    loaded = json.loads(content)
                    if isinstance(loaded, dict):
                        # Merge and validate
                        self._validate_and_merge_settings(settings, loaded)
        except (json.JSONDecodeError, OSError):
            # Fall back to default settings without crashing
            return DEFAULT_SETTINGS.copy()

        return settings

    def _validate_and_merge_settings(
        self, base: Dict[str, Any], candidate: Dict[str, Any]
    ) -> None:
        """Validate candidate settings keys and update base dictionary."""
        # applicant_name
        if "applicant_name" in candidate:
            name_val = str(candidate["applicant_name"]).strip()
            if name_val:
                base["applicant_name"] = name_val

        # theme_mode
        if "theme_mode" in candidate:
            mode_val = str(candidate["theme_mode"]).strip().lower()
            if mode_val in ("light", "dark"):
                base["theme_mode"] = mode_val

        # reminder_window_days
        if "reminder_window_days" in candidate:
            try:
                days = int(candidate["reminder_window_days"])
                if 1 <= days <= 365:
                    base["reminder_window_days"] = days
            except (ValueError, TypeError):
                pass

        # default_application_status
        if "default_application_status" in candidate:
            raw_status = candidate["default_application_status"]
            try:
                status_enum = ApplicationStatus.from_string(str(raw_status))
                base["default_application_status"] = status_enum.value
            except Exception:
                pass

        # date_display_format
        if "date_display_format" in candidate:
            fmt = str(candidate["date_display_format"]).strip()
            if fmt and "%" in fmt:
                base["date_display_format"] = fmt

    def save_settings(self, settings: Dict[str, Any]) -> bool:
        """Save global settings dictionary to JSON file atomically without overwriting user preferences."""
        with self._lock:
            existing_raw: Dict[str, Any] = {}
            if self.settings_path.exists():
                try:
                    raw = json.loads(self.settings_path.read_text(encoding="utf-8") or "{}")
                    if isinstance(raw, dict):
                        existing_raw = raw
                except Exception:
                    existing_raw = {}

            clean = DEFAULT_SETTINGS.copy()
            self._validate_and_merge_settings(clean, settings)
            if isinstance(existing_raw.get("user_preferences"), dict):
                clean["user_preferences"] = existing_raw["user_preferences"]
            self._atomic_write(self.settings_path, clean)
            return True

    def load_user_settings(self, user_id: str, default_name: str = "Candidate") -> Dict[str, Any]:
        """Load per-user preferences stored under ``user_preferences`` in settings.json."""
        with self._lock:
            base = DEFAULT_SETTINGS.copy()
            base["applicant_name"] = default_name or base["applicant_name"]
            if not self.settings_path.exists():
                return base
            try:
                raw = json.loads(self.settings_path.read_text(encoding="utf-8") or "{}")
                if isinstance(raw, dict):
                    user_prefs = raw.get("user_preferences", {})
                    if isinstance(user_prefs, dict) and isinstance(user_prefs.get(user_id), dict):
                        self._validate_and_merge_settings(base, user_prefs[user_id])
            except (json.JSONDecodeError, OSError):
                pass
            return base

    def save_user_settings(self, user_id: str, settings: Dict[str, Any]) -> bool:
        """Persist per-user preferences inside settings.json atomically."""
        with self._lock:
            raw: Dict[str, Any] = DEFAULT_SETTINGS.copy()
            if self.settings_path.exists():
                try:
                    loaded = json.loads(self.settings_path.read_text(encoding="utf-8") or "{}")
                    if isinstance(loaded, dict):
                        raw = loaded
                except (json.JSONDecodeError, OSError):
                    pass

            user_prefs = raw.get("user_preferences")
            if not isinstance(user_prefs, dict):
                user_prefs = {}

            current_user_settings = self.load_user_settings(
                user_id,
                default_name=str(settings.get("applicant_name") or "Candidate"),
            )
            self._validate_and_merge_settings(current_user_settings, settings)
            user_prefs[user_id] = current_user_settings
            raw["user_preferences"] = user_prefs
            self._atomic_write(self.settings_path, raw)
            return True

    # --------------------------------------------------------------------------
    # JSON User Persistence (Authentication)
    # --------------------------------------------------------------------------

    @measure_time(slow_threshold_ms=100.0)
    def load_users(self) -> List[Dict[str, Any]]:
        """Load registered user records from users.json safely."""
        with self._lock:
            if not self.users_path.exists():
                return []
            try:
                content = self.users_path.read_text(encoding="utf-8").strip()
                if not content:
                    return []
                raw_data = json.loads(content)
            except json.JSONDecodeError as e:
                raise StorageError(f"Corrupted JSON in '{self.users_path}': {e}") from e
            except OSError as e:
                raise StorageError(f"Could not read users file '{self.users_path}': {e}") from e

            if not isinstance(raw_data, list):
                raise StorageError(f"Invalid format in '{self.users_path}': expected a JSON array.")
            return [u for u in raw_data if isinstance(u, dict)]

    @log_execution(include_args=False)
    def save_users(self, users: List[Dict[str, Any]]) -> bool:
        """Atomically persist user records to users.json."""
        with self._lock:
            self._atomic_write(self.users_path, users)
            return True

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Find a registered user by normalized email address."""
        target = email.strip().lower()
        for user in self.load_users():
            if str(user.get("email", "")).strip().lower() == target:
                return user
        return None

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        """Find a registered user by unique ID."""
        for user in self.load_users():
            if user.get("id") == user_id:
                return user
        return None

    def create_user(self, user_record: Dict[str, Any]) -> Dict[str, Any]:
        """Append a new user record atomically to users.json."""
        with self._lock:
            users = self.load_users()
            users.append(user_record)
            self.save_users(users)
            return user_record

    def update_user_name(self, user_id: str, full_name: str) -> None:
        """Update a user's display name in users.json."""
        with self._lock:
            users = self.load_users()
            changed = False
            for user in users:
                if user.get("id") == user_id:
                    user["full_name"] = full_name
                    changed = True
                    break
            if changed:
                self.save_users(users)


class UserScopedJSONStorage:
    """User-isolated JSON storage adapter wrapping a shared ``JSONStorage`` engine."""

    def __init__(self, base_storage: JSONStorage, user_id: str, user_name: str = "Candidate"):
        self.base_storage = base_storage
        self.user_id = user_id
        self.user_name = user_name
        self.data_dir = base_storage.data_dir

    def check_application_ownership(self, application_id: str) -> None:
        """Raise ``UnauthorizedAccessError`` if ``application_id`` belongs to another user."""
        target = application_id.strip().upper()
        for app in self.base_storage.load_applications():
            if app.application_id.upper() == target and app.user_id != self.user_id:
                logger.warning(
                    "Ownership violation: user=%s attempted to access app=%s owned by user=%s",
                    self.user_id,
                    target,
                    app.user_id,
                )
                raise UnauthorizedAccessError(
                    "You do not have permission to access or modify this job application."
                )

    def load_applications(self) -> List[JobApplication]:
        """Load only applications belonging to ``self.user_id``."""
        with self.base_storage._lock:
            return [
                app
                for app in self.base_storage.load_applications()
                if app.user_id == self.user_id
            ]

    def save_applications(self, user_applications: List[JobApplication]) -> bool:
        """Replace only ``self.user_id``'s records while preserving all other users' data."""
        with self.base_storage._lock:
            all_apps = self.base_storage.load_applications()
            other_apps = [app for app in all_apps if app.user_id != self.user_id]
            for app in user_applications:
                app.user_id = self.user_id
            return self.base_storage.save_applications(other_apps + list(user_applications))

    def load_settings(self) -> Dict[str, Any]:
        """Load preferences scoped to ``self.user_id``."""
        return self.base_storage.load_user_settings(self.user_id, default_name=self.user_name)

    def save_settings(self, settings: Dict[str, Any]) -> bool:
        """Save preferences scoped to ``self.user_id``."""
        return self.base_storage.save_user_settings(self.user_id, settings)
