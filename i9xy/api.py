"""Discord REST client for I9xy Cloner.

Sequential, rate-limit aware, and deliberately dumb: every call returns parsed
data or raises DiscordError. The clone engine decides what a failure means.
"""

from __future__ import annotations

import time
from urllib.parse import quote

import requests

BASE = "https://discord.com/api/v10"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_RATE_LIMIT_RETRIES = 7


class DiscordError(Exception):
    def __init__(self, status: int, message: str = ""):
        self.status = status
        self.message = message
        super().__init__(f"HTTP {status}: {message}" if message else f"HTTP {status}")


class DiscordAPI:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": UA,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        self.token: str = ""

    # -- auth --------------------------------------------------------------
    def set_token(self, token: str, is_bot: bool = False) -> None:
        token = token.strip()
        if is_bot and not token.lower().startswith("bot "):
            token = f"Bot {token}"
        self.token = token
        self.session.headers["Authorization"] = token

    def me(self) -> dict | None:
        """Return the authenticated user, or None when the token is invalid."""
        r = self.request("GET", "/users/@me")
        if r.status_code == 200:
            return r.json()
        if r.status_code in (401, 403):
            return None
        self._raise(r)

    # -- reads -------------------------------------------------------------
    def guilds(self) -> list:
        return self._json_list(self.request("GET", "/users/@me/guilds"))

    def guild(self, gid: str) -> dict:
        r = self.request("GET", f"/guilds/{gid}")
        if r.status_code == 200:
            return r.json()
        self._raise(r)

    def channels(self, gid: str) -> list:
        return self._json_list(self.request("GET", f"/guilds/{gid}/channels"))

    def roles(self, gid: str) -> list:
        return self._json_list(self.request("GET", f"/guilds/{gid}/roles"))

    def emojis(self, gid: str) -> list:
        return self._json_list(self.request("GET", f"/guilds/{gid}/emojis"))

    def bans(self, gid: str) -> list:
        return self._json_list(self.request("GET", f"/guilds/{gid}/bans?limit=1000"))

    # -- writes ------------------------------------------------------------
    def modify_guild(self, gid: str, payload: dict) -> bool:
        r = self.request("PATCH", f"/guilds/{gid}", json=payload, reason="I9xy Cloner")
        return r.status_code == 200

    def create_role(self, gid: str, payload: dict) -> dict | None:
        r = self.request("POST", f"/guilds/{gid}/roles", json=payload, reason="I9xy Cloner")
        if r.status_code == 200 and isinstance(r.json(), dict):
            return r.json()
        return None

    def delete_role(self, gid: str, rid: str) -> bool:
        return self._ok(self.request("DELETE", f"/guilds/{gid}/roles/{rid}", reason="I9xy Cloner"), 200, 204)

    def reorder_roles(self, gid: str, positions: list) -> bool:
        r = self.request("PATCH", f"/guilds/{gid}/roles", json=positions, reason="I9xy Cloner")
        return r.status_code in (200, 204)

    def create_channel(self, gid: str, payload: dict) -> dict | None:
        r = self.request("POST", f"/guilds/{gid}/channels", json=payload, reason="I9xy Cloner")
        if r.status_code in (200, 201) and isinstance(r.json(), dict):
            return r.json()
        return None

    def delete_channel(self, cid: str) -> bool:
        return self._ok(self.request("DELETE", f"/channels/{cid}", reason="I9xy Cloner"), 200, 204)

    def modify_channel(self, cid: str, payload: dict) -> bool:
        r = self.request("PATCH", f"/channels/{cid}", json=payload, reason="I9xy Cloner")
        return r.status_code == 200

    def reorder_channels(self, gid: str, positions: list) -> bool:
        r = self.request("PATCH", f"/guilds/{gid}/channels", json=positions, reason="I9xy Cloner")
        return r.status_code in (200, 204)

    def set_permissions(self, cid: str, oid: str, allow: str, deny: str) -> bool:
        payload = {"type": 0, "allow": str(allow), "deny": str(deny)}
        r = self.request("PUT", f"/channels/{cid}/permissions/{oid}", json=payload, reason="I9xy Cloner")
        return r.status_code in (200, 201, 204)

    def create_emoji(self, gid: str, name: str, image_data: str) -> bool:
        payload = {"name": name, "image": image_data}
        r = self.request("POST", f"/guilds/{gid}/emojis", json=payload, reason="I9xy Cloner")
        return r.status_code in (200, 201)

    def delete_emoji(self, gid: str, eid: str) -> bool:
        return self._ok(self.request("DELETE", f"/guilds/{gid}/emojis/{eid}", reason="I9xy Cloner"), 200, 204)

    def ban(self, gid: str, uid: str, reason: str | None = None) -> bool:
        payload = {"delete_message_seconds": 0}
        if reason:
            payload["reason"] = reason[:512]
        r = self.request("PUT", f"/guilds/{gid}/bans/{uid}", json=payload, reason="I9xy Cloner")
        return r.status_code in (200, 204)

    def remove_ban(self, gid: str, uid: str) -> bool:
        return self._ok(self.request("DELETE", f"/guilds/{gid}/bans/{uid}", reason="I9xy Cloner"), 200, 204)

    # -- transport ---------------------------------------------------------
    def request(self, method: str, path: str, *, reason: str | None = None, **kwargs) -> requests.Response:
        url = path if path.startswith("http") else f"{BASE}{path}"
        headers = dict(kwargs.pop("headers", {}))
        if reason:
            headers["X-Audit-Log-Reason"] = quote(reason, safe="")
        attempts = 0
        while True:
            r = self.session.request(method, url, timeout=30, headers=headers or None, **kwargs)
            if r.status_code != 429:
                return r
            try:
                delay = float(r.json().get("retry_after", 1.0))
            except Exception:
                delay = 1.0
            attempts += 1
            if attempts > MAX_RATE_LIMIT_RETRIES:
                return r
            time.sleep(delay + 0.1)

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _json_list(r: requests.Response) -> list:
        if r.status_code == 200:
            data = r.json()
            return data if isinstance(data, list) else []
        return []

    @staticmethod
    def _ok(r: requests.Response, *codes: int) -> bool:
        return r.status_code in codes

    @staticmethod
    def _raise(r: requests.Response) -> None:
        message = ""
        try:
            body = r.json()
            if isinstance(body, dict):
                message = str(body.get("message", ""))
        except Exception:
            pass
        raise DiscordError(r.status_code, message)
