from __future__ import annotations

import time
import urllib.parse

import requests

from . import cloud as cloud_auth
from .model import SOURCE_DRIVE, FileEntry, category_for

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/drive"
LIST_URL = "https://www.googleapis.com/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
FOLDER_PAGE_SIZE = 200


class GoogleDriveCloud:
    source = SOURCE_DRIVE

    def __init__(self):
        self.config = cloud_auth.load_config()
        self.tokens = cloud_auth.load_tokens()
        self.client_id = self.config.get("GOOGLE_CLIENT_ID")
        self.client_secret = self.config.get("GOOGLE_CLIENT_SECRET")
        self._session = requests.Session()

    @property
    def connected(self) -> bool:
        return bool(self.tokens.get("google", {}).get("refresh_token"))

    def login(self) -> None:
        if not self.client_id or not self.client_secret:
            raise RuntimeError(
                "Google-Client-ID/-Secret fehlen. Bitte in "
                f"{cloud_auth.CONFIG_PATH} eintragen (siehe README)."
            )
        params = {
            "client_id": self.client_id,
            "redirect_uri": cloud_auth.REDIRECT_URI,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
        }
        code = cloud_auth.open_browser_auth(f"{AUTH_URL}?{urllib.parse.urlencode(params)}")
        if not code:
            raise RuntimeError("Google-Login abgebrochen oder Zeitüberschreitung.")
        response = self._session.post(TOKEN_URL, data={
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": cloud_auth.REDIRECT_URI,
            "grant_type": "authorization_code",
        }, timeout=60)
        response.raise_for_status()
        payload = response.json()
        self.tokens["google"] = {
            "refresh_token": payload.get("refresh_token"),
            "access_token": payload.get("access_token"),
            "expires_at": time.time() + payload.get("expires_in", 3600) - 60,
        }
        cloud_auth.save_tokens(self.tokens)

    def _access_token(self) -> str:
        token_data = self.tokens.get("google")
        if not token_data or not token_data.get("refresh_token"):
            raise RuntimeError("Nicht bei Google Drive angemeldet.")
        if token_data.get("expires_at", 0) > time.time() and token_data.get("access_token"):
            return token_data["access_token"]
        response = self._session.post(TOKEN_URL, data={
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": token_data["refresh_token"],
            "grant_type": "refresh_token",
        }, timeout=60)
        response.raise_for_status()
        payload = response.json()
        token_data["access_token"] = payload["access_token"]
        token_data["expires_at"] = time.time() + payload.get("expires_in", 3600) - 60
        cloud_auth.save_tokens(self.tokens)
        return token_data["access_token"]

    def _get(self, url: str, **kwargs) -> requests.Response:
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self._access_token()}"
        return self._session.get(url, headers=headers, timeout=120, **kwargs)

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self._access_token()}"
        return self._session.request(method, url, headers=headers, timeout=120, **kwargs)

    def list_files(self, log=print) -> list[FileEntry]:
        log("Google Drive: Liste Ordner ...")
        folders: dict[str, dict] = {}
        params = {"q": f"mimeType='{FOLDER_MIME}' and trashed=false",
                  "fields": "nextPageToken, files(id, name, parents)",
                  "pageSize": FOLDER_PAGE_SIZE,
                  "supportsAllDrives": "true",
                  "includeItemsFromAllDrives": "true"}
        while True:
            data = self._request("GET", LIST_URL, params=params).json()
            for folder in data.get("files", []):
                folders[folder["id"]] = folder
            params["pageToken"] = data.get("nextPageToken", "")
            if not params["pageToken"]:
                break

        log("Google Drive: Liste Dateien ...")
        entries: list[FileEntry] = []
        params = {
            "q": "trashed=false and mimeType!='" + FOLDER_MIME + "'",
            "fields": "nextPageToken, files(id, name, size, md5Checksum, mimeType,"
                      " modifiedTime, parents, thumbnailLink)",
            "pageSize": 1000,
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        while True:
            data = self._request("GET", LIST_URL, params=params).json()
            for item in data.get("files", []):
                if not item.get("size") or not item.get("md5Checksum"):
                    continue
                parents = item.get("parents") or []
                path = self._build_path(item["name"], parents, folders)
                entry = FileEntry(
                    source=SOURCE_DRIVE,
                    path=f"Drive:/{path}",
                    ident=item["id"],
                    size=int(item["size"]),
                    modified=_parse_rfc3339(item.get("modifiedTime")),
                    category=category_for(item["name"]),
                    digest=item["md5Checksum"],
                    digest_algo="md5",
                    cloud=self,
                    extra={"thumbnail": item.get("thumbnailLink")},
                )
                entries.append(entry)
            params["pageToken"] = data.get("nextPageToken", "")
            if not params["pageToken"]:
                break
        log(f"Google Drive: {len(entries)} Dateien gefunden.")
        return entries

    @staticmethod
    def _build_path(name: str, parents: list[str], folders: dict) -> str:
        parts = [name]
        seen = set()
        current = parents[0] if parents else None
        while current and current in folders and current not in seen:
            seen.add(current)
            folder = folders[current]
            parts.append(folder["name"])
            next_parents = folder.get("parents") or []
            current = next_parents[0] if next_parents else None
        return "/".join(reversed(parts))

    def fetch_thumbnail(self, entry: FileEntry) -> bytes | None:
        link = entry.extra.get("thumbnail")
        if not link:
            return None
        try:
            response = self._get(link, allow_redirects=True)
            if response.ok and response.headers.get("Content-Type", "").startswith("image"):
                return response.content
        except requests.RequestException:
            return None
        return None

    def content_sha256(self, entry: FileEntry) -> str:
        from .hashing import sha256_bytes
        url = f"https://www.googleapis.com/drive/v3/files/{entry.ident}?alt=media"
        response = self._get(url, stream=True)
        response.raise_for_status()
        import hashlib
        h = hashlib.sha256()
        for block in response.iter_content(chunk_size=1024 * 1024):
            h.update(block)
        return h.hexdigest()

    def trash(self, file_id: str, permanent: bool = False) -> None:
        if permanent:
            url = f"https://www.googleapis.com/drive/v3/files/{file_id}"
            response = self._request("DELETE", url, params={"supportsAllDrives": "true"})
            response.raise_for_status()
        else:
            url = f"https://www.googleapis.com/drive/v3/files/{file_id}"
            response = self._request(
                "PATCH", url,
                params={"supportsAllDrives": "true"},
                json={"trashed": True},
            )
            response.raise_for_status()


def _parse_rfc3339(value: str | None):
    from datetime import datetime, timezone
    if not value:
        return datetime.fromtimestamp(0, tz=timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
