"""Session management for Total Invasion authentication.

Handles token storage, persistence, and auto-refresh.
"""

import json
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional, Callable

from .api_client import ApiClient, UserInfo


@dataclass
class Session:
    """Stored session data."""
    access_token: str
    refresh_token: str
    user_id: str
    display_name: str
    expires_at: float  # Unix timestamp
    email: Optional[str] = None


class SessionManager:
    """Manages authentication session and token persistence."""

    SESSION_FILE = ".timod_session"

    def __init__(self, api_client: ApiClient, storage_dir: Path = None):
        """Initialize session manager.

        Args:
            api_client: API client for token refresh.
            storage_dir: Directory to store session file. Defaults to exe dir
                        (frozen) or timod_manager package dir (dev).
        """
        self.api_client = api_client

        if storage_dir is None:
            if getattr(sys, "frozen", False):
                storage_dir = Path(sys.executable).parent
            else:
                storage_dir = Path(__file__).parent.parent
        self.session_file = storage_dir / self.SESSION_FILE

        self._session: Optional[Session] = None
        self._last_error: Optional[str] = None
        self._on_session_change: Optional[Callable[[bool, Optional[str]], None]] = None

    @property
    def last_error(self) -> Optional[str]:
        """Get last error message."""
        return self._last_error

    def set_session_change_callback(
        self, callback: Callable[[bool, Optional[str]], None]
    ) -> None:
        """Set callback for session state changes.

        Args:
            callback: Function called with (logged_in, display_name) on state change.
        """
        self._on_session_change = callback

    def _notify_change(self) -> None:
        """Notify listeners of session state change."""
        if self._on_session_change:
            logged_in = self.is_logged_in()
            display_name = self._session.display_name if self._session else None
            self._on_session_change(logged_in, display_name)

    def _save_to_file(self) -> None:
        """Persist session to file."""
        if self._session is None:
            return

        data = {
            "access_token": self._session.access_token,
            "refresh_token": self._session.refresh_token,
            "user_id": self._session.user_id,
            "display_name": self._session.display_name,
            "expires_at": self._session.expires_at,
            "email": self._session.email,
        }

        try:
            with open(self.session_file, "w") as f:
                json.dump(data, f, indent=2)
        except IOError:
            pass  # Silently fail on write errors

    def _clear_file(self) -> None:
        """Remove session file."""
        try:
            if self.session_file.exists():
                self.session_file.unlink()
        except IOError:
            pass

    def load_session(self) -> bool:
        """Load session from file if available.

        Returns:
            True if valid session loaded, False otherwise.
        """
        if not self.session_file.exists():
            return False

        try:
            with open(self.session_file, "r") as f:
                data = json.load(f)

            self._session = Session(
                access_token=data["access_token"],
                refresh_token=data["refresh_token"],
                user_id=data["user_id"],
                display_name=data.get("display_name", data.get("email", "")),
                expires_at=data["expires_at"],
                email=data.get("email"),
            )

            # Check if access token expired, try refresh
            if self._is_expired():
                if not self._do_refresh():
                    self.clear_session()
                    return False

            # Refresh user info (e.g. display_name) from API
            try:
                user_info = self.api_client.get_me(self._session.access_token)
                if user_info and user_info.display_name != self._session.display_name:
                    self._session.display_name = user_info.display_name
                    self._save_to_file()
            except Exception:
                pass  # Non-critical: keep existing session data on failure

            self._notify_change()
            return True

        except (IOError, json.JSONDecodeError, KeyError):
            self._clear_file()
            return False

    def _is_expired(self) -> bool:
        """Check if access token is expired or near expiry."""
        if self._session is None:
            return True
        # Consider expired 60 seconds before actual expiry
        return time.time() > (self._session.expires_at - 60)

    def _do_refresh(self) -> bool:
        """Attempt to refresh access token.

        Returns:
            True on success, False on failure.
        """
        if self._session is None:
            return False

        result = self.api_client.refresh_token(self._session.refresh_token)

        if result.success:
            self._session.access_token = result.access_token
            self._session.expires_at = time.time() + result.expires_in
            self._save_to_file()
            return True

        self._last_error = result.error
        return False

    def login(
        self, display_name: str, password: str, remember_me: bool = True
    ) -> bool:
        """Login with username and password.

        Args:
            display_name: Username (display name).
            password: User password.
            remember_me: If True, persist session to file.

        Returns:
            True on success, False on failure.
        """
        self._last_error = None

        # Authenticate
        auth_result = self.api_client.login(display_name, password)
        if not auth_result.success:
            self._last_error = auth_result.error
            return False

        # Get user info
        user_info = self.api_client.get_me(auth_result.access_token)
        if user_info is None:
            # Fallback: use display_name from login
            user_info = UserInfo(user_id="", display_name=display_name)

        # Create session
        self._session = Session(
            access_token=auth_result.access_token,
            refresh_token=auth_result.refresh_token,
            user_id=user_info.user_id,
            display_name=user_info.display_name,
            expires_at=time.time() + auth_result.expires_in,
            email=user_info.email,
        )

        if remember_me:
            self._save_to_file()

        self._notify_change()
        return True

    def logout(self) -> bool:
        """Logout and clear session.

        Returns:
            True on success (always clears local session even if API fails).
        """
        # Try to revoke token on server
        if self._session:
            self.api_client.logout(self._session.refresh_token)

        self.clear_session()
        return True

    def clear_session(self) -> None:
        """Clear session from memory and file."""
        self._session = None
        self._clear_file()
        self._notify_change()

    def is_logged_in(self) -> bool:
        """Check if user is logged in with valid session.

        Returns:
            True if logged in, False otherwise.
        """
        if self._session is None:
            return False

        # Auto-refresh if expired
        if self._is_expired():
            if not self._do_refresh():
                self.clear_session()
                return False

        return True

    def get_current_user(self) -> Optional[UserInfo]:
        """Get current logged-in user info.

        Returns:
            UserInfo if logged in, None otherwise.
        """
        if not self.is_logged_in():
            return None

        return UserInfo(
            user_id=self._session.user_id,
            display_name=self._session.display_name,
            email=self._session.email,
        )

    def get_access_token(self) -> Optional[str]:
        """Get current access token, refreshing if needed.

        Returns:
            Access token string or None if not logged in.
        """
        if not self.is_logged_in():
            return None

        return self._session.access_token
