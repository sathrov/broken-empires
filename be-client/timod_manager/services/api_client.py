"""HTTP client for Total Invasion API.

Handles authentication, user info, and campaign operations.
"""

import requests
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional


@dataclass
class AuthResult:
    """Result of authentication request."""
    success: bool
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = None
    error: Optional[str] = None


@dataclass
class UserInfo:
    """User information from API."""
    user_id: str
    display_name: str
    email: Optional[str] = None


@dataclass
class CampaignInfo:
    """Campaign information from API."""
    id: str
    name: str
    game_version: str
    turn_count: int
    is_public: bool
    is_live: bool
    created_at: str
    updated_at: str
    share_code: Optional[str] = None


@dataclass
class SyncResult:
    """Result of campaign sync (upload) request."""
    success: bool
    campaign_id: Optional[str] = None
    uploaded_turn: Optional[int] = None
    active_turn: Optional[int] = None
    status: Optional[str] = None  # "active_updated" | "accepted_older" | "no_change"
    warnings: list[str] = field(default_factory=list)
    share_url: Optional[str] = None
    error: Optional[str] = None


@dataclass
class PublicCampaignInfo:
    """Public campaign information from share endpoint."""
    share_code: str
    name: str
    author_email: str
    turn_count: int
    map_url: Optional[str]
    created_at: str
    updated_at: str


@dataclass
class DownloadResult:
    """Result of snapshot download."""
    success: bool
    file_path: Optional[Path] = None
    error: Optional[str] = None


@dataclass
class VersionInfo:
    """Version info from server /client/version endpoint."""
    latest_version: int
    download_url: str
    release_notes: Optional[str] = None
    game_compat: list[str] = field(default_factory=list)


