"""Lectura común de dbIntrusion para las vistas basadas en eventos (8 · Intentos de intrusión,
9 · Top 5 reglas con más eventos, 10 · Top equipos, 11 · CVEs).

La columna "Reason" trae una de dos cosas:
- una regla IPS: "<identifier de 7 dígitos> - <nombre>" (p. ej. "1006856 - OpenSSL Client ...");
- un evento genérico del motor IPS, sin regla: "URI Path Depth Exceeded", "Invalid Traversal",
  "Unsupported Cipher"... En muchos meses son la mayoría (jun/jul-2026: 100 %), así que se
  tratan como un motivo más.
"""

import re
from dataclasses import dataclass
from datetime import date

from src.services.monthly.checklist_loader import ChecklistData, ChecklistError, Table
from src.services.monthly.views.common import FILIALES

SHEET = "dbIntrusion"
DATE_COLUMN = "Fecha log"

GENERIC_ID = "Genérico"
_RULE_RE = re.compile(r"^\s*(\d{7})\s*-\s*(.+?)\s*$")

# Descripciones en español de los eventos genéricos conocidos (las de reglas salen del catálogo).
GENERIC_DESCRIPTIONS = {
    "uri path depth exceeded": "La URL solicitada tiene más niveles de ruta de los permitidos; suele indicar "
                               "escaneos o intentos de evadir la inspección HTTP.",
    "invalid traversal": "Intento de recorrer directorios (../) en la URL para llegar a rutas fuera de lo permitido.",
    "unsupported cipher": "Conexión SSL/TLS con un cifrado que el motor IPS no puede inspeccionar.",
    "unsupported ssl version": "Conexión con una versión de SSL/TLS que el motor IPS no puede inspeccionar.",
    "insufficient memory": "El motor IPS no tuvo memoria suficiente para inspeccionar todo el tráfico de la conexión.",
    "memory allocation error": "El motor IPS no pudo reservar memoria para inspeccionar la conexión.",
}
GENERIC_FALLBACK = "Evento genérico del motor de Intrusion Prevention (no asociado a una regla específica)."


@dataclass(frozen=True)
class Reason:
    identifier: str  # identifier de la regla, o GENERIC_ID
    name: str

    @property
    def is_rule(self) -> bool:
        return self.identifier != GENERIC_ID


def parse_reason(text) -> Reason:
    text = str(text or "").strip()
    match = _RULE_RE.match(text)
    if match:
        return Reason(match.group(1), match.group(2))
    return Reason(GENERIC_ID, text or "Sin motivo")


def period_events(checklist: ChecklistData, start: date, end: date) -> Table:
    """Eventos del periodo de las filiales del informe (las mismas de la vista 8; otras, como
    Banistmo, no se cuentan)."""
    table = checklist.table(SHEET).filter_dates(DATE_COLUMN, start, end)
    bank_idx = table.index("Banco")
    allowed = {key.upper() for key, _ in FILIALES}
    rows = [row for row in table.rows if str(row[bank_idx] or "").strip().upper() in allowed]
    if not rows:
        raise ChecklistError(
            f"La hoja '{SHEET}' no tiene eventos de {', '.join(k for k, _ in FILIALES)} entre "
            f"{start.isoformat()} y {end.isoformat()}."
        )
    return Table(headers=table.headers, rows=rows)


def short_text(text: str, limit: int) -> str:
    """Recorta en el último espacio antes de `limit` y agrega '…'."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(".,;: ") + "…"


def format_int(value: int) -> str:
    return f"{value:,}".replace(",", ".")
