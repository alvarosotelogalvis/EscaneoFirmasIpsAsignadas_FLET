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

Revisable (ver review.py): usadas y total del mes del periodo y, en otra tabla, de los meses
anteriores que salen en las otras donas (los leídos del histórico). Un mes anterior editado se
corrige en el histórico (`history.correct`, con su cálculo previo y los cambios); el % de cada
dona se recalcula.
"""

from datetime import date

from src.config import Client
from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData
from src.services.monthly.html_fill import set_attr, set_text
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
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


def compute_metrics(client: Client) -> dict:
    snapshot = get_snapshot(client)
    used = {rid for c in snapshot.computers for rid in snapshot.assigned_rule_ids(c)}
    total = len(snapshot.rules)
    return {
        "total": total,
        "usadas": len(used),
        "porcentaje": _percentage(len(used), total),
    }


def _dash_offset(percentage: float) -> float:
    p = max(0.0, min(float(percentage), 100.0))
    return round(CIRCUMFERENCE - CIRCUMFERENCE * p / 100, 2)


def _month_label(month: str) -> str:
    year, number = month.split("-")
    return f"{MONTH_NAMES[int(number) - 1]} {year}"


def _percentage(used: int, total: int) -> float:
    return round(used / total * 100, 1) if total else 0


def _payload(tables: dict[str, list[dict]]) -> dict:
    row = tables["mes"][0]
    total, used = row["total"], row["usadas"]
    return {"total": total, "usadas": used, "porcentaje": _percentage(used, total)}


def _columns() -> list[Column]:
    return [
        Column("mes", "Mes", TEXT, editable=False, width=160),
        Column("usadas", "Reglas usadas", INT, width=120),
        Column("total", "Total del catálogo", INT, width=140),
    ]


def prepare(checklist: ChecklistData, start: date, end: date, client: Client) -> ViewReview:
    metrics = compute_metrics(client)
    month = history.month_key(end)
    # Los meses anteriores que saldrán en las otras donas: los últimos con registro antes del periodo.
    earlier = [(m, d) for m, d in history.last_months(KIND, STEPS, month, client=client.name) if m < month]
    earlier = earlier[-(STEPS - 1):]

    tables = [ReviewTable(
        key="mes",
        title="Reglas IPS del mes",
        columns=_columns(),
        rows=[{"mes": _month_label(month), "usadas": metrics["usadas"], "total": metrics["total"]}],
        note="Foto actual de Trend Micro.",
    )]
    if earlier:
        tables.append(ReviewTable(
            key="anteriores",
            title="Meses anteriores (histórico)",
            columns=_columns(),
            rows=[
                {"_month": m, "mes": _month_label(m), "usadas": d.get("usadas", 0), "total": d.get("total", 0)}
                for m, d in earlier
            ],
            note="Valores guardados en el histórico. Si cambias alguno, ese mes se corrige en el histórico.",
        ))
    return ViewReview("estado_consola_reglas_ips", "Estado consola – Reglas IPS", tables)


def _correct_earlier(review: ViewReview) -> None:
    """Guarda en el histórico las correcciones de los meses anteriores."""
    if not any(t.key == "anteriores" for t in review.tables):
        return
    table = review.table("anteriores")
    for row in table.rows:
        original = table.original_row(row)
        changes = [
            f"{table.title} · {row['mes']} · {col.label}: {original.get(col.key)} → {row.get(col.key)}"
            for col in table.columns if col.editable and table.is_changed(row, col.key)
        ]
        if changes:
            used, total = row["usadas"], row["total"]
            data = {"total": total, "usadas": used, "porcentaje": _percentage(used, total)}
            history.correct(KIND, row["_month"], data, changes, client=review.client)


def render(review: ViewReview, start: date, end: date) -> str:
    month = history.month_key(end)
    history.record(KIND, start, end, history_data(review, _payload, tables=["mes"]), client=review.client)
    _correct_earlier(review)

    months = history.last_months(KIND, STEPS, month, client=review.client)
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
