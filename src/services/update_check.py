"""Aviso de versión nueva: revisa la carpeta de OneDrive desde donde se distribuye la app.

La carpeta tiene una subcarpeta por versión (AppV2.0.0, AppV2.1.0...). Se lee con Microsoft Graph
(mismas credenciales que SharePoint), así que funciona aunque el usuario no la tenga sincronizada;
para abrirla en el navegador sí necesita permiso sobre ella.

preparar_distribucion.py deja en cada subcarpeta un `version.json` con las novedades (de
CHANGELOG.md) y el tamaño total: mientras OneDrive no termine de subirla, no se anuncia. Una carpeta
creada a mano, sin `version.json`, se anuncia si tiene los archivos de `REQUIRED_ITEMS`.
"""

import json
import re
from dataclasses import dataclass

from src.services import sharepoint
from src.version import APP_VERSION

OWNER = "alvarosg@interlan.com.co"
FOLDER = "Apps/AppGestorFirmasIPS"
FOLDER_URL = (
    "https://interlan-my.sharepoint.com/my?id=%2Fpersonal%2Falvarosg%5Finterlan%5Fcom%5Fco%2FDocuments"
    "%2FApps%2FAppGestorFirmasIPS&viewid=a54dccbd%2D5d8b%2D4a11%2D992d%2Da10b733ca452"
    "&share=cgq7%5Frb3XCVtTJZWrhLFk5RSEgUDbhuWwNZXlWZiF2qqOhivKA"
)
VERSION_FOLDER_PREFIX = "AppV"
INFO_FILE = "version.json"
REQUIRED_ITEMS = {"gestorfirmasips.exe", "_internal", "assets", "config"}

_FOLDER_RE = re.compile(rf"{VERSION_FOLDER_PREFIX}(\d+)\.(\d+)\.(\d+)", re.IGNORECASE)


@dataclass
class Update:
    version: str
    mandatory: bool  # cambia el número mayor: todos deben actualizar
    notes: str  # Markdown; "" si la carpeta no trae version.json


def parse_version(text: str) -> tuple[int, int, int]:
    major, minor, patch = text.split(".")
    return int(major), int(minor), int(patch)


def find_update(current: str = APP_VERSION) -> Update | None:
    """La versión más alta ya disponible en la carpeta, si es más nueva que `current`; si no, None.
    Levanta SharePointUnavailable si no se puede consultar."""
    installed = parse_version(current)
    client = sharepoint.client()
    found = []
    for item in client.user_children(OWNER, FOLDER):
        match = _FOLDER_RE.fullmatch(item.get("name", ""))
        if match and "folder" in item:
            version = tuple(int(n) for n in match.groups())
            if version > installed:
                found.append((version, item))

    for version, folder in sorted(found, key=lambda f: f[0], reverse=True):
        path = f"{FOLDER}/{folder['name']}"
        items = {i.get("name", "").lower(): i for i in client.user_children(OWNER, path)}
        if not REQUIRED_ITEMS <= items.keys():
            continue
        notes = ""
        if INFO_FILE in items:
            info = json.loads(client.user_file(OWNER, f"{path}/{INFO_FILE}").decode("utf-8"))
            if sum(i.get("size", 0) for i in items.values()) < info.get("bytes", 0):
                continue  # OneDrive todavía la está subiendo
            notes = info.get("novedades", "")
        return Update(".".join(map(str, version)), version[0] > installed[0], notes)
    return None
