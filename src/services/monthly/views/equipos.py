"""Vista 2 — Estado de consola: equipos.

Portada de ModuloConstruirVistaEquipos / ModuloObtenerEstadoConsolaEquipos /
historico.calcular_metricas_equipos del portal original. Por filial cuenta los equipos de
dbComputer en "Buen estado" y "En proceso de gestión", calcula el % en buen estado y lo compara
contra el mes anterior del histórico; rellena 2EstadoConsolaEquipos.html.

Diferencias con el original:
- Se usa solo la foto más reciente de dbComputer dentro del periodo (`Table.latest_snapshot`):
  con un mes normal da lo mismo, pero no duplica equipos si el periodo abarca varias fotos.
- El delta compara contra el último mes con registro de "equipos" anterior al del periodo (el
  original podía tomar un registro de otro tipo y quedarse sin delta).

Revisable (ver review.py): buen estado y en proceso por filial; el % y el delta se recalculan.
"""

from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData, ChecklistError
from src.services.monthly.html_fill import set_attr, set_text
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.views.common import FILIALES

SHEET = "dbComputer"
DATE_COLUMN = "Fecha Log"
TEMPLATE = "2EstadoConsolaEquipos.html"

GOOD = "Buen estado"
IN_PROGRESS = "En proceso de gestión"

# id del <span> del texto de comentarios por filial (los ids de la plantilla original).
COMMENT_IDS = {"Bancolombia": "ValorBANCOLOMBIA", "BAES": "ValorBANISTMO", "BAM": "ValorBAM"}


def compute_metrics(checklist: ChecklistData, start: date, end: date) -> tuple[dict, date]:
    """({filial: {buen_estado, en_proceso, total, porcentaje}}, fecha de la foto usada)."""
    table = checklist.table(SHEET).filter_dates(DATE_COLUMN, start, end).latest_snapshot(DATE_COLUMN)
    if not table.rows:
        raise ChecklistError(
            f"La hoja '{SHEET}' no tiene registros entre {start.isoformat()} y {end.isoformat()}."
        )
    snapshot_day = table.rows[0][table.index(DATE_COLUMN)].date()

    bank_idx = table.index("Banco")
    state_idx = table.index("Estado de endpoint")
    counts = {key.upper(): {GOOD: 0, IN_PROGRESS: 0} for key, _ in FILIALES}
    for row in table.rows:
        bank = str(row[bank_idx] or "").strip().upper()
        state = str(row[state_idx] or "").strip()
        if bank in counts and state in counts[bank]:
            counts[bank][state] += 1

    metrics = {}
    for key, _ in FILIALES:
        good = counts[key.upper()][GOOD]
        in_progress = counts[key.upper()][IN_PROGRESS]
        total = good + in_progress
        metrics[key] = {
            "buen_estado": good,
            "en_proceso": in_progress,
            "total": total,
            "porcentaje": round(good / total * 100, 1) if total > 0 else 0,
        }
    return metrics, snapshot_day


def _delta(current: float, previous: float | None) -> tuple[str, str]:
    """(texto del badge, estilo): ▲ verde si mejora, ▼ naranja si empeora, gris sin flecha si
    queda igual o no hay mes anterior."""
    if previous is None:
        return f"{current}%", "color:#6b7280;"
    diff = round(current - previous, 1)
    if diff > 0:
        return f"▲ {current}% (+{diff}%)", "color:#16a34a;"
    if diff < 0:
        return f"▼ {current}% ({diff}%)", "color:#f59e0b;"
    return f"{current}% (0%)", "color:#6b7280;"


def _metrics_from_rows(rows: list[dict]) -> dict:
    metrics = {}
    for row in rows:
        good, in_progress = row["buen_estado"], row["en_proceso"]
        total = good + in_progress
        metrics[row["filial"]] = {
            "buen_estado": good,
            "en_proceso": in_progress,
            "total": total,
            "porcentaje": round(good / total * 100, 1) if total > 0 else 0,
        }
    return metrics


def prepare(checklist: ChecklistData, start: date, end: date) -> ViewReview:
    metrics, snapshot_day = compute_metrics(checklist, start, end)
    table = ReviewTable(
        key="filiales",
        title="Equipos por filial",
        columns=[
            Column("filial", "Filial", TEXT, editable=False, width=140),
            Column("buen_estado", "Buen estado", INT),
            Column("en_proceso", "En proceso de gestión", INT, width=160),
        ],
        rows=[{"filial": key, **{k: metrics[key][k] for k in ("buen_estado", "en_proceso")}} for key, _ in FILIALES],
        note=f"Foto de dbComputer del {snapshot_day.isoformat()}. El % en buen estado y el delta contra "
             "el mes anterior se recalculan.",
    )
    return ViewReview("estado_consola_equipos", "Estado consola – Equipos", [table])


def render(review: ViewReview, start: date, end: date) -> str:
    metrics = _metrics_from_rows(review.current()["filiales"])
    prev = history.previous(history.month_key(end), "equipos")
    prev_data = prev[1] if prev else {}

    doc = read_template(TEMPLATE)
    for key, card in FILIALES:
        m = metrics[key]
        previous_pct = prev_data.get(key, {}).get("porcentaje")
        text, style = _delta(m["porcentaje"], previous_pct)
        doc = set_text(doc, f"CuentaCard{card}1", m["buen_estado"])
        doc = set_text(doc, f"CuentaCard{card}2", m["en_proceso"])
        doc = set_text(doc, f"PorcentajeCard{card}", text)
        doc = set_attr(doc, f"PorcentajeCard{card}", "style", style)
        doc = set_attr(doc, f"ProgresoCard{card}", "style", f"width:{m['porcentaje']}%")
        doc = set_text(doc, COMMENT_IDS[key], m["en_proceso"])

    history.record("equipos", start, end, history_data(review, lambda t: _metrics_from_rows(t["filiales"])))
    return doc


def build(checklist: ChecklistData, start: date, end: date) -> str:
    return render(prepare(checklist, start, end), start, end)
