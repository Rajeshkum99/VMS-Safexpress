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

    def update_credentials(
        self,
        username: str,
        old_password: str,
        new_username: str = "",
        new_password: str = "",
    ) -> dict[str, Any] | None:
        """Verify current password, then update User ID and/or password."""
        cur_uname = (username or "").strip().lower()
        if not self.verify_user(cur_uname, old_password):
            return None

        target_uname = (new_username or "").strip().lower() or cur_uname
        if len(target_uname) < 2:
            raise ValueError("User ID must be at least 2 characters.")
        if ":" in target_uname or " " in target_uname:
            raise ValueError("User ID cannot contain spaces or colons.")
        if target_uname != cur_uname and target_uname in self.data.get("users", {}):
            raise ValueError(f"User ID '{target_uname}' already exists.")

        user_obj = dict(self.data["users"][cur_uname])
        if new_password:
            if len(new_password) < 4:
                raise ValueError("New password must be at least 4 characters.")
            salt_hex, pw_hash = _hash_password(new_password)
            user_obj["salt"] = salt_hex
            user_obj["password_hash"] = pw_hash
        elif target_uname == cur_uname:
            raise ValueError("Enter a new User ID or a new Password to update.")

        user_obj["username"] = target_uname
        if target_uname != cur_uname:
            del self.data["users"][cur_uname]
        self.data["users"][target_uname] = user_obj
        self._save()
        return {
            "username": user_obj["username"],
            "display_name": user_obj.get("display_name", user_obj["username"]),
            "role": user_obj.get("role", "User"),
        }

    def change_password(self, username: str, old_password: str, new_password: str) -> bool:
        if len(new_password or "") < 4:
            raise ValueError("New password must be at least 4 characters.")
        res = self.update_credentials(username, old_password, new_password=new_password)
        return res is not None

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
