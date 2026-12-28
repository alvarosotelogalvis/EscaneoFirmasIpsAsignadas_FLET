"""Archivos JSON compartidos por el equipo en SharePoint (históricos del informe mensual y de Vuln.
Management), leídos y escritos directo con Microsoft Graph (src/services/sharepoint.py).

Como varios compañeros escriben el mismo archivo:
- si no se puede leer (sin conexión, sin permiso, JSON dañado) se levanta `SharedFileUnavailable`
  en vez de tratarlo como vacío, para no pisar los datos de todos;
- `update_json` lee el archivo con su versión (eTag), aplica el cambio y lo sube solo si nadie lo
  cambió entretanto; si otro lo cambió, vuelve a leer y aplica el cambio sobre lo nuevo.
"""

import json
import time
from typing import Callable

from src.services import sharepoint
from src.services.sharepoint import ConcurrencyConflict, SharePointUnavailable

# No se pudo leer o escribir un archivo compartido; el mensaje es para el usuario.
SharedFileUnavailable = SharePointUnavailable

_UPDATE_RETRIES = 6


def _parse(content: bytes, path: str, what: str, owner: str | None = None):
    try:
        return json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as ex:
        raise SharedFileUnavailable(
            f"{what.capitalize()} ({sharepoint.label(path, owner)}) está dañado y no se puede leer: {ex}. No se "
            "modificó, para no perder los datos del equipo."
        ) from ex


def read_json(path: str, what: str, owner: str | None = None):
    """Contenido del JSON en `path`, o None si aún no existe. `what`: cómo se llama en los
    mensajes ("el histórico de KPIs"). `owner`: el archivo está en el OneDrive de esa persona, no en la
    biblioteca del equipo."""
    downloaded = sharepoint.client().download(path, owner)
    return None if downloaded is None else _parse(downloaded[0], path, what, owner)


def update_json(path: str, what: str, mutate: Callable[[object], object], owner: str | None = None):
    """Lee `path` (None si no existe), aplica `mutate(datos) -> datos nuevos` y lo guarda sin pisar
    cambios ajenos. `mutate` puede llamarse más de una vez (si otro usuario escribió entretanto),
    siempre con los datos recién leídos; si devuelve None no se escribe nada. Devuelve lo guardado."""
    sp = sharepoint.client()
    for attempt in range(_UPDATE_RETRIES):
        downloaded = sp.download(path, owner)
        data, etag = (None, None) if downloaded is None else (_parse(downloaded[0], path, what, owner), downloaded[1])
        new_data = mutate(data)
        if new_data is None:
            return data
        content = json.dumps(new_data, indent=2, ensure_ascii=False).encode("utf-8")
        try:
            sp.upload(path, content, if_match=etag, create_only=etag is None, owner=owner)
            return new_data
        except ConcurrencyConflict:
            time.sleep(0.5 * (attempt + 1))
    raise SharedFileUnavailable(
        f"No se pudo guardar {what}: otros usuarios lo están modificando al mismo tiempo. Inténtalo de nuevo."
    )


def client_key(name: str) -> str:
    """Clave de un cliente en los archivos compartidos: cada usuario escribe el nombre en su propio
    clients.json, así que no se distinguen mayúsculas ni espacios de más ("Bancolombia" = "BANCOLOMBIA ")."""
    return " ".join(str(name).split()).casefold()
