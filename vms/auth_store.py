"""Lightweight local user & signed session store for VMS login."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Any


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return salt.hex(), dk.hex()


class AuthStore:
    """Manages hashed user credentials and HMAC-signed session tokens."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "users" in raw and "secret" in raw:
                    return raw
            except Exception:
                pass
        salt_hex, pw_hash = _hash_password("vms@2026")
        initial = {
            "secret": secrets.token_hex(32),
            "users": {
                "admin": {
                    "username": "admin",
                    "display_name": "Finance Admin",
                    "role": "Administrator",
                    "salt": salt_hex,
                    "password_hash": pw_hash,
                }
            },
        }
        self._save(initial)
        return initial

    def _save(self, payload: dict[str, Any] | None = None) -> None:
        target = payload if payload is not None else self.data
        self.path.write_text(json.dumps(target, indent=2), encoding="utf-8")

    def verify_user(self, username: str, password: str) -> dict[str, Any] | None:
        uname = (username or "").strip().lower()
        user = self.data.get("users", {}).get(uname)
        if not user:
            return None
        _, candidate_hash = _hash_password(password or "", user.get("salt"))
        if not hmac.compare_digest(candidate_hash, user.get("password_hash", "")):
            return None
        return {
            "username": user["username"],
            "display_name": user.get("display_name", user["username"]),
            "role": user.get("role", "User"),
        }

    def change_password(self, username: str, old_password: str, new_password: str) -> bool:
        if len(new_password or "") < 4:
            raise ValueError("New password must be at least 4 characters.")
        if not self.verify_user(username, old_password):
            return False
        uname = username.strip().lower()
        salt_hex, pw_hash = _hash_password(new_password)
        self.data["users"][uname]["salt"] = salt_hex
        self.data["users"][uname]["password_hash"] = pw_hash
        self._save()
        return True

    def sign_token(self, username: str) -> str:
        secret = self.data["secret"].encode("utf-8")
        nonce = secrets.token_hex(8)
        payload = f"{username.strip().lower()}:{nonce}"
        sig = hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}:{sig}"

    def verify_token(self, token: str | None) -> dict[str, Any] | None:
        if not token or token.count(":") != 2:
            return None
        uname, nonce, sig = token.split(":", 2)
        payload = f"{uname}:{nonce}"
        expected = hmac.new(self.data["secret"].encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        user = self.data.get("users", {}).get(uname)
        if not user:
            return None
        return {
            "username": user["username"],
            "display_name": user.get("display_name", user["username"]),
            "role": user.get("role", "User"),
        }
