"""Configuración central de la app, en el OneDrive de administración (vía Microsoft Graph):

    <central_folder>/Keys/TrendMicro.json              clientes: nombre, región y API key
    <central_folder>/PermisosRoles/GestorFirmasIPS.json usuarios: correo, rol y clientes permitidos

Nada de esto se guarda en el equipo: se lee al iniciar sesión y vive en memoria. Los cambios se
escriben con shared_store.update_json (sin pisar los de otro administrador) y cada archivo lleva en
`cambios` quién hizo qué. Las API keys nunca aparecen en ese registro ni en mensajes de error.

Alcance real: el filtro por usuario lo aplica la app. Quien tenga la credencial local
(config/auth_config.json) puede leer estos archivos por fuera de ella.
"""

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from src.auth_config import AuthConfig
from src.services import shared_store
from src.services.shared_store import SharedFileUnavailable, client_key

KEYS_FILE = "Keys/TrendMicro.json"
ROLES_FILE = "PermisosRoles/GestorFirmasIPS.json"
KEYS_LABEL = "la lista central de clientes"
ROLES_LABEL = "la lista central de usuarios"

FORMAT = 1
ADMIN = "admin"
USER = "usuario"
ALL_CLIENTS = "*"
MAX_CHANGES = 200
_WRITE_ATTEMPTS = 4
_SETTLE_SECONDS = 2

# Siempre entran, y como administradores: es la forma de recuperar el acceso si alguien los quita
# de la lista central.
FALLBACK_ADMIN_EMAILS = frozenset({
    "alvarosg@interlan.com.co",
    "diegosa@interlan.com.co",
})


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _location(file: str) -> tuple[str, str]:
    config = AuthConfig.load()
    if config is None:
        raise SharedFileUnavailable("Falta la credencial de la app (config/auth_config.json) o no es válida.")
    return f"{config.central_folder.strip('/')}/{file}", config.central_owner


def _check(data, list_key: str, fields: tuple, label: str) -> dict:
    """Valida la forma del archivo: si no se entiende, no se usa ni se sobrescribe."""
    if data is None:
        raise SharedFileUnavailable(f"No existe {label} en la carpeta central.")
    ok = (
        isinstance(data, dict) and data.get("formato") == FORMAT and isinstance(data.get(list_key), list)
        and all(isinstance(i, dict) and all(isinstance(i.get(f), str) and i[f] for f in fields) for i in data[list_key])
    )
    if not ok:
        raise SharedFileUnavailable(f"{label.capitalize()} tiene un formato que esta versión de la app no reconoce.")
    return data


def _read(file: str, label: str, check) -> dict:
    path, owner = _location(file)
    return check(shared_store.read_json(path, label, owner=owner))


def _update(file: str, label: str, check, change, by: str, action: str) -> dict:
    """Aplica `change(datos)` sobre lo recién leído y lo anota en `cambios`.

    SharePoint a veces acepta dos escrituras casi simultáneas hechas sobre la misma versión, y la
    segunda borra la primera sin dar error. Por eso, tras guardar se espera a que terminen las que
    estuvieran en vuelo y se comprueba que el cambio siga ahí; si no, se aplica otra vez."""
    path, owner = _location(file)
    change_id = uuid.uuid4().hex

    def mutate(data):
        data = check(data)
        change(data)
        entry = {
            "id": change_id, "fecha": datetime.now().isoformat(timespec="seconds"), "por": by, "accion": action,
        }
        data["cambios"] = [*data.get("cambios", []), entry][-MAX_CHANGES:]
        return data

    for _ in range(_WRITE_ATTEMPTS):
        shared_store.update_json(path, label, mutate, owner=owner)
        time.sleep(_SETTLE_SECONDS)
        try:
            data = check(shared_store.read_json(path, label, owner=owner))
        except SharedFileUnavailable as ex:
            raise SharedFileUnavailable(f"El cambio se envió, pero no se pudo comprobar que quedara guardado. {ex}") from ex
        if any(c.get("id") == change_id for c in data.get("cambios", [])):
            return data
    raise SharedFileUnavailable(f"Otros administradores están cambiando {label} al mismo tiempo. Inténtalo de nuevo.")


# -------------------------------------------------------------------- clientes (API keys)

def _check_keys(data) -> dict:
    return _check(data, "clientes", ("nombre", "region", "api_key"), KEYS_LABEL)


def read_clients() -> list[dict]:
    return _read(KEYS_FILE, KEYS_LABEL, _check_keys)["clientes"]


