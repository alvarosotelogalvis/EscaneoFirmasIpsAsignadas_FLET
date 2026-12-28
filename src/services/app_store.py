"""Datos compartidos de la app (históricos de KPIs y de Vuln. Management), en el OneDrive de
administración: `<central_owner>:/Apps/BD_Apps/AppGestorFirmasIPS/` (cada app tiene allí su carpeta).

    informe_mensual/historial_kpis.json
    vuln_management/historial_vuln_management.json, csv/..., resultados/...

Las rutas de estas funciones son relativas a esa carpeta. Los usuarios no tienen permiso sobre ella:
todo pasa por la app, con su credencial de Microsoft Graph, así que un archivo se abre
descargándolo, no con un enlace web.
"""

from typing import Callable

from src.auth_config import AuthConfig
from src.services import shared_store, sharepoint
from src.services.shared_store import SharedFileUnavailable


def _location(path: str) -> tuple[str, str]:
    config = AuthConfig.load()
    if config is None:
        raise SharedFileUnavailable("Falta la credencial de la app (config/auth_config.json) o no es válida.")
    return f"{config.data_folder.strip('/')}/{path}", config.central_owner


def label(path: str) -> str:
    return sharepoint.label(*_location(path))


def exists(path: str) -> bool:
    return sharepoint.client().item(*_location(path)) is not None


def read_json(path: str, what: str):
    full, owner = _location(path)
    return shared_store.read_json(full, what, owner=owner)


def update_json(path: str, what: str, mutate: Callable[[object], object]):
    full, owner = _location(path)
    return shared_store.update_json(full, what, mutate, owner=owner)


def upload_new(path: str, content: bytes) -> None:
    """Sube un archivo que no debe existir todavía."""
    full, owner = _location(path)
    sharepoint.client().upload(full, content, create_only=True, owner=owner)


def download(path: str) -> bytes:
    downloaded = sharepoint.client().download(*_location(path))
    if downloaded is None:
        raise SharedFileUnavailable(f"Ya no existe {label(path)}.")
    return downloaded[0]


def delete(path: str) -> None:
    sharepoint.client().delete(*_location(path))


def is_empty(folder: str) -> bool:
    full, owner = _location(folder)
    return not sharepoint.client().user_children(owner, full)
