"""Vista 6 — Versiones del agente.

Portada de ModuloConstruirVistaVersionesAgentes del portal original. Por filial cuenta los equipos
de dbComputer con "Estado de versión" Actualizado / Desactualizado y redibuja la dona de
6VersionesAgentev3.html: una sección por filial proporcional a su total (tono claro = actualizados,
tono oscuro = desactualizados), una mini-card por filial y un badge rojo con sus desactualizados.

Diferencias con el original:
- Se usa solo la foto más reciente de dbComputer dentro del periodo (`Table.latest_snapshot`).
- Las filiales van en el orden fijo de FILIALES (Bancolombia, BAES, BAM) en vez de "las 3 con más
  equipos": las posiciones de mini-cards y badges de la plantilla están pensadas para ese orden.

Revisable (ver review.py): actualizados y desactualizados por filial; totales y dona se recalculan.
"""

import re
from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData, ChecklistError
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.views.common import FILIALES

SHEET = "dbComputer"
DATE_COLUMN = "Fecha Log"
TEMPLATE = "6VersionesAgentev3.html"

UPDATED = "Actualizado"
OUTDATED = "Desactualizado"

# Por filial, en el orden de FILIALES: colores de la dona (claro = actualizados, oscuro =
# desactualizados), clase de color de la mini-card y posición (x, y) de mini-card y badge
# respecto al centro de la dona. Mismos valores que el original.
LAYOUT = [
    {"act": "#1ec9a8", "des": "#004134", "cls": "green", "card": (210, -170), "badge": (210, -90)},
    {"act": "#5f6cff", "des": "#535670", "cls": "blue", "card": (-250, 30), "badge": (-250, 110)},
    {"act": "#ffb703", "des": "#493911", "cls": "yellow", "card": (-210, -170), "badge": (-210, -90)},
]
SEPARATOR_DEG = 10

NOTE_TEXT = (
    "Se encuentra en curso la actualización del agente de seguridad en todas las filiales. "
    "El objetivo es consolidar y reducir progresivamente la dispersión de versiones reportadas "
    "en consola, priorizando aquellas consideradas obsoletas o fuera de soporte."
)

EXTRA_CSS = (
    ".chart{padding-top:0!important;padding-bottom:0!important;height:500px!important;}"
    ".page-title{max-width:560px;margin:0 auto;padding:0 20px;}"
    ".page-title h2{font-size:1.4rem;font-weight:800;color:var(--text);margin:0;letter-spacing:-.3px;}"
    ".page-note{max-width:560px;margin:0 auto;padding:14px 18px;"
    "background:var(--card-bg);border:1px solid var(--border);"
    "border-left:4px solid var(--accent);border-radius:8px;"
    "color:var(--muted);font-size:0.88rem;line-height:1.65;}"
)


def compute_metrics(checklist: ChecklistData, start: date, end: date) -> dict:
    """{filial: {"actualizados", "desactualizados", "total"}} en el orden de FILIALES."""
    table = checklist.table(SHEET).filter_dates(DATE_COLUMN, start, end).latest_snapshot(DATE_COLUMN)
    if not table.rows:
        raise ChecklistError(
            f"La hoja '{SHEET}' no tiene registros entre {start.isoformat()} y {end.isoformat()}."
        )
    bank_idx = table.index("Banco")
    state_idx = table.index("Estado de versión")
    counts = {key.upper(): {UPDATED: 0, OUTDATED: 0} for key, _ in FILIALES}
    for row in table.rows:
        bank = str(row[bank_idx] or "").strip().upper()
        state = str(row[state_idx] or "").strip()
        if bank in counts and state in counts[bank]:
            counts[bank][state] += 1

    return {
        key: {
            "actualizados": counts[key.upper()][UPDATED],
            "desactualizados": counts[key.upper()][OUTDATED],
            "total": counts[key.upper()][UPDATED] + counts[key.upper()][OUTDATED],
        }
        for key, _ in FILIALES
    }


def _conic_gradient(metrics: dict) -> str:
    total_devices = sum(m["total"] for m in metrics.values()) or 1
    available = 360 - SEPARATOR_DEG * len(metrics)
    stops = []
    current = 0.0
    for (key, _), colors in zip(FILIALES, LAYOUT):
        m = metrics[key]
        bank_deg = m["total"] / total_devices * available
        act_deg = (m["actualizados"] / m["total"] * bank_deg) if m["total"] else bank_deg
        end_act = current + act_deg
        end_des = current + bank_deg
        end_sep = end_des + SEPARATOR_DEG
        stops.append(f"{colors['act']} {current:.1f}deg {end_act:.1f}deg")
        if end_des - end_act > 0.1:
            stops.append(f"{colors['des']} {end_act:.1f}deg {end_des:.1f}deg")
        stops.append(f"#ffffff {end_des:.1f}deg {end_sep:.1f}deg")
        current = end_sep
    return f"conic-gradient({', '.join(stops)})"


