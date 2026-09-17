"""Generación y verificación de códigos OTP de acceso, en memoria (sin persistir a disco)."""

import hashlib
import secrets
import time

OTP_TTL_SECONDS = 180
RESEND_COOLDOWN_SECONDS = 30
MAX_ATTEMPTS = 5


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class OtpManager:
    def __init__(self):
        self._entries = {}

    def generate(self, email: str) -> str:
        email = email.strip().lower()
        code = f"{secrets.randbelow(1_000_000):06d}"
        now = time.time()
        self._entries[email] = {
            "hash": _hash_code(code),
            "expires_at": now + OTP_TTL_SECONDS,
            "attempts": 0,
            "last_sent": now,
        }
        return code

    def can_resend(self, email: str) -> tuple:
        entry = self._entries.get(email.strip().lower())
        if not entry:
            return True, 0
        remaining = int(entry["last_sent"] + RESEND_COOLDOWN_SECONDS - time.time())
        if remaining <= 0:
            return True, 0
        return False, remaining

    def seconds_remaining(self, email: str) -> int:
        entry = self._entries.get(email.strip().lower())
        if not entry:
            return 0
        return max(0, int(entry["expires_at"] - time.time()))

    def verify(self, email: str, code: str) -> tuple:
        email = email.strip().lower()
        entry = self._entries.get(email)
        if not entry:
            return False, "No hay un código pendiente para este correo. Solicita uno nuevo."

        if time.time() > entry["expires_at"]:
            del self._entries[email]
            return False, "El código expiró. Solicita uno nuevo."

        if entry["attempts"] >= MAX_ATTEMPTS:
            del self._entries[email]
            return False, "Se superó el número de intentos permitidos. Solicita un nuevo código."

        if _hash_code((code or "").strip()) != entry["hash"]:
            entry["attempts"] += 1
            restantes = MAX_ATTEMPTS - entry["attempts"]
            if restantes <= 0:
                del self._entries[email]
                return False, "Se superó el número de intentos permitidos. Solicita un nuevo código."
            return False, f"Código incorrecto. Intentos restantes: {restantes}."

        del self._entries[email]
        return True, ""
