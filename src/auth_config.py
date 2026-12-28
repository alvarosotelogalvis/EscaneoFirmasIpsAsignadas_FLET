"""Credencial local de la app (config/auth_config.json): lo único secreto que queda en cada equipo.

Solo identifica a la app ante Microsoft Graph (tenant, client id y client secret). Con ella se lee la
configuración central (usuarios, roles, correo remitente y API keys de los clientes), que vive en
OneDrive: ver src/services/central_config.py.

El archivo nunca se versiona en git ni se incluye en la carpeta de distribución: se entrega aparte.
Se guarda en texto plano para poder copiarlo entre máquinas. Si lo dejó cifrado con DPAPI una versión
muy antigua de la app, se descifra una vez y se reescribe (src/utils/secure_storage.py).

`central_owner`, `central_folder` y `data_folder` son opcionales: permiten mover la configuración central
y los datos compartidos (src/services/app_store.py) sin publicar una versión nueva de la app.
"""

import json
from dataclasses import asdict, dataclass

from src.utils import secure_storage
from src.utils.paths import auth_config_file

DEFAULT_CENTRAL_OWNER = "alvarosg@interlan.com.co"
DEFAULT_CENTRAL_FOLDER = "Apps/ManagerApps"
DEFAULT_DATA_FOLDER = "Apps/BD_Apps/AppGestorFirmasIPS"


@dataclass
class AuthConfig:
    tenant_id: str
    client_id: str
    client_secret: str
    central_owner: str = DEFAULT_CENTRAL_OWNER
    central_folder: str = DEFAULT_CENTRAL_FOLDER
    data_folder: str = DEFAULT_DATA_FOLDER

    @classmethod
    def load(cls) -> "AuthConfig | None":
        path = auth_config_file()
        if not path.exists():
            return None

        raw_bytes = path.read_bytes()
        encrypted = False
        try:
            data = json.loads(raw_bytes.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            decrypted = secure_storage.try_decrypt(raw_bytes)
            if decrypted is None:
                return None
            encrypted = True
            try:
                data = json.loads(decrypted)
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None

        try:
            config = cls(
                tenant_id=data["tenant_id"],
                client_id=data["client_id"],
                client_secret=data["client_secret"],
                central_owner=data.get("central_owner") or DEFAULT_CENTRAL_OWNER,
                central_folder=data.get("central_folder") or DEFAULT_CENTRAL_FOLDER,
                data_folder=data.get("data_folder") or DEFAULT_DATA_FOLDER,
            )
        except (AttributeError, KeyError, TypeError):
            return None
        if not (config.tenant_id and config.client_id and config.client_secret):
            return None
        if encrypted:
            config.save()
        return config

    def save(self) -> None:
        data = asdict(self)
        if self.central_owner == DEFAULT_CENTRAL_OWNER:
            del data["central_owner"]
        if self.central_folder == DEFAULT_CENTRAL_FOLDER:
            del data["central_folder"]
        if self.data_folder == DEFAULT_DATA_FOLDER:
            del data["data_folder"]
        auth_config_file().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