def _dynamic_section(metrics: dict) -> str:
    badges = ""
    cards = ""
    for (key, _), layout in zip(FILIALES, LAYOUT):
        m = metrics[key]
        bx, by = layout["badge"]
        cx, cy = layout["card"]
        badges += (
            f'  <div class="place-xy" style="--x: {bx}px; --y: {by}px;">\n'
            f'    <div class="badge red"><span class="dot"></span>{m["desactualizados"]}</div>\n'
            f"  </div>\n"
        )
        cards += (
            f'  <div class="mini-card {layout["cls"]} place-xy" style="--x: {cx}px; --y: {cy}px;">\n'
            f'    <h4 class="title">{key}</h4>\n'
            f'    <p class="meta">Actualizados: <strong>{m["actualizados"]}</strong></p>\n'
            f'    <p class="meta" style="margin-top:4px;">Total: <strong>{m["total"]}</strong></p>\n'
            f"  </div>\n"
        )
    return "  <!-- Desactualizados por filial -->\n" + badges + "\n  <!-- Mini-cards por filial -->\n" + cards


def _metrics_from_rows(rows: list[dict]) -> dict:
    return {
        row["filial"]: {
            "actualizados": row["actualizados"],
            "desactualizados": row["desactualizados"],
            "total": row["actualizados"] + row["desactualizados"],
        }
        for row in rows
    }


def _payload(tables: dict[str, list[dict]]) -> dict:
    metrics = _metrics_from_rows(tables["filiales"])
    return {
        "total_actualizados": sum(m["actualizados"] for m in metrics.values()),
        "total_desactualizados": sum(m["desactualizados"] for m in metrics.values()),
        "por_filial": metrics,
    }


def prepare(checklist: ChecklistData, start: date, end: date) -> ViewReview:
    metrics = compute_metrics(checklist, start, end)
    table = ReviewTable(
        key="filiales",
        title="Versiones del agente por filial",
        columns=[
            Column("filial", "Filial", TEXT, editable=False, width=140),
            Column("actualizados", "Actualizados", INT),
            Column("desactualizados", "Desactualizados", INT, width=130),
        ],
        rows=[
            {"filial": key, "actualizados": metrics[key]["actualizados"], "desactualizados": metrics[key]["desactualizados"]}
            for key, _ in FILIALES
        ],
        note="El total por filial y las proporciones de la dona se recalculan.",
    )
    return ViewReview("versiones_agentes", "Versiones del agente", [table])


def render(review: ViewReview, start: date, end: date) -> str:
    metrics = _metrics_from_rows(review.current()["filiales"])
    doc = read_template(TEMPLATE)

    # 1. Dona: reemplaza el conic-gradient de ejemplo del CSS por el calculado.
    doc, replaced = re.subn(
        r"background: conic-gradient\([^;]*\)", lambda _: f"background: {_conic_gradient(metrics)}", doc, count=1
    )
    if not replaced:
        raise ValueError(f"La plantilla '{TEMPLATE}' no tiene el conic-gradient de la dona.")

    # 2. Oculta el separador en cruz (pensado para 4 secciones; aquí hay 3).
    doc = doc.replace('<div class="divider"></div>', '<div class="divider" style="display:none"></div>')

    # 3. Reemplaza badges + mini-cards de ejemplo: desde el comentario "Etiquetas de conteo"
    #    hasta el cierre sin sangría del div.chart.
    start_at = doc.find("<!-- ===== Etiquetas de conteo")
    close_at = doc.find("\n</div>", start_at) if start_at >= 0 else -1
    if start_at < 0 or close_at < 0:
        raise ValueError(f"No se encontró la sección de etiquetas/mini-cards en '{TEMPLATE}'.")
    line_start = doc.rfind("\n", 0, start_at) + 1
    doc = doc[:line_start] + _dynamic_section(metrics) + doc[close_at:]

    # 4. Título, nota explicativa y sus estilos.
    doc = doc.replace("</head>", f"<style>{EXTRA_CSS}</style>\n</head>", 1)
    doc = doc.replace(
        '<div class="chart">', '<div class="page-title"><h2>Versiones del agente</h2></div>\n<div class="chart">', 1
    )
    doc = doc.replace("</div>\n\n<!-- =", f'</div>\n<div class="page-note">{NOTE_TEXT}</div>\n\n<!-- =', 1)

    history.record("versiones_agentes", start, end, history_data(review, _payload))
    return doc


def build(checklist: ChecklistData, start: date, end: date) -> str:
    return render(prepare(checklist, start, end), start, end)
