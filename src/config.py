"""Clientes de la sesión (nombre + API key + región), leídos de la configuración central.

Solo quedan en memoria, y solo los que el usuario tiene asignados. Ver
src/services/central_config.py, que es quien los lee y los escribe.
"""

import json
from dataclasses import dataclass

from src.auth_config import AuthConfig
from src.services import central_config
from src.services.central_config import AccessList
from src.services.shared_store import client_key
from src.utils.paths import auth_config_file, clients_file, is_dev_environment


@dataclass
class Client:
    name: str
    api_key: str
    region: str = "us-1"

    def __repr__(self) -> str:  # la key no debe salir en un log ni en un error
        return f"Client({self.name!r}, {self.region!r})"


class ClientStore:
    def __init__(self, access: AccessList, email: str, entries: list[dict]):
        self._access = access
        self._email = email
        self._set(entries)

    @classmethod
    def load(cls, access: AccessList, email: str) -> "ClientStore":
        return cls(access, email, central_config.read_clients())

    def _set(self, entries: list[dict]) -> None:
        self._central_names = {client_key(e["nombre"]) for e in entries}
        self.clients = [
            Client(e["nombre"], e["api_key"], e["region"]) for e in entries if self._access.can_use(self._email, e["nombre"])
        ]

    def names(self) -> list:
        return [c.name for c in self.clients]

    def get(self, name: str) -> Client | None:
        return next((c for c in self.clients if c.name == name), None)

    def upsert(self, client: Client) -> None:
        self._set(central_config.save_client(client.name, client.api_key, client.region, self._email))

    def remove(self, name: str) -> None:
        self._set(central_config.delete_client(name, self._email))

    def clean_local_secrets(self) -> str:
        """Al actualizar desde la 2.x quedan junto al .exe las API keys y las listas de usuarios:
        se borran, porque ya están en la configuración central. Un clients.json con algún cliente que
        no esté allí se conserva. Devuelve un aviso, o "". En desarrollo no toca nada."""
        if is_dev_environment():
            return ""
        path = auth_config_file()
        if set(json.loads(path.read_text(encoding="utf-8-sig"))) & {"authorized_users", "admin_users", "sender_email"}:
            AuthConfig.load().save()
        old = clients_file()
        if not old.exists():
            return ""
        try:
            names = [c["name"] for c in json.loads(old.read_text(encoding="utf-8-sig"))]
        except (ValueError, KeyError, TypeError):
            return "Hay un config/clients.json de una versión anterior que no se pudo leer. Ya no se usa: puedes borrarlo."
        missing = [n for n in names if client_key(n) not in self._central_names]
        if missing:
            return (
                f"config/clients.json tiene clientes que no están en la lista central ({', '.join(missing)}). Ya no se "
                "usa: pide a un administrador que los agregue y luego borra el archivo."
            )
        old.unlink()
        return "Se borraron las API keys que la versión anterior guardaba en este equipo."
