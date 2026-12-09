from __future__ import annotations

import time
import urllib.parse

import requests

from . import cloud as cloud_auth
from .model import SOURCE_PCLOUD, FileEntry, category_for

AUTH_URL = "https://my.pcloud.com/oauth2/authorize"
TOKEN_URL = "https://api.pcloud.com/oauth2_token"
DEFAULT_HOST = "api.pcloud.com"
FALLBACK_HOSTS = ("eapi.pcloud.com",)


class PCloudCloud:
    source = SOURCE_PCLOUD

    def __init__(self):
        self.config = cloud_auth.load_config()
        self.tokens = cloud_auth.load_tokens()
        self.client_id = self.config.get("PCLOUD_CLIENT_ID")
        self.client_secret = self.config.get("PCLOUD_CLIENT_SECRET")
        self.host = self.tokens.get("pcloud_host", DEFAULT_HOST)
        self._session = requests.Session()

    @property
    def connected(self) -> bool:
        return bool(self.tokens.get("pcloud_access_token"))

    @property
    def access_token(self) -> str:
        token = self.tokens.get("pcloud_access_token")
        if not token:
            raise RuntimeError("Nicht bei pCloud angemeldet.")
        return token

    def login(self) -> None:
        if not self.client_id or not self.client_secret:
            raise RuntimeError(
                "pCloud-Client-ID/-Secret fehlen. Bitte in "
                f"{cloud_auth.CONFIG_PATH} eintragen (siehe README)."
            )
        params = {
            "client_id": self.client_id,
            "redirect_uri": cloud_auth.REDIRECT_URI,
            "response_type": "code",
        }
        code = cloud_auth.open_browser_auth(f"{AUTH_URL}?{urllib.parse.urlencode(params)}")
        if not code:
            raise RuntimeError("pCloud-Login abgebrochen oder Zeitüberschreitung.")
        response = self._session.get(TOKEN_URL, params={
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
        }, timeout=60)
        response.raise_for_status()
        payload = response.json()
        if payload.get("result") not in (0, None):
            raise RuntimeError(f"pCloud-Token-Austausch fehlgeschlagen: {payload.get('error')}")
        self.tokens["pcloud_access_token"] = payload["access_token"]
        if payload.get("hostname"):
            self.tokens["pcloud_host"] = payload["hostname"].replace(
                "my.pcloud.com", "api.pcloud.com"
            ) if "pcloud.com" in payload["hostname"] else DEFAULT_HOST
        self.host = self.tokens.get("pcloud_host", DEFAULT_HOST)
        cloud_auth.save_tokens(self.tokens)

    def _call(self, method: str, **params) -> dict:
        params["access_token"] = self.access_token
        hosts = (self.host,) + FALLBACK_HOSTS
        last_error = None
        for host in hosts:
            try:
                response = self._session.get(
                    f"https://{host}/{method}", params=params, timeout=120
                )
                response.raise_for_status()
                payload = response.json()
            except requests.RequestException as exc:
                last_error = exc
                continue
            if payload.get("result") == 0:
                self.host = host
                return payload
            last_error = RuntimeError(
                f"pCloud-Fehler bei {method}: {payload.get('error')} (Code {payload.get('result')})"
            )
        if isinstance(last_error, RuntimeError):
            raise last_error
        raise RuntimeError(f"pCloud nicht erreichbar: {last_error}")

    def list_files(self, log=print) -> list[FileEntry]:
        log("pCloud: Liste Dateien ...")
        payload = self._call("listfolder", folderid=0, recursive=1)
        entries: list[FileEntry] = []
        base = self._base_name(payload["metadata"])
        self._walk(payload["metadata"].get("contents", []), base, entries)
        log(f"pCloud: {len(entries)} Dateien gefunden.")
        return entries

    @staticmethod
    def _base_name(metadata: dict) -> str:
        name = metadata.get("name") or ""
        if name in ("", "/"):
            return "pCloud:"
        return f"pCloud:/{name}"

    def _walk(self, items: list, prefix: str, entries: list) -> None:
        for item in items:
            if item.get("folder"):
                self._walk(
                    item.get("contents", []),
                    f"{prefix.rstrip('/')}/{item['name']}",
                    entries,
                )
            else:
                modified = item.get("modified", 0)
                entries.append(FileEntry(
                    source=SOURCE_PCLOUD,
                    path=f"{prefix.rstrip('/')}/{item['name']}",
                    ident=str(item["fileid"]),
                    size=int(item.get("size", 0)),
                    modified=self._parse_time(modified),
                    category=category_for(item["name"]),
                    digest=item.get("contenthash"),
                    digest_algo="pcloud-contenthash" if item.get("contenthash") else None,
                    cloud=self,
                    extra={"thumb": bool(item.get("thumb"))},
                ))

    @staticmethod
    def _parse_time(value) -> "datetime":
        from datetime import datetime, timezone
        return datetime.fromtimestamp(value or 0, tz=timezone.utc)

    def fetch_thumbnail(self, entry: FileEntry) -> bytes | None:
        try:
            payload = self._call("getthumb", fileid=int(entry.ident), size="256x256", quality=90)
        except RuntimeError:
            return None
        link = payload.get("link") or (payload.get("links") or [None])[0]
        if not link:
            return None
        try:
            response = self._session.get(link, timeout=60)
            if response.ok and response.headers.get("Content-Type", "").startswith("image"):
                return response.content
        except requests.RequestException:
            return None
        return None

    def content_sha256(self, entry: FileEntry) -> str:
        import hashlib

        from .hashing import sha256_bytes
        payload = self._call("getfilelink", fileid=int(entry.ident))
        link = payload.get("link") or (payload.get("links") or [None])[0]
        if not link:
            raise RuntimeError(f"Kein Download-Link für {entry.path}")
        response = self._session.get(link, stream=True, timeout=300)
        response.raise_for_status()
        h = hashlib.sha256()
        for block in response.iter_content(chunk_size=1024 * 1024):
            h.update(block)
        return h.hexdigest()

    def trash(self, file_id: str, permanent: bool = False) -> None:
        self._call("deletefile", fileid=int(file_id))
