"""Vista 8 — Intentos de intrusión.

Portada de ModuloConstruirVistaIntentosIntrusion del portal original. Por filial cuenta los
eventos de dbIntrusion del periodo, cuántos son Critical/High y cuántos tienen Action = "Reset"; reemplaza el `const data = [...]` del <script> de 8ComponentesIPSV3.html, que
dibuja una tarjeta por filial.

A diferencia de dbComputer, aquí cada fila es un evento, así que se cuentan todas las del periodo
(no se usa `latest_snapshot`).

Diferencias con el original:
- Siempre las filiales de `FILIALES` en orden fijo (una en 0 si no tuvo eventos); el original
  ocultaba las que no tenían eventos y ordenaba por total. Otras filiales del Excel (p. ej.
  Banistmo) no se cuentan: la plantilla tiene colores solo para 3 tarjetas.
- Los porcentajes de una tarjeta en 0 se muestran como 0.0% (el original daba NaN%).
- La columna de severidad se acepta como "Serveridad" (checklist real) o "Severidad".
- "Con reset" cuenta todos los eventos con Action = "Reset", sin importar la severidad (decisión
  del usuario). El original solo contaba los Critical/High, pero en el checklist real la severidad
  viene como "Severidad desconocida" o "0", así que siempre daba 0; casi todos los eventos son
  Reset, por lo que suele coincidir con el total.

Revisable (ver review.py): total, críticos/altos y con reset por filial; los % se recalculan.
"""

import json
import re
from datetime import date

from src.config import Client
from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData, ChecklistError
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.views.common import FILIALES

SHEET = "dbIntrusion"
DATE_COLUMN = "Fecha log"
SEVERITY_COLUMNS = ("Serveridad", "Severidad")
TEMPLATE = "8ComponentesIPSV3.html"

CRITICAL_HIGH = {"critical", "high"}
RESET = "reset"  # exacto: "Detect Only: Reset" no cuenta, ese evento no se bloqueó

# Arreglos al JS de la plantilla para que una filial con 0 eventos no muestre NaN%.
_JS_FIXES = [
    ("const pctCA = (d.critAlt / d.total) * 100;", "const pctCA = d.total ? (d.critAlt / d.total) * 100 : 0;"),
    ("const pctAccion = (d.accion / d.total) * 100;", "const pctAccion = d.total ? (d.accion / d.total) * 100 : 0;"),
]


def _severity_index(headers: list) -> int:
    for name in SEVERITY_COLUMNS:
        if name in headers:
            return headers.index(name)
    raise ChecklistError(f"La hoja '{SHEET}' no tiene la columna de severidad ('Serveridad' o 'Severidad').")


def compute_metrics(checklist: ChecklistData, start: date, end: date) -> list[dict]:
    """[{linea, total, critAlt, accion}] en el orden de FILIALES (las claves que usa la plantilla)."""
    table = checklist.table(SHEET).filter_dates(DATE_COLUMN, start, end)
    if not table.rows:
        raise ChecklistError(
            f"La hoja '{SHEET}' no tiene registros entre {start.isoformat()} y {end.isoformat()}."
        )
    bank_idx = table.index("Banco")
    action_idx = table.index("Action")
    severity_idx = _severity_index(table.headers)

    counts = {key.upper(): {"total": 0, "critAlt": 0, "accion": 0} for key, _ in FILIALES}
    for row in table.rows:
        bank = counts.get(str(row[bank_idx] or "").strip().upper())
        if bank is None:
            continue
        bank["total"] += 1
        if str(row[severity_idx] or "").strip().lower() in CRITICAL_HIGH:
            bank["critAlt"] += 1
        if str(row[action_idx] or "").strip().lower() == RESET:
            bank["accion"] += 1
    return [{"linea": key, **counts[key.upper()]} for key, _ in FILIALES]


def _payload(tables: dict[str, list[dict]]) -> dict:
    results = tables["filiales"]
    # Mismas claves que el histórico del portal original, más el detalle por filial.
    return {
        "total": sum(r["total"] for r in results),
        "critAlt": sum(r["critAlt"] for r in results),
        "accion": sum(r["accion"] for r in results),
        "filiales": sum(1 for r in results if r["total"]),
        "por_filial": {r["linea"]: {k: r[k] for k in ("total", "critAlt", "accion")} for r in results},
    }


def prepare(checklist: ChecklistData, start: date, end: date, client: Client) -> ViewReview:
    table = ReviewTable(
        key="filiales",
        title="Intentos de intrusión por filial",
        columns=[
            Column("linea", "Filial", TEXT, editable=False, width=140),
            Column("total", "Total", INT),
            Column("critAlt", "Críticos y altos", INT, width=130),
            Column("accion", "Con reset", INT),
        ],
        rows=compute_metrics(checklist, start, end),
        note="Los porcentajes de cada tarjeta se recalculan sobre el total.",
    )
    return ViewReview("intentos_intrusion", "Intentos de intrusión", [table])


def render(review: ViewReview, start: date, end: date) -> str:
    results = review.current()["filiales"]

    doc = read_template(TEMPLATE)
    doc, replaced = re.subn(
        r"const data = \[.*?\];",
        lambda _: f"const data = {json.dumps(results, ensure_ascii=False)};",
        doc,
        count=1,
        flags=re.DOTALL,
    )
    if not replaced:
        raise ValueError(f"La plantilla '{TEMPLATE}' no tiene el bloque 'const data = [...]' esperado.")
    for old, new in _JS_FIXES:
        doc = doc.replace(old, new, 1)
    doc = doc.replace("Periodo actual", f"Periodo: {start.isoformat()} al {end.isoformat()}", 1)

    history.record("intentos_intrusion", start, end, history_data(review, _payload), client=review.client)
    return doc