def save_client(name: str, api_key: str, region: str, by: str) -> list[dict]:
    """Crea el cliente o cambia su key y región (el nombre no distingue mayúsculas)."""
    def change(data):
        for client in data["clientes"]:
            if client_key(client["nombre"]) == client_key(name):
                client.update(api_key=api_key, region=region)
                return
        data["clientes"].append({"nombre": name, "region": region, "api_key": api_key})

    return _update(KEYS_FILE, KEYS_LABEL, _check_keys, change, by, f"Guardó el cliente {name} ({region})")["clientes"]


def delete_client(name: str, by: str) -> list[dict]:
    """Quita el cliente y su asignación a usuarios. La asignación va primero: si se quedara y luego
    se creara otro cliente con el mismo nombre, esos usuarios lo verían sin que nadie lo decidiera."""
    key = client_key(name)

    def unassign(data):
        for user in data["usuarios"]:
            user["clientes"] = [c for c in user.get("clientes", []) if client_key(c) != key]

    def change(data):
        data["clientes"] = [c for c in data["clientes"] if client_key(c["nombre"]) != key]

    _update(ROLES_FILE, ROLES_LABEL, _check_roles, unassign, by, f"Quitó el cliente {name} de todos los usuarios")
    return _update(KEYS_FILE, KEYS_LABEL, _check_keys, change, by, f"Eliminó el cliente {name}")["clientes"]


# -------------------------------------------------------------------- usuarios y roles

def _check_roles(data) -> dict:
    data = _check(data, "usuarios", ("correo", "rol"), ROLES_LABEL)
    for user in data["usuarios"]:
        clients = user.get("clientes", [])
        if not isinstance(clients, list) or not all(isinstance(c, str) for c in clients):
            raise SharedFileUnavailable(f"{ROLES_LABEL.capitalize()} tiene clientes mal escritos para {user['correo']}.")
    if not data.get("correo_remitente") or not data.get("dominio_permitido"):
        raise SharedFileUnavailable(f"A {ROLES_LABEL} le falta el correo remitente o el dominio permitido.")
    return data


@dataclass
class User:
    email: str
    role: str
    clients: list = field(default_factory=list)  # nombres, o [ALL_CLIENTS]

    @property
    def is_admin(self) -> bool:
        return self.role == ADMIN


class AccessList:
    """Quién puede entrar, con qué rol y a qué clientes."""

    def __init__(self, data: dict):
        self._set(data)

    @classmethod
    def load(cls) -> "AccessList":
        return cls(_read(ROLES_FILE, ROLES_LABEL, _check_roles))

    def _set(self, data: dict) -> None:
        self.sender_email: str = data["correo_remitente"]
        self.allowed_domain: str = data["dominio_permitido"].lower()
        self.users = [
            User(normalize_email(u["correo"]), u["rol"], list(u.get("clientes", []))) for u in data["usuarios"]
        ]

    def get(self, email: str) -> User | None:
        email = normalize_email(email)
        return next((u for u in self.users if u.email == email), None)

    def check_login(self, email: str) -> tuple[bool, str]:
        email = normalize_email(email)
        if email in FALLBACK_ADMIN_EMAILS:
            return True, ""
        if email.endswith(f"@{self.allowed_domain}") and self.get(email):
            return True, ""
        return False, "Este correo no está autorizado para usar la aplicación."

    def is_admin(self, email: str) -> bool:
        user = self.get(email)
        return normalize_email(email) in FALLBACK_ADMIN_EMAILS or bool(user and user.is_admin)

    def can_use(self, email: str, client_name: str) -> bool:
        if self.is_admin(email):
            return True
        user = self.get(email)
        if user is None:
            return False
        return ALL_CLIENTS in user.clients or client_key(client_name) in {client_key(c) for c in user.clients}

    def save_user(self, email: str, admin: bool, clients: list, by: str) -> None:
        """Crea el usuario o reemplaza su rol y sus clientes. Un administrador ve todos."""
        email = normalize_email(email)
        entry = {"correo": email, "rol": ADMIN if admin else USER, "clientes": [ALL_CLIENTS] if admin else list(clients)}

        def change(data):
            for user in data["usuarios"]:
                if normalize_email(user["correo"]) == email:
                    user.update(entry)
                    return
            data["usuarios"].append(entry)

        detail = "administrador" if admin else f"usuario, clientes: {', '.join(clients) or 'ninguno'}"
        self._set(_update(ROLES_FILE, ROLES_LABEL, _check_roles, change, by, f"Guardó a {email} ({detail})"))

    def remove_user(self, email: str, by: str) -> None:
        email = normalize_email(email)

        def change(data):
            data["usuarios"] = [u for u in data["usuarios"] if normalize_email(u["correo"]) != email]

        self._set(_update(ROLES_FILE, ROLES_LABEL, _check_roles, change, by, f"Eliminó a {email}"))
