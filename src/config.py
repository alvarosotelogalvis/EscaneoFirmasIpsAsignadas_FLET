"""Gestión de clientes (nombre + API key + región) persistidos localmente en config/clients.json.

Este archivo nunca se versiona en git (ver .gitignore) y se guarda en **texto plano** (JSON sin
cifrar), a propósito, igual que config/auth_config.json (ver src/auth_config.py): así se puede
editar/copiar a mano entre máquinas sin depender de que quede atado a una cuenta de Windows.
Las API keys son secretos por cliente, así que sigue siendo responsabilidad de quien lo
distribuye mantener la carpeta config/ fuera de git y fuera de canales inseguros.

Si el archivo fue creado por una versión anterior de la app (cifrado con DPAPI, ver
src/utils/secure_storage.py), se descifra una única vez al leerlo y se reescribe de inmediato
en texto plano, migrándolo de forma transparente.
"""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from src.utils import secure_storage
from src.utils.paths import clients_file


@dataclass
class Client:
    name: str
    api_key: str
    region: str = "us-1"


@dataclass
class ClientStore:
    clients: list = field(default_factory=list)

    @classmethod
    def load(cls) -> "ClientStore":
        path = clients_file()
        if not path.exists():
            return cls(clients=[])

        raw_bytes = path.read_bytes()
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            # Legado: el archivo quedó cifrado con DPAPI por una versión anterior de la app.
            # Se descifra una sola vez y se reescribe en texto plano para las próximas veces.
            decrypted = secure_storage.try_decrypt(raw_bytes)
            if decrypted is None:
                return cls(clients=[])
            try:
                data = json.loads(decrypted)
            except json.JSONDecodeError:
                return cls(clients=[])
            cls._write_plain(path, data)

        try:
            return cls(clients=[Client(**item) for item in data])
        except TypeError:
            return cls(clients=[])

    def save(self) -> None:
        self._write_plain(clients_file(), [asdict(c) for c in self.clients])

    @staticmethod
    def _write_plain(path: Path, data) -> None:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def names(self) -> list:
        return [c.name for c in self.clients]

    def get(self, name: str) -> Client | None:
        return next((c for c in self.clients if c.name == name), None)

    def upsert(self, client: Client) -> None:
        existing = self.get(client.name)
        if existing:
            existing.api_key = client.api_key
            existing.region = client.region
        else:
            self.clients.append(client)
        self.save()

    def remove(self, name: str) -> None:
        self.clients = [c for c in self.clients if c.name != name]
        self.save()
