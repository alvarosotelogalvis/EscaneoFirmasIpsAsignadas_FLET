"""Acceso a archivos de SharePoint y OneDrive vía Microsoft Graph.

Toda la información compartida (configuración central, histórico de KPIs, histórico de Vuln.
Management y sus archivos) se lee y escribe así, nunca en una copia local sincronizada. Hoy vive en el
OneDrive de administración (parámetro `owner`; ver central_config.py y app_store.py). De la biblioteca
del equipo solo se lee el histórico del portal anterior.

Usa las mismas credenciales del App Registration que envía el OTP (config/auth_config.json, flujo
client credentials). La app tiene permiso de aplicación `Sites.ReadWrite.All` sobre Graph.

Sin `owner`, las rutas son relativas a la raíz de la biblioteca "Documentos" del sitio `SITE`.

Concurrencia: `upload(..., if_match=eTag)` solo escribe si nadie cambió el archivo desde que se
leyó (si no, `ConcurrencyConflict`), y `create_only=True` solo si aún no existe. Con eso
src/services/shared_store.py hace "leer, cambiar, escribir" sin perder lo que guardó otro compañero.
"""

import threading
import time
from pathlib import Path
from urllib.parse import quote

import msal
import requests

from src.auth_config import AuthConfig

GRAPH = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE = ["https://graph.microsoft.com/.default"]
# Sitio "Linea TrendMicro" (https://interlan.sharepoint.com/sites/csa/seguridad/trendmicro).
SITE = "interlan.sharepoint.com:/sites/csa/seguridad/trendmicro"
SITE_LABEL = "SharePoint · Linea TrendMicro › Documentos"
# Carpeta del portal original del informe mensual.
TEAM_FOLDER = "Key_pass/AlvaroSotelo/PYTHON_AutInformeMensualWSPBancolombia"

TIMEOUT = (15, 300)
_RETRIES = 4


class SharePointUnavailable(ValueError):
    """No se pudo leer o escribir en SharePoint; el mensaje es para el usuario."""


class ConcurrencyConflict(SharePointUnavailable):
    """Otro usuario cambió (o creó) el archivo entre la lectura y la escritura."""


def label(path: str, owner: str | None = None) -> str:
    """Ruta legible para mensajes: "SharePoint · Linea TrendMicro › Documentos › Key_pass › ..."."""
    return f"{f'OneDrive de {owner}' if owner else SITE_LABEL} › {' › '.join(path.split('/'))}"


