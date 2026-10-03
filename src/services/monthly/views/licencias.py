"""Vista 7 — Licenciamiento y alcanzabilidad.

Portada de ModuloConstruirVistaLicencias / ModuloObtenerEstadoConsolaLicencias del portal
original. Lee la tabla de licencias de la hoja "1. Informe mensual" (encabezado "Filial" en la
columna A, con Cantidad y Usadas a la derecha) y rellena 7LicenciamientoAlcanzabilidad.html.

La tabla es una foto del inventario, no filas con fecha: el periodo solo determina en qué mes del
histórico queda registrado el KPI.

Diferencias con el original:
- El encabezado "Filial" se busca en las primeras filas en vez de asumir la fila 2 fija.
- Si falta una filial, se reporta el error en vez de dibujar la tarjeta en 0 sin avisar.

Revisable (ver review.py): cantidad y usadas por filial; el % usado se recalcula.
"""

from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData, ChecklistError
from src.services.monthly.html_fill import set_attr, set_text
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.views.common import FILIALES

SHEET = "1. Informe mensual"
TEMPLATE = "7LicenciamientoAlcanzabilidad.html"


def read_licenses(checklist: ChecklistData) -> dict[str, dict]:
    """{"Bancolombia": {"total", "usadas", "porcentaje"}, "BAES": ..., "BAM": ...}"""
    rows = checklist.raw(SHEET)
    header_idx = next(
        (i for i, row in enumerate(rows[:15]) if row and isinstance(row[0], str) and row[0].strip().lower() == "filial"),
        None,
    )
    if header_idx is None:
        raise ChecklistError(f"No se encontró la tabla de licencias (encabezado 'Filial') en la hoja '{SHEET}'.")

    by_name: dict[str, tuple] = {}
    for row in rows[header_idx + 1:]:
        if not row or row[0] in (None, ""):
            break
        by_name[str(row[0]).strip().upper()] = row

    result = {}
    missing = []
    for key, _ in FILIALES:
        row = by_name.get(key.upper())
        if row is None:
            missing.append(key)
            continue
        try:
            total = int(row[1] or 0)
            usadas = int(row[2] or 0)
        except (TypeError, ValueError):
            raise ChecklistError(
                f"La fila de '{key}' en la hoja '{SHEET}' no tiene números válidos en Cantidad/Usadas."
            ) from None
        porcentaje = round(usadas / total * 100, 1) if total > 0 else 0
        result[key] = {"total": total, "usadas": usadas, "porcentaje": porcentaje}
    if missing:
        raise ChecklistError(f"La tabla de licencias de la hoja '{SHEET}' no tiene: {', '.join(missing)}.")
    return result


def _gradient(percent: float) -> str:
    """Mismo degradado del original: verde hasta el % usado y naranja en lo pendiente."""
    p = max(0, min(percent, 100))
    return (
        f"linear-gradient(90deg, #16a34a 0%, #22c55e {p - 5}%, #facc15 {p}%, "
        f"#f59e0b {p + 10}%, #f59e0b 100%)"
    )


def _licenses_from_rows(rows: list[dict]) -> dict:
    return {
        row["filial"]: {
            "total": row["total"],
            "usadas": row["usadas"],
            "porcentaje": round(row["usadas"] / row["total"] * 100, 1) if row["total"] > 0 else 0,
        }
        for row in rows
    }


def prepare(checklist: ChecklistData, start: date, end: date) -> ViewReview:
    licenses = read_licenses(checklist)
    table = ReviewTable(
        key="filiales",
        title="Licencias por filial",
        columns=[
            Column("filial", "Filial", TEXT, editable=False, width=140),
            Column("total", "Cantidad", INT),
            Column("usadas", "Usadas", INT),
        ],
        rows=[{"filial": key, "total": licenses[key]["total"], "usadas": licenses[key]["usadas"]} for key, _ in FILIALES],
        note="El % usado (el degradado de cada tarjeta) se recalcula.",
    )
    return ViewReview("licencias", "Licenciamiento y alcanzabilidad", [table])


def render(review: ViewReview, start: date, end: date) -> str:
    licenses = _licenses_from_rows(review.current()["filiales"])

    doc = read_template(TEMPLATE)
    for key, card in FILIALES:
        lic = licenses[key]
        doc = set_text(doc, f"LicTotal{card}", lic["total"])
        doc = set_text(doc, f"LicUsadas{card}", lic["usadas"])
        doc = set_attr(doc, f"CardLic{card}", "style", f"background: {_gradient(lic['porcentaje'])};")

    history.record("licencias", start, end, history_data(review, lambda t: _licenses_from_rows(t["filiales"])))
    return doc


def build(checklist: ChecklistData, start: date, end: date) -> str:
    return render(prepare(checklist, start, end), start, end)
