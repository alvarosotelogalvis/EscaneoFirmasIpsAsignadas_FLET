"""Vista 3 — Estado de consola: reglas IPS.

Portada de ModuloConstruirVistaReglasIps / ModuloObtenerEstadoConsolaReglasIps del portal original.
Calcula cuántas reglas IPS distintas están asignadas a al menos un equipo frente al total del
catálogo, lo guarda en el histórico ("reglas_ips": total, usadas, porcentaje) y rellena las 3
donas de 3EstadoConsolaReglas.html con los últimos 3 meses del histórico (el del periodo incluido).

Los datos son una foto actual de Trend Micro (ver trend_data.py); el periodo define el mes en
que se guarda.

Diferencias con el original:
- Los 3 meses se toman solo entre los que tienen registro de "reglas_ips" (el original tomaba los
  3 últimos meses del histórico de cualquier tipo, y podía dejar donas sin datos).
- Un mes sin registro muestra "Sin datos" con la dona vacía, en vez de los valores de ejemplo de
  la plantilla (Enero 1000/3000...).
- No se escriben los JSON de auditoría (reglasIps.json, computers.json, reglas_usadas.json).
"""

from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData
from src.services.monthly.html_fill import set_attr, set_text
from src.services.monthly.templates import read_template
from src.services.monthly.trend_data import get_snapshot

TEMPLATE = "3EstadoConsolaReglas.html"
KIND = "reglas_ips"
STEPS = 3
CIRCUMFERENCE = 314  # 2πr con r=50, igual que stroke-dasharray en la plantilla

MONTH_NAMES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]


def compute_metrics() -> dict:
    snapshot = get_snapshot()
    used = {rid for c in snapshot.computers for rid in snapshot.assigned_rule_ids(c)}
    total = len(snapshot.rules)
    return {
        "total": total,
        "usadas": len(used),
        "porcentaje": round(len(used) / total * 100, 1) if total else 0,
    }


def _dash_offset(percentage: float) -> float:
    p = max(0.0, min(float(percentage), 100.0))
    return round(CIRCUMFERENCE - CIRCUMFERENCE * p / 100, 2)


def _month_label(month: str) -> str:
    year, number = month.split("-")
    return f"{MONTH_NAMES[int(number) - 1]} {year}"


def build(checklist: ChecklistData, start: date, end: date) -> str:
    metrics = compute_metrics()
    month = history.month_key(end)
    history.record(KIND, start, end, metrics)

    months = history.last_months(KIND, STEPS, month)
    steps: list[tuple[str, dict] | None] = [None] * (STEPS - len(months)) + months

    doc = read_template(TEMPLATE)
    for idx, step in enumerate(steps, start=1):
        if step is None:
            doc = set_text(doc, f"Valor{idx}", "—")
            doc = set_text(doc, f"Mes{idx}", "Sin datos")
            doc = set_attr(doc, f"Circle{idx}", "stroke-dashoffset", CIRCUMFERENCE)
            continue
        month_key, data = step
        doc = set_text(doc, f"Valor{idx}", f"{data.get('usadas', 0)}/{data.get('total', 0)}")
        doc = set_text(doc, f"Mes{idx}", _month_label(month_key))
        doc = set_attr(doc, f"Circle{idx}", "stroke-dashoffset", _dash_offset(data.get("porcentaje", 0)))
    return doc