class SharePoint:
    def __init__(self):
        config = AuthConfig.load()
        if config is None:
            raise SharePointUnavailable(
                "Faltan las credenciales de Microsoft Graph (tenant, client id y secret) en "
                "config/auth_config.json; sin ellas no se puede acceder a SharePoint."
            )
        self._app = msal.ConfidentialClientApplication(
            config.client_id,
            authority=f"https://login.microsoftonline.com/{config.tenant_id}",
            client_credential=config.client_secret,
        )
        self._lock = threading.Lock()
        self._drive_url: str | None = None

    # ------------------------------------------------------------ HTTP

    def _token(self) -> str:
        with self._lock:
            result = self._app.acquire_token_for_client(scopes=GRAPH_SCOPE)
        if "access_token" not in result:
            raise SharePointUnavailable(
                f"No se pudo obtener acceso a Microsoft Graph ({result.get('error', 'error')}): "
                f"{result.get('error_description', 'sin detalle')}"
            )
        return result["access_token"]

    def _request(self, method: str, url: str, *, ok=(200,), allow=(), headers=None, **kwargs) -> requests.Response:
        """Petición a Graph con reintentos ante red caída, 429 y 5xx. Devuelve la respuesta si su
        código está en `ok` o `allow`; si no, levanta SharePointUnavailable."""
        last_error = ""
        for attempt in range(_RETRIES):
            try:
                response = requests.request(
                    method, url, headers={"Authorization": f"Bearer {self._token()}", **(headers or {})},
                    timeout=TIMEOUT, **kwargs,
                )
            except requests.RequestException as ex:
                last_error = f"sin conexión ({ex})"
                time.sleep(2 ** attempt)
                continue
            if response.status_code in ok or response.status_code in allow:
                return response
            if response.status_code == 429 or response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                time.sleep(float(response.headers.get("Retry-After", 2 ** attempt)))
                continue
            if response.status_code in (401, 403):
                raise SharePointUnavailable(
                    f"La app no tiene acceso a SharePoint (HTTP {response.status_code}). Revisa el permiso "
                    "Sites.ReadWrite.All del App Registration."
                )
            raise SharePointUnavailable(f"SharePoint respondió HTTP {response.status_code}: {response.text[:300]}")
        raise SharePointUnavailable(f"No se pudo conectar con SharePoint: {last_error}.")

    def _drive(self) -> str:
        if self._drive_url is None:
            site = self._request("GET", f"{GRAPH}/sites/{SITE}").json()
            self._drive_url = f"{GRAPH}/sites/{site['id']}/drive"
        return self._drive_url

    def _item_url(self, path: str, owner: str | None = None) -> str:
        if owner:
            return self._user_item_url(owner, path)
        return f"{self._drive()}/root:/{quote(path.strip('/'), safe='/')}"

    # ------------------------------------------------------------ operaciones
    # Con `owner`, item/download/upload/delete trabajan sobre el OneDrive de esa persona en vez de la
    # biblioteca del equipo.

    def item(self, path: str, owner: str | None = None) -> dict | None:
        """Metadatos del archivo o carpeta (eTag, size, lastModifiedDateTime, webUrl...), o None si no existe."""
        response = self._request("GET", self._item_url(path, owner), allow=(404,))
        return None if response.status_code == 404 else response.json()

    def download(self, path: str, owner: str | None = None) -> tuple[bytes, str] | None:
        """(contenido, eTag) del archivo, o None si no existe."""
        meta = self.item(path, owner)
        if meta is None:
            return None
        # downloadUrl ya viene autenticada (y temporal): no lleva el token de Graph.
        try:
            response = requests.get(meta["@microsoft.graph.downloadUrl"], timeout=TIMEOUT)
            response.raise_for_status()
        except requests.RequestException as ex:
            # Sin el detalle de `ex`: trae la URL temporal, que da acceso al archivo sin credenciales.
            raise SharePointUnavailable(
                f"No se pudo descargar {label(path, owner)} ({type(ex).__name__})."
            ) from None
        return response.content, meta["eTag"]

    def download_to(self, path: str, destination: Path, chunk_size: int = 1 << 20) -> dict:
        """Descarga un archivo grande a `destination` sin cargarlo en memoria. Devuelve sus metadatos."""
        meta = self.item(path)
        if meta is None:
            raise SharePointUnavailable(f"No existe en SharePoint: {label(path)}")
        try:
            with requests.get(meta["@microsoft.graph.downloadUrl"], stream=True, timeout=TIMEOUT) as response:
                response.raise_for_status()
                with destination.open("wb") as f:
                    for chunk in response.iter_content(chunk_size):
                        f.write(chunk)
        except requests.RequestException as ex:
            raise SharePointUnavailable(f"No se pudo descargar {label(path)}: {ex}") from ex
        return meta

    def upload(
        self, path: str, content: bytes, *, if_match: str | None = None, create_only: bool = False,
        owner: str | None = None,
    ) -> dict:
        """Sube `content` a `path` (crea las carpetas que falten). Con `if_match` solo si el archivo
        sigue en esa versión; con `create_only` solo si no existe. Si no, ConcurrencyConflict."""
        url = self._item_url(path, owner) + ":/content"
        headers = {"Content-Type": "application/octet-stream"}
        if if_match:
            headers["If-Match"] = if_match
        if create_only:
            url += "?@microsoft.graph.conflictBehavior=fail"
        response = self._request("PUT", url, ok=(200, 201), allow=(409, 412), headers=headers, data=content)
        if response.status_code in (409, 412):
            raise ConcurrencyConflict(f"Otro usuario modificó {label(path, owner)} al mismo tiempo.")
        return response.json()

    def delete(self, path: str, owner: str | None = None) -> None:
        """Borra el archivo o carpeta (no falla si ya no existe)."""
        self._request("DELETE", self._item_url(path, owner), ok=(204,), allow=(404,))

    def children(self, path: str) -> list[dict]:
        response = self._request("GET", self._item_url(path) + ":/children", allow=(404,))
        return [] if response.status_code == 404 else response.json().get("value", [])

    # ------------------------------------------------------------ OneDrive de un usuario

    @staticmethod
    def _user_item_url(owner: str, path: str) -> str:
        return f"{GRAPH}/users/{quote(owner)}/drive/root:/{quote(path.strip('/'), safe='/')}"

    def user_children(self, owner: str, path: str) -> list[dict]:
        """Contenido de una carpeta del OneDrive de `owner` ([] si no existe)."""
        response = self._request("GET", self._user_item_url(owner, path) + ":/children", allow=(404,))
        return [] if response.status_code == 404 else response.json().get("value", [])

    def user_file(self, owner: str, path: str) -> bytes:
        return self._request("GET", self._user_item_url(owner, path) + ":/content").content


_client: SharePoint | None = None
_client_lock = threading.Lock()


def client() -> SharePoint:
    """Cliente compartido (el token y el id de la biblioteca se reutilizan entre llamadas)."""
    global _client
    with _client_lock:
        if _client is None:
            _client = SharePoint()
        return _client


def reset() -> None:
    """Descarta el cliente compartido, para que el siguiente use la credencial recién guardada."""
    global _client
    with _client_lock:
        _client = None