class ApiClient:
    """HTTP client for Total Invasion API."""

    DEFAULT_TIMEOUT = 10

    def __init__(self, base_url: str, timeout: int = None, preprod_key: str = ""):
        """Initialize API client.

        Args:
            base_url: API base URL (e.g., http://localhost:8000/api/v1)
            timeout: Request timeout in seconds.
            preprod_key: Optional preprod gate key (sent as X-Preprod-Key header).
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout or self.DEFAULT_TIMEOUT
        self._preprod_key = preprod_key
        self._last_error: Optional[str] = None

    @property
    def last_error(self) -> Optional[str]:
        """Get last error message."""
        return self._last_error

    def _request(
        self,
        method: str,
        endpoint: str,
        json: dict = None,
        headers: dict = None,
    ) -> Optional[requests.Response]:
        """Make HTTP request with error handling.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint (e.g., /auth/login)
            json: JSON body data.
            headers: Additional headers.

        Returns:
            Response object or None on error.
        """
        self._last_error = None
        url = f"{self.base_url}{endpoint}"

        # Inject preprod gate header if configured
        if self._preprod_key:
            preprod_hdr = {"X-Preprod-Key": self._preprod_key}
            headers = {**preprod_hdr, **(headers or {})}

        try:
            response = requests.request(
                method=method,
                url=url,
                json=json,
                headers=headers,
                timeout=self.timeout,
            )
            return response

        except requests.exceptions.Timeout:
            self._last_error = "Server unreachable (timeout)"
            return None
        except requests.exceptions.ConnectionError:
            self._last_error = "Cannot connect to server"
            return None
        except requests.exceptions.RequestException as e:
            self._last_error = f"Request failed: {str(e)}"
            return None

    def _parse_error(self, response: requests.Response) -> str:
        """Parse error message from API response.

        Args:
            response: HTTP response object.

        Returns:
            User-friendly error message.
        """
        try:
            data = response.json()
            if "message" in data:
                return data["message"]
            if "error" in data:
                return data["error"]
            if "detail" in data:
                return str(data["detail"])
        except (ValueError, KeyError):
            pass

        # Fallback to HTTP status
        status_messages = {
            401: "Invalid credentials",
            403: "Access denied",
            404: "Service not found",
            429: "Too many requests, please wait",
            500: "Server error, try again later",
            502: "Server error, try again later",
            503: "Server unavailable, try again later",
        }
        return status_messages.get(response.status_code, f"Error {response.status_code}")

    def login(self, display_name: str, password: str) -> AuthResult:
        """Authenticate user with username and password.

        Args:
            display_name: Username (display name).
            password: User password.

        Returns:
            AuthResult with tokens on success, error on failure.
        """
        response = self._request(
            "POST",
            "/auth/login",
            json={"display_name": display_name, "password": password},
        )

        if response is None:
            return AuthResult(success=False, error=self._last_error)

        if response.status_code == 200:
            data = response.json()
            return AuthResult(
                success=True,
                access_token=data["access_token"],
                refresh_token=data["refresh_token"],
                expires_in=data.get("expires_in", 900),
            )

        error = self._parse_error(response)
        return AuthResult(success=False, error=error)

    def refresh_token(self, refresh_token: str) -> AuthResult:
        """Refresh access token.

        Args:
            refresh_token: Current refresh token.

        Returns:
            AuthResult with new access token on success.
        """
        response = self._request(
            "POST",
            "/auth/refresh",
            json={"refresh_token": refresh_token},
        )

        if response is None:
            return AuthResult(success=False, error=self._last_error)

        if response.status_code == 200:
            data = response.json()
            return AuthResult(
                success=True,
                access_token=data["access_token"],
                refresh_token=refresh_token,  # Keep existing refresh token
                expires_in=data.get("expires_in", 900),
            )

        error = self._parse_error(response)
        return AuthResult(success=False, error=error)

    def logout(self, refresh_token: str) -> bool:
        """Revoke refresh token (logout).

        Args:
            refresh_token: Token to revoke.

        Returns:
            True on success, False on failure.
        """
        response = self._request(
            "POST",
            "/auth/logout",
            json={"refresh_token": refresh_token},
        )

        if response is None:
            return False

        # 204 No Content = success
        if response.status_code in (200, 204):
            return True

        self._last_error = self._parse_error(response)
        return False

    def get_me(self, access_token: str) -> Optional[UserInfo]:
        """Get current user info.

        Args:
            access_token: Valid access token.

        Returns:
            UserInfo on success, None on failure.
        """
        response = self._request(
            "GET",
            "/users/me",
            headers={"Authorization": f"Bearer {access_token}"},
        )

        if response is None:
            return None

        if response.status_code == 200:
            data = response.json()
            return UserInfo(
                user_id=data["user_id"],
                display_name=data.get("display_name", ""),
                email=data.get("email"),
            )

        self._last_error = self._parse_error(response)
        return None

    # -------------------------------------------------------------------------
    # Campaign Endpoints
    # -------------------------------------------------------------------------

    def get_campaigns(self, access_token: str) -> Optional[list[CampaignInfo]]:
        """Get list of user's campaigns.

        Args:
            access_token: Valid access token.

        Returns:
            List of CampaignInfo on success, None on failure.
        """
        response = self._request(
            "GET",
            "/campaigns",
            headers={"Authorization": f"Bearer {access_token}"},
        )

        if response is None:
            return None

        if response.status_code == 200:
            data = response.json()
            campaigns = []
            for c in data.get("campaigns", []):
                campaigns.append(CampaignInfo(
                    id=c["id"],
                    name=c["name"],
                    game_version=c["game_version"],
                    turn_count=c["turn_count"],
                    is_public=c["is_public"],
                    is_live=c.get("is_live", False),
                    created_at=c["created_at"],
                    updated_at=c["updated_at"],
                    share_code=c.get("share_code"),
                ))
            return campaigns

        self._last_error = self._parse_error(response)
        return None

    def get_live_campaign(self, access_token: str) -> Optional[CampaignInfo]:
        """Get user's live campaign if exists.

        Args:
            access_token: Valid access token.

        Returns:
            CampaignInfo for live campaign, or None if not found.
        """
        campaigns = self.get_campaigns(access_token)
        if campaigns is None:
            return None

        for camp in campaigns:
            if camp.is_live:
                # Fetch full details to get share_code
                details = self.get_campaign(access_token, camp.id)
                return details if details else camp
        return None

    def get_campaign(
        self, access_token: str, campaign_id: str
    ) -> Optional[CampaignInfo]:
        """Get campaign details by ID.

        Args:
            access_token: Valid access token.
            campaign_id: Campaign UUID.

        Returns:
            CampaignInfo with full details including share_code, or None on failure.
        """
        response = self._request(
            "GET",
            f"/campaigns/{campaign_id}",
            headers={"Authorization": f"Bearer {access_token}"},
        )

        if response is None:
            return None

        if response.status_code == 200:
            c = response.json()
            return CampaignInfo(
                id=c["id"],
                name=c["name"],
                game_version=c["game_version"],
                turn_count=c["turn_count"],
                is_public=c["is_public"],
                is_live=c.get("is_live", False),
                created_at=c["created_at"],
                updated_at=c["updated_at"],
                share_code=c.get("share_code"),
            )

        self._last_error = self._parse_error(response)
        return None

    def create_campaign(
        self,
        access_token: str,
        name: str,
        game_version: str,
        is_live: bool = False,
    ) -> Optional[CampaignInfo]:
        """Create a new campaign.

        Args:
            access_token: Valid access token.
            name: Campaign name (3-64 chars).
            game_version: Game version string.
            is_live: If True, creates a live campaign (replaces existing).

        Returns:
            CampaignInfo on success, None on failure.
        """
        body = {"name": name, "game_version": game_version}
        if is_live:
            body["is_live"] = True

        response = self._request(
            "POST",
            "/campaigns",
            json=body,
            headers={"Authorization": f"Bearer {access_token}"},
        )

        if response is None:
            return None

        if response.status_code == 201:
            c = response.json()
            return CampaignInfo(
                id=c["id"],
                name=c["name"],
                game_version=c["game_version"],
                turn_count=c["turn_count"],
                is_public=c["is_public"],
                is_live=c.get("is_live", False),
                created_at=c["created_at"],
                updated_at=c["updated_at"],
                share_code=c.get("share_code"),
            )

        self._last_error = self._parse_error(response)
        return None

    def sync_campaign(
        self,
        access_token: str,
        campaign_id: str,
        db_path: Path,
        content_hash: str = None,
    ) -> SyncResult:
        """Upload a .db snapshot to sync campaign.

        Args:
            access_token: Valid access token.
            campaign_id: Server campaign UUID.
            db_path: Path to .db file to upload.
            content_hash: Optional SHA256 hash of file.

        Returns:
            SyncResult with upload status.
        """
        self._last_error = None
        url = f"{self.base_url}/campaigns/{campaign_id}/sync"

        try:
            with open(db_path, "rb") as f:
                files = {"file": (db_path.name, f, "application/octet-stream")}
                data = {}
                if content_hash:
                    data["content_hash"] = content_hash

                req_headers = {"Authorization": f"Bearer {access_token}"}
                if self._preprod_key:
                    req_headers["X-Preprod-Key"] = self._preprod_key

                response = requests.post(
                    url,
                    files=files,
                    data=data if data else None,
                    headers=req_headers,
                    timeout=60,  # Longer timeout for upload
                )

        except FileNotFoundError:
            return SyncResult(success=False, error="File not found")
        except requests.exceptions.Timeout:
            return SyncResult(success=False, error="Upload timeout")
        except requests.exceptions.ConnectionError:
            return SyncResult(success=False, error="Cannot connect to server")
        except requests.exceptions.RequestException as e:
            return SyncResult(success=False, error=f"Upload failed: {str(e)}")

        if response.status_code == 201:
            data = response.json()
            return SyncResult(
                success=True,
                campaign_id=data.get("campaign_id"),
                uploaded_turn=data.get("uploaded_turn"),
                active_turn=data.get("active_turn"),
                status=data.get("status"),
                warnings=data.get("warnings", []),
                share_url=data.get("share_url_public"),
            )

        error = self._parse_error(response)
        return SyncResult(success=False, error=error)

    # -------------------------------------------------------------------------
    # Client Update Endpoints (no authentication required)
    # -------------------------------------------------------------------------

    def get_client_version(self) -> Optional[VersionInfo]:
        """Get latest TiMod client version info.

        Returns:
            VersionInfo on success, None on failure (including network errors).
        """
        response = self._request("GET", "/client/version")

        if response is None:
            return None

        if response.status_code == 200:
            try:
                data = response.json()
                return VersionInfo(
                    latest_version=data["latest_version"],
                    download_url=data["download_url"],
                    release_notes=data.get("release_notes"),
                    game_compat=data.get("game_compat", []),
                )
            except (ValueError, KeyError):
                return None

        return None

    def download_client_package(
        self,
        version: str,
        dest_path: Path,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> DownloadResult:
        """Download TiMod release package.

        Args:
            version: Version number (int as str) or "latest".
            dest_path: Where to save the downloaded .zip file.
            progress_callback: Optional (bytes_downloaded, total_bytes) callback.

        Returns:
            DownloadResult with file_path on success.
        """
        self._last_error = None
        url = f"{self.base_url}/client/download/{version}"

        try:
            req_headers = {}
            if self._preprod_key:
                req_headers["X-Preprod-Key"] = self._preprod_key

            response = requests.get(
                url,
                headers=req_headers if req_headers else None,
                timeout=300,  # Long timeout for large file download
                stream=True,
            )

            if response.status_code == 200:
                total_bytes = int(response.headers.get("Content-Length", 0))
                bytes_downloaded = 0

                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with open(dest_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)
                        bytes_downloaded += len(chunk)
                        if progress_callback:
                            progress_callback(bytes_downloaded, total_bytes)

                return DownloadResult(success=True, file_path=dest_path)

            if response.status_code == 404:
                return DownloadResult(success=False, error="Version not found")

            error = self._parse_error(response)
            return DownloadResult(success=False, error=error)

        except requests.exceptions.Timeout:
            return DownloadResult(success=False, error="Download timeout")
        except requests.exceptions.ConnectionError:
            return DownloadResult(success=False, error="Cannot connect to server")
        except requests.exceptions.RequestException as e:
            return DownloadResult(success=False, error=f"Download failed: {str(e)}")
        except IOError as e:
            return DownloadResult(success=False, error=f"Failed to save file: {str(e)}")

    # -------------------------------------------------------------------------
    # Public Share Endpoints (no authentication required)
    # -------------------------------------------------------------------------

    def get_public_campaigns(self) -> Optional[list[PublicCampaignInfo]]:
        """Get list of public campaigns.

        Returns:
            List of PublicCampaignInfo on success, None on failure.
        """
        response = self._request("GET", "/share")

        if response is None:
            return None

        if response.status_code == 200:
            data = response.json()
            campaigns = []
            for c in data.get("campaigns", []):
                campaigns.append(PublicCampaignInfo(
                    share_code=c["share_code"],
                    name=c["name"],
                    author_email=c.get("author_email", "Unknown"),
                    turn_count=c.get("turn_count", 0),
                    map_url=c.get("map_url"),
                    created_at=c.get("created_at", ""),
                    updated_at=c.get("updated_at", ""),
                ))
            return campaigns

        self._last_error = self._parse_error(response)
        return None

    def get_public_campaign(self, share_code: str) -> Optional[PublicCampaignInfo]:
        """Get public campaign details.

        Args:
            share_code: Campaign share code.

        Returns:
            PublicCampaignInfo on success, None on failure.
        """
        response = self._request("GET", f"/share/{share_code}")

        if response is None:
            return None

        if response.status_code == 200:
            c = response.json()
            return PublicCampaignInfo(
                share_code=share_code,  # Use parameter, not response
                name=c["name"],
                author_email=c.get("owner_name", c.get("author_email", "Unknown")),
                turn_count=c.get("turn_count", 0),
                map_url=c.get("map_url"),
                created_at=c.get("created_at", ""),
                updated_at=c.get("updated_at", ""),
            )

        self._last_error = self._parse_error(response)
        return None

    def get_public_turns(self, share_code: str) -> Optional[dict]:
        """Get available turns for a public campaign.

        Args:
            share_code: Campaign share code.

        Returns:
            Dict with 'turns' (list) and 'latest' (int) on success, None on failure.
        """
        response = self._request("GET", f"/share/{share_code}/snapshots")

        if response is None:
            return None

        if response.status_code == 200:
            data = response.json()
            return {
                "turns": data.get("turns", []),
                "latest": data.get("latest"),
            }

        self._last_error = self._parse_error(response)
        return None

    def download_public_snapshot(
        self, share_code: str, turn: int, dest_path: Path
    ) -> DownloadResult:
        """Download a public campaign snapshot.

        Args:
            share_code: Campaign share code.
            turn: Turn number to download.
            dest_path: Destination file path.

        Returns:
            DownloadResult with file_path on success.
        """
        self._last_error = None
        url = f"{self.base_url}/share/{share_code}/snapshot"

        try:
            req_headers = {}
            if self._preprod_key:
                req_headers["X-Preprod-Key"] = self._preprod_key

            response = requests.get(
                url,
                params={"turn": turn},
                headers=req_headers if req_headers else None,
                timeout=60,  # Longer timeout for download
                stream=True,
            )

            if response.status_code == 200:
                # Write file
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with open(dest_path, "wb") as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        f.write(chunk)
                return DownloadResult(success=True, file_path=dest_path)

            if response.status_code == 429:
                return DownloadResult(
                    success=False,
                    error="Rate limited. Please wait 5 seconds.",
                )

            error = self._parse_error(response)
            return DownloadResult(success=False, error=error)

        except requests.exceptions.Timeout:
            return DownloadResult(success=False, error="Download timeout")
        except requests.exceptions.ConnectionError:
            return DownloadResult(success=False, error="Cannot connect to server")
        except requests.exceptions.RequestException as e:
            return DownloadResult(success=False, error=f"Download failed: {str(e)}")
        except IOError as e:
            return DownloadResult(success=False, error=f"Failed to save file: {str(e)}")
