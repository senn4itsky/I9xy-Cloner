"""Clone + clear engine for I9xy Cloner.

Order matters: roles -> categories -> channels -> overwrites -> emojis -> bans.
Every step advances progress and checks the stop flag between items.
"""

from __future__ import annotations

import base64
import threading
from typing import Callable

import requests

from .api import DiscordAPI, DiscordError

TEXT_TYPES = {0, 5, 15}
VOICE_TYPES = {2, 13}
TYPE_LABEL = {0: "text", 2: "voice", 4: "category", 5: "announce", 13: "stage", 15: "forum"}

EMOJI_URL = "https://cdn.discordapp.com/emojis/{eid}.{ext}?size=128"
EMOJI_MAX_BYTES = 256 * 1024

LogFn = Callable[[str, str, str], None]     # (level, message, category)
ProgressFn = Callable[[int, int], None]     # (done, total)


class Stopped(Exception):
    """Raised when the user hits stop; unwinds the worker thread cleanly."""


class CloneEngine:
    OPTION_KEYS = (
        "name_icon", "categories", "text", "voice", "roles", "emojis", "bans",
        "del_channels", "del_roles", "del_emojis", "del_bans",
    )

    def __init__(self, api: DiscordAPI, log: LogFn, progress: ProgressFn, stop_event: threading.Event):
        self.api = api
        self.progress = progress
        self.stop_event = stop_event
        self.done = 0
        self.total = 1
        self.cat = "general"
        self._log_fn = log
        self.log = self._log_cat

    def _log_cat(self, level: str, message: str) -> None:
        self._log_fn(level, message, self.cat)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def run(self, source_id: str, target_id: str, opts: dict) -> None:
        o = {k: bool(opts.get(k, False)) for k in self.OPTION_KEYS}
        source_id, target_id = source_id.strip(), target_id.strip()

        wants_clone = any(o[k] for k in ("name_icon", "categories", "text", "voice", "roles", "emojis", "bans"))
        wants_clear = any(o[k] for k in ("del_channels", "del_roles", "del_emojis", "del_bans"))
        if not wants_clone and not wants_clear:
            self.log("warn", "Nothing selected. Pick what to clone or clear.")
            return

        self.log("accent", "FULL CLONE STARTED")
        self._check()

        # ---- pull everything up front so the progress bar can be honest --
        self.log("info", "Fetching target server")
        target_guild = self.api.guild(target_id)
        t_channels = self.api.channels(target_id)
        t_roles = self.api.roles(target_id)
        t_emojis = self.api.emojis(target_id) if o["del_emojis"] else []
        t_bans = self.api.bans(target_id) if o["del_bans"] else []

        src_guild = None
        s_roles: list = []
        s_channels: list = []
        s_emojis: list = []
        s_bans: list = []
        if wants_clone:
            self.log("info", "Fetching source server")
            src_guild = self.api.guild(source_id)
            # Roles are pulled even when role cloning is off: the overwrite
            # mapper needs the source role IDs to resolve into target ones.
            s_roles = self.api.roles(source_id)
            s_channels = self.api.channels(source_id) if (o["categories"] or o["text"] or o["voice"]) else []
            s_emojis = self.api.emojis(source_id) if o["emojis"] else []
            s_bans = self.api.bans(source_id) if o["bans"] else []

        # ---- count steps -------------------------------------------------
        clear_channels = len(t_channels) if o["del_channels"] else 0
        clear_roles = len(self._deletable_roles(t_roles, target_id)) if o["del_roles"] else 0
        clear_emojis = len(t_emojis) if o["del_emojis"] else 0
        clear_bans = len(t_bans) if o["del_bans"] else 0

        count_roles = len([r for r in s_roles if r.get("id") != source_id]) if o["roles"] else 0
        cats = [c for c in s_channels if c.get("type") == 4] if o["categories"] else []
        text_chs = [c for c in s_channels if c.get("type") in TEXT_TYPES] if o["text"] else []
        voice_chs = [c for c in s_channels if c.get("type") in VOICE_TYPES] if o["voice"] else []
        count_emojis = min(len(s_emojis), 50) if o["emojis"] else 0
        count_bans = len(s_bans) if o["bans"] else 0

        self.total = (
            clear_channels + clear_roles + clear_emojis + clear_bans
            + (1 if o["name_icon"] else 0)
            + count_roles + len(cats) + len(text_chs) + len(voice_chs)
            + (1 if o["roles"] else 0)                      # role position sync
            + count_emojis + count_bans
            + (1 if (cats or text_chs or voice_chs) else 0)  # channel position sync
            + 1
        )
        self.done = 0
        self._tick()

        # ---- clear phase -------------------------------------------------
        if wants_clear:
            self.log("accent", "Clearing target server")
            self._clear_channels(t_channels, o)
            self._clear_roles(t_roles, target_id, o)
            self._clear_emojis(t_emojis, target_id, o)
            self._clear_bans(t_bans, target_id, o)

        if not wants_clone:
            self._finish()
            return

        # ---- clone phase -------------------------------------------------
        self.log("info", f"Source: {src_guild.get('name', source_id)}  |  "
                         f"Roles: {len(s_roles)}  Ch: {len(s_channels)}  "
                         f"Emj: {len(s_emojis)}  Bans: {len(s_bans)}")

        role_map = self._clone_roles(s_roles, source_id, target_id, o)
        cat_map = self._clone_categories(cats, target_id, role_map, source_id, o)
        channel_map = self._clone_channels(text_chs, voice_chs, cats, cat_map, role_map, source_id, target_id, o)

        if o["name_icon"]:
            self._clone_identity(src_guild, target_id)

        if o["emojis"] and s_emojis:
            self._clone_emojis(s_emojis, target_id)

        if o["bans"] and s_bans:
            self._clone_bans(s_bans, target_id)

        self._sync_channel_positions(s_channels, channel_map, cat_map, target_id)
        self._finish()

    # ------------------------------------------------------------------
    # Steps / logging
    # ------------------------------------------------------------------
    def _tick(self, message: str | None = None, level: str = "info") -> None:
        self.done += 1
        if message:
            self.log(level, message)
        self.progress(min(self.done, self.total), self.total)

    def _check(self) -> None:
        if self.stop_event.is_set():
            raise Stopped()

    def _finish(self) -> None:
        self.cat = "general"
        self.log("success", "CLONE COMPLETE")
        self.progress(self.total, self.total)

    # ------------------------------------------------------------------
    # Role cloning
    # ------------------------------------------------------------------
    @staticmethod
    def _deletable_roles(roles: list, gid: str) -> list:
        return [r for r in roles if r.get("id") != gid and not r.get("managed")]

    def _clone_roles(self, src_roles: list, source_id: str, target_id: str, o: dict) -> dict:
        role_map = {source_id: target_id}  # @everyone -> @everyone
        if not o["roles"]:
            return role_map

        self.cat = "roles"
        self.log("info", "Cloning roles")
        created: list[tuple[dict, str]] = []
        for role in sorted(src_roles, key=lambda r: int(r.get("position", 0))):
            self._check()
            if role.get("id") == source_id:
                continue
            payload = {
                "name": (role.get("name") or "role")[:100],
                "color": int(role.get("color", 0)),
                "hoist": bool(role.get("hoist")),
                "mentionable": bool(role.get("mentionable")),
                "permissions": str(role.get("permissions", "0")),
            }
            try:
                new_role = self.api.create_role(target_id, payload)
            except DiscordError as exc:
                self.log("warn", f"! Role failed: {payload['name']} ({exc.status})")
                new_role = None
            if new_role:
                role_map[role["id"]] = new_role["id"]
                created.append((role, new_role["id"]))
                self._tick(f"+ Role: {payload['name']}", "ok")
            else:
                self._tick(f"! Role failed: {payload['name']}", "warn")

        if created:
            self._check()
            positions = [
                {"id": rid, "position": int(role.get("position", 0))}
                for role, rid in created
                if role.get("position") is not None
            ]
            if positions and self.api.reorder_roles(target_id, positions):
                self._tick("Role positions synced", "ok")
            else:
                self._tick("! Could not sync role positions (permissions?)", "warn")
        else:
            self._tick()  # keep the progress total honest when every role failed
        return role_map

    # ------------------------------------------------------------------
    # Category / channel cloning
    # ------------------------------------------------------------------
    def _channel_payload(self, ch: dict, parent_id: str | None) -> dict:
        ctype = int(ch.get("type", 0))
        payload: dict = {"name": (ch.get("name") or "channel")[:100], "type": ctype}
        if parent_id:
            payload["parent_id"] = parent_id
        if ctype in TEXT_TYPES:
            if ch.get("topic"):
                payload["topic"] = ch["topic"][:1024]
            if ch.get("nsfw"):
                payload["nsfw"] = True
            if ch.get("rate_limit_per_user"):
                payload["rate_limit_per_user"] = int(ch["rate_limit_per_user"])
        if ctype in VOICE_TYPES:
            if ch.get("bitrate"):
                payload["bitrate"] = int(ch["bitrate"])
            if ch.get("user_limit"):
                payload["user_limit"] = int(ch["user_limit"])
            if ch.get("nsfw"):
                payload["nsfw"] = True
        return payload

    def _clone_categories(self, cats: list, target_id: str, role_map: dict, source_id: str, o: dict) -> dict:
        cat_map: dict[str, str] = {}
        if not cats:
            return cat_map
        self.cat = "channels"
        self.log("info", "Cloning categories")
        for cat in sorted(cats, key=lambda c: int(c.get("position", 0))):
            self._check()
            payload = self._channel_payload(cat, None)
            try:
                new_cat = self.api.create_channel(target_id, payload)
            except DiscordError as exc:
                self.log("warn", f"! Category failed: {payload['name']} ({exc.status})")
                new_cat = None
            if new_cat:
                cat_map[cat["id"]] = new_cat["id"]
                self._apply_overwrites(new_cat["id"], cat, role_map)
                self._tick(f"+ Category: {payload['name']}", "ok")
            else:
                self._tick(f"! Category failed: {payload['name']}", "warn")
        return cat_map

    def _clone_channels(self, text_chs: list, voice_chs: list, cats: list, cat_map: dict,
                        role_map: dict, source_id: str, target_id: str, o: dict) -> dict:
        channel_map: dict[str, str] = {}
        if not text_chs and not voice_chs:
            return channel_map
        self.cat = "channels"
        self.log("info", "Cloning channels")
        for ch in sorted(text_chs + voice_chs, key=lambda c: int(c.get("position", 0))):
            self._check()
            parent = ch.get("parent_id")
            parent_id = cat_map.get(parent) if parent else None
            payload = self._channel_payload(ch, parent_id)
            try:
                new_ch = self.api.create_channel(target_id, payload)
            except DiscordError as exc:
                self.log("warn", f"! {TYPE_LABEL.get(int(ch.get('type', 0)), '?')} #{payload['name']} failed: {exc.status}")
                new_ch = None
            if new_ch:
                channel_map[ch["id"]] = new_ch["id"]
                self._apply_overwrites(new_ch["id"], ch, role_map)
                label = TYPE_LABEL.get(int(ch.get("type", 0)), "channel")
                self._tick(f"+ {label}: #{payload['name']}", "ok")
            else:
                self._tick(f"! #{payload['name']} failed", "warn")
        return channel_map

    def _apply_overwrites(self, channel_id: str, src_channel: dict, role_map: dict) -> None:
        for ow in src_channel.get("permission_overwrites", []) or []:
            if int(ow.get("type", 0)) != 0:
                continue  # member-specific overwrites do not transfer
            mapped = role_map.get(ow.get("id"))
            if not mapped:
                continue
            try:
                self.api.set_permissions(channel_id, mapped, ow.get("allow", "0"), ow.get("deny", "0"))
            except DiscordError:
                pass

    def _sync_channel_positions(self, src_channels: list, channel_map: dict, cat_map: dict, target_id: str) -> None:
        self._check()
        self.cat = "channels"
        positions = []
        for ch in sorted(src_channels, key=lambda c: int(c.get("position", 0))):
            mapped = channel_map.get(ch["id"]) or cat_map.get(ch["id"])
            if mapped:
                positions.append({"id": mapped, "position": int(ch.get("position", 0))})
        if positions and self.api.reorder_channels(target_id, positions):
            self._tick("Channel positions synced", "ok")
        elif positions:
            self._tick("! Could not sync channel positions", "warn")
        else:
            self._tick()

    # ------------------------------------------------------------------
    # Identity / emojis / bans
    # ------------------------------------------------------------------
    def _clone_identity(self, src_guild: dict, target_id: str) -> None:
        self._check()
        self.cat = "general"
        payload: dict = {"name": (src_guild.get("name") or "server")[:100]}
        icon_hash = src_guild.get("icon")
        if icon_hash:
            url = f"https://cdn.discordapp.com/icons/{src_guild['id']}/{icon_hash}.png?size=1024"
            try:
                r = requests.get(url, timeout=30)
                if r.status_code == 200 and len(r.content) < 1024 * 1024:
                    payload["icon"] = "data:image/png;base64," + base64.b64encode(r.content).decode()
            except Exception:
                pass
        if self.api.modify_guild(target_id, payload):
            self._tick("Cloned Server name" + (" & icon" if "icon" in payload else ""), "ok")
        else:
            self._tick("! Could not clone server name (permissions?)", "warn")

    def _clone_emojis(self, src_emojis: list, target_id: str) -> None:
        self.cat = "emojis"
        self.log("info", "Cloning emojis")
        for emoji in src_emojis[:50]:
            self._check()
            ext = "gif" if emoji.get("animated") else "png"
            url = EMOJI_URL.format(eid=emoji["id"], ext=ext)
            try:
                r = requests.get(url, timeout=30)
                if r.status_code != 200:
                    self._tick(f"! Download failed: {emoji.get('name')}", "warn")
                    continue
                if len(r.content) > EMOJI_MAX_BYTES:
                    self._tick(f"! Emoji too large: {emoji.get('name')}", "warn")
                    continue
                data = f"data:image/{ext};base64," + base64.b64encode(r.content).decode()
                if self.api.create_emoji(target_id, emoji.get("name") or "emoji", data):
                    self._tick(f"+ Emoji: {emoji.get('name')}", "ok")
                else:
                    self._tick(f"! Emoji limit: {emoji.get('name')}", "warn")
            except Exception:
                self._tick(f"! Emoji failed: {emoji.get('name')}", "warn")

    def _clone_bans(self, bans: list, target_id: str) -> None:
        self.cat = "bans"
        self.log("info", "Cloning bans")
        for entry in bans:
            self._check()
            user = entry.get("user", {})
            uid = user.get("id")
            if not uid:
                self._tick()
                continue
            name = user.get("global_name") or user.get("username") or uid
            if self.api.ban(target_id, uid, entry.get("reason")):
                self._tick(f"+ Banned: {name}", "ok")
            else:
                self._tick(f"! Ban failed: {name}", "warn")

    # ------------------------------------------------------------------
    # Clear phase
    # ------------------------------------------------------------------
    def _clear_channels(self, channels: list, o: dict) -> None:
        if not o["del_channels"]:
            return
        self.cat = "channels"
        for ch in channels:
            self._check()
            name = ch.get("name", ch.get("id", "?"))
            if self.api.delete_channel(ch["id"]):
                self._tick(f"- Channel: #{name}", "warn")
            else:
                self._tick(f"! Delete failed: #{name}", "warn")

    def _clear_roles(self, roles: list, target_id: str, o: dict) -> None:
        if not o["del_roles"]:
            return
        self.cat = "roles"
        for role in self._deletable_roles(roles, target_id):
            self._check()
            name = role.get("name", "?")
            if self.api.delete_role(target_id, role["id"]):
                self._tick(f"- Role: {name}", "warn")
            else:
                self._tick(f"! Delete failed: {name}", "warn")

    def _clear_emojis(self, emojis: list, target_id: str, o: dict) -> None:
        if not o["del_emojis"]:
            return
        self.cat = "emojis"
        for emoji in emojis:
            self._check()
            if self.api.delete_emoji(target_id, emoji["id"]):
                self._tick(f"- Emoji: {emoji.get('name')}", "warn")
            else:
                self._tick(f"! Delete failed: {emoji.get('name')}", "warn")

    def _clear_bans(self, bans: list, target_id: str, o: dict) -> None:
        if not o["del_bans"]:
            return
        self.cat = "bans"
        for entry in bans:
            self._check()
            uid = entry.get("user", {}).get("id")
            if not uid:
                self._tick()
                continue
            if self.api.remove_ban(target_id, uid):
                self._tick("- Unbanned user", "warn")
            else:
                self._tick("! Unban failed", "warn")
