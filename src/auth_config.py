"""Configuración de autenticación (tenant de Azure AD + lista blanca) persistida en
config/auth_config.json.

Este archivo nunca se versiona en git (ver .gitignore) y, igual que config/clients.json (ver
src/config.py), se guarda en **texto plano**, sin cifrar con DPAPI: así se puede editar/copiar
a mano entre máquinas sin depender de que quede atado a una cuenta de Windows. Aun así contiene
el client_secret del App Registration usado para enviar los correos con el OTP vía Microsoft
Graph, así que sigue siendo responsabilidad de quien lo distribuye mantener la carpeta config/
fuera de git y fuera de canales inseguros.

Si el archivo fue creado por una versión anterior de la app (cifrado con DPAPI, ver
src/utils/secure_storage.py), se descifra una única vez al leerlo y se reescribe de inmediato
en texto plano, migrándolo de forma transparente.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from src.utils import secure_storage
from src.utils.paths import auth_config_file


@dataclass
class AuthConfig:
    tenant_id: str
    client_id: str
    client_secret: str
    sender_email: str
    allowed_domain: str = "interlan.com.co"
    authorized_users: list = field(default_factory=list)
    admin_users: list = field(default_factory=list)

    @classmethod
    def load(cls) -> "AuthConfig | None":
        path = auth_config_file()
        if not path.exists():
            return None

        raw_bytes = path.read_bytes()
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            # Legado: el archivo quedó cifrado con DPAPI por una versión anterior de la app.
            # Se descifra una sola vez y se reescribe en texto plano para las próximas veces.
            decrypted = secure_storage.try_decrypt(raw_bytes)
            if decrypted is None:
                return None
            try:
                data = json.loads(decrypted)
            except json.JSONDecodeError:
                return None
            cls._write_plain(path, data)

        try:
            return cls(
                tenant_id=data["tenant_id"],
                client_id=data["client_id"],
                client_secret=data["client_secret"],
                sender_email=data["sender_email"],
                allowed_domain=data.get("allowed_domain", "interlan.com.co"),
                authorized_users=data.get("authorized_users", []),
                admin_users=data.get("admin_users", []),
            )
        except (KeyError, TypeError):
            return None

    def save(self) -> None:
        self._write_plain(
            auth_config_file(),
            {
                "tenant_id": self.tenant_id,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "sender_email": self.sender_email,
                "allowed_domain": self.allowed_domain,
                "authorized_users": self.authorized_users,
                "admin_users": self.admin_users,
            },
        )

    @staticmethod
    def _write_plain(path: Path, data: dict) -> None:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def is_authorized(self, email: str) -> bool:
        email = (email or "").strip().lower()
        if not email.endswith(f"@{self.allowed_domain.lower()}"):
            return False
        allowed = {u.strip().lower() for u in self.authorized_users}
        return email in allowed

    def is_admin(self, email: str) -> bool:
        email = (email or "").strip().lower()
        admins = {u.strip().lower() for u in self.admin_users}
        return email in admins
