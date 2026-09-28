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

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from src.utils import secure_storage
from src.utils.paths import auth_config_file

# Clave usada únicamente para detectar si `authorized_users` o `admin_users` fueron editados a
# mano por fuera de la app (integridad, no cifrado): cada lista se concatena con esta clave y se
# hashea; el resultado se guarda en el propio auth_config.json (`users_hash` / `admin_hash`). Si
# alguien edita una lista sin saber que también debe regenerar su hash, el próximo login de
# cualquiera con ese rol queda bloqueado hasta que un admin lo revise. Como la clave vive en el
# código fuente (no en el JSON), no puede reconstruirse solo editando el archivo de texto plano.
INTEGRITY_KEY = "IPS551551ips551551+"

# Admins de emergencia hardcodeados en el código: se reconocen como admin siempre, sin importar
# el contenido o el estado de integridad de admin_users. Es la única forma de recuperar acceso de
# administrador si admin_hash queda corrupto (ver AuthConfig.check_login / is_admin) — sin esto,
# un admin_users manipulado dejaría a todo el mundo sin ningún admin capaz de arreglarlo.
FALLBACK_ADMIN_EMAILS = frozenset({
    "alvarosg@interlan.com.co",
    "diegosa@interlan.com.co",
})


def _compute_list_hash(items: list) -> str:
    normalized = sorted((u or "").strip().lower() for u in items)
    payload = INTEGRITY_KEY + "|".join(normalized)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class AuthConfig:
    tenant_id: str
    client_id: str
    client_secret: str
    sender_email: str
    allowed_domain: str = "interlan.com.co"
    authorized_users: list = field(default_factory=list)
    admin_users: list = field(default_factory=list)
    users_hash: str = ""
    admin_hash: str = ""
    users_integrity_ok: bool = True  # calculados en load(), no se persisten en el JSON
    admin_integrity_ok: bool = True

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
            config = cls(
                tenant_id=data["tenant_id"],
                client_id=data["client_id"],
                client_secret=data["client_secret"],
                sender_email=data["sender_email"],
                allowed_domain=data.get("allowed_domain", "interlan.com.co"),
                authorized_users=data.get("authorized_users", []),
                admin_users=data.get("admin_users", []),
                users_hash=data.get("users_hash", ""),
                admin_hash=data.get("admin_hash", ""),
            )
        except (KeyError, TypeError):
            return None

        needs_save = False
        expected_users_hash = _compute_list_hash(config.authorized_users)
        if not config.users_hash:
            # Primera vez con esta protección (o alguien reseteó el campo a propósito tras un
            # cambio legítimo de la lista): se adopta el estado actual como línea base confiable.
            config.users_hash = expected_users_hash
            config.users_integrity_ok = True
            needs_save = True
        else:
            config.users_integrity_ok = config.users_hash == expected_users_hash

        expected_admin_hash = _compute_list_hash(config.admin_users)
        if not config.admin_hash:
            config.admin_hash = expected_admin_hash
            config.admin_integrity_ok = True
            needs_save = True
        else:
            config.admin_integrity_ok = config.admin_hash == expected_admin_hash

        if needs_save:
            config.save()

        return config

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
                "users_hash": self.users_hash,
                "admin_hash": self.admin_hash,
            },
        )

    @staticmethod
    def _write_plain(path: Path, data: dict) -> None:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def is_authorized(self, email: str) -> bool:
        return self.check_login(email)[0]

    def is_admin(self, email: str) -> bool:
        email = (email or "").strip().lower()
        if email in FALLBACK_ADMIN_EMAILS:
            return True
        if not self.admin_integrity_ok:
            return False
        admins = {u.strip().lower() for u in self.admin_users}
        return email in admins

    def check_login(self, email: str) -> tuple[bool, str]:
        """Decide si `email` puede iniciar sesión, y con qué mensaje mostrar si no. Cada rol se
        valida contra su propia lista y su propio hash: un admin_hash corrupto solo bloquea a
        quienes están en admin_users (no a los usuarios normales), y viceversa. Los correos en
        FALLBACK_ADMIN_EMAILS siempre pasan, sin importar el estado de ningún hash — son el único
        camino para recuperar el acceso si alguna lista queda marcada como corrupta."""
        email = (email or "").strip().lower()
        if email in FALLBACK_ADMIN_EMAILS:
            return True, ""

        if not email.endswith(f"@{self.allowed_domain.lower()}"):
            return False, "Este correo no está autorizado para usar la aplicación."

        admins = {u.strip().lower() for u in self.admin_users}
        if email in admins:
            if not self.admin_integrity_ok:
                return False, (
                    "La lista de administradores fue modificada de forma no válida. "
                    "Contacta al administrador de la aplicación."
                )
            return True, ""

        users = {u.strip().lower() for u in self.authorized_users}
        if email in users:
            if not self.users_integrity_ok:
                return False, (
                    "La lista de usuarios autorizados fue modificada de forma no válida. "
                    "Contacta al administrador de la aplicación."
                )
            return True, ""

        return False, "Este correo no está autorizado para usar la aplicación."

    def _resync_hashes(self) -> None:
        self.users_hash = _compute_list_hash(self.authorized_users)
        self.admin_hash = _compute_list_hash(self.admin_users)
        self.users_integrity_ok = True
        self.admin_integrity_ok = True

    def add_or_update_user(self, email: str, make_admin: bool) -> None:
        """Da de alta `email` o le cambia el rol si ya existía. `authorized_users` y
        `admin_users` son mutuamente excluyentes: un correo vive en una sola de las dos listas a
        la vez, así que cambiar de rol lo MUEVE de lista en vez de dejarlo en ambas. Recalcula y
        persiste ambos hashes de integridad como parte del mismo cambio legítimo, así el próximo
        login no queda bloqueado por esto."""
        email = (email or "").strip().lower()
        self.authorized_users = [u for u in self.authorized_users if u.strip().lower() != email]
        self.admin_users = [u for u in self.admin_users if u.strip().lower() != email]

        if make_admin:
            self.admin_users.append(email)
        else:
            self.authorized_users.append(email)

        self._resync_hashes()
        self.save()

    def remove_user(self, email: str) -> None:
        """Elimina `email` de ambas listas de forma definitiva (esté donde esté) y recalcula los
        hashes de integridad."""
        email = (email or "").strip().lower()
        self.authorized_users = [u for u in self.authorized_users if u.strip().lower() != email]
        self.admin_users = [u for u in self.admin_users if u.strip().lower() != email]
        self._resync_hashes()
        self.save()
