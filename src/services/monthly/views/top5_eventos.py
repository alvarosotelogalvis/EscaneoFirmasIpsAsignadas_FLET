"""Vista 9 — Top 5 reglas IPS con más eventos.

Sin equivalente en el portal original (la plantilla 9Top5ReglasIPSMasEventosv3.html existía pero
nunca se rellenaba). Cuenta los eventos de dbIntrusion del periodo por motivo (columna "Reason";
ver intrusion_common.py) y rellena las 5 tarjetas: identifier, nombre, descripción, eventos,
% del total y barra de participación.

Decisiones del usuario:
- Los eventos genéricos del motor IPS ("URI Path Depth Exceeded", "Invalid Traversal"...) cuentan
  como un motivo más, con ID "Genérico" y descripción en español: en muchos meses son todos los
  eventos y sin ellos la vista saldría vacía.
- La descripción de una regla es la del catálogo de Trend Micro (en inglés) recortada; en la
  revisión de datos se puede reescribir.

El % es sobre el total de eventos del periodo (Bancolombia, BAES y BAM), que también se puede
corregir en la revisión. Quitar un motivo no cambia ese total; sube el siguiente de la reserva.
"""

import html
import re
from collections import Counter
from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.trend_data import get_rules_catalog
from src.services.monthly.views.intrusion_common import (
    GENERIC_DESCRIPTIONS,
    GENERIC_FALLBACK,
    format_int,
    parse_reason,
    period_events,
    short_text,
)

TEMPLATE = "9Top5ReglasIPSMasEventosv3.html"
KIND = "top5_eventos_ips"
TOP_N = 5
RESERVE = 5
DESCRIPTION_CHARS = 160

_CARD_RE = re.compile(r'<article class="card".*?</article>', re.DOTALL)

# La plantilla exige 2×120px para los números de cada tarjeta, más de lo que mide una de las 5
# columnas: el contenido se salía y quedaba cortado por la derecha. Se deja encoger y partir textos.
FIX_CSS = (
    ".wrap{max-width:1320px;}"
    ".card{min-width:0;padding-right:16px;}"
    ".kpis{grid-template-columns:repeat(2,minmax(0,1fr));}"
    ".title{font-size:15px;padding-right:34px;overflow-wrap:anywhere;}"
    ".desc{overflow-wrap:anywhere;min-height:0;}"
    ".num{font-size:20px;}"
    ".legend span:last-child{display:none;}"
)


def compute_top(checklist: ChecklistData, start: date, end: date, n: int) -> tuple[list[dict], int]:
    """([{id, nombre, descripcion, eventos}] de los `n` motivos con más eventos, total de eventos)."""
    table = period_events(checklist, start, end)
    reason_idx = table.index("Reason")
    counts = Counter(parse_reason(row[reason_idx]) for row in table.rows)

    catalog = None
    top = []
    for reason, events in sorted(counts.items(), key=lambda item: (-item[1], item[0].name))[:n]:
        if reason.is_rule:
            if catalog is None:
                catalog = {str(r.get("identifier")): r for r in get_rules_catalog().values()}
            rule = catalog.get(reason.identifier, {})
            name = rule.get("name") or reason.name
            description = short_text(rule.get("description", ""), DESCRIPTION_CHARS)
        else:
            name = reason.name
            description = GENERIC_DESCRIPTIONS.get(reason.name.lower(), GENERIC_FALLBACK)
        top.append({"id": reason.identifier, "nombre": name, "descripcion": description, "eventos": events})
    return top, len(table.rows)


def prepare(checklist: ChecklistData, start: date, end: date) -> ViewReview:
    candidates, total = compute_top(checklist, start, end, TOP_N + RESERVE)
    reasons = ReviewTable(
        key="motivos",
        title="Reglas o motivos con más eventos",
        columns=[
            Column("id", "ID", TEXT, width=90),
            Column("nombre", "Regla / motivo", TEXT, width=230),
            Column("descripcion", "Descripción", TEXT, width=260),
            Column("eventos", "Eventos", INT, width=80),
        ],
        # _label: cómo se nombra la fila en la lista de cambios (el ID solo puede ser "Genérico").
        rows=[{**c, "_label": f"{c['id']} · {c['nombre']}"} for c in candidates],
        removable=True,
        note=f"En la vista salen las {TOP_N} primeras filas que no estén quitadas, ordenadas por eventos; "
             "las siguientes son de reserva. Puedes reescribir la descripción en español.",
    )
    totals = ReviewTable(
        key="total",
        title="Total del periodo",
        columns=[
            Column("concepto", "Concepto", TEXT, editable=False, width=230),
            Column("eventos", "Eventos", INT, width=80),
        ],
        rows=[{"concepto": "Eventos de Bancolombia, BAES y BAM", "eventos": total}],
        note="Base del % de cada tarjeta.",
    )
    return ViewReview("top5_eventos_ips", "Top 5 reglas IPS con más eventos", [reasons, totals])


def _payload(tables: dict[str, list[dict]]) -> dict:
    total = tables["total"][0]["eventos"]
    top = sorted(tables["motivos"], key=lambda r: r["eventos"], reverse=True)[:TOP_N]
    return {
        "total_eventos": total,
        "top5": [
            {"id": r["id"], "nombre": r["nombre"], "eventos": r["eventos"],
             "porcentaje": round(r["eventos"] / total * 100, 1) if total else 0}
            for r in top
        ],
    }


def _fill_card(card: str, item: dict) -> str:
    pct = item["porcentaje"]
    card = re.sub(r'--pct:\s*[\d.]+%', f"--pct: {min(pct, 100)}%", card, count=1)
    card = re.sub(r'(<span class="id">)[^<]*(</span>)', lambda m: m.group(1) + html.escape(item["id"]) + m.group(2), card, count=1)
    card = re.sub(r'(<h3 class="title">)[^<]*(</h3>)', lambda m: m.group(1) + html.escape(item["nombre"]) + m.group(2), card, count=1)
    card = re.sub(r'(<p class="desc">)[^<]*(</p>)', lambda m: m.group(1) + html.escape(item["descripcion"]) + m.group(2), card, count=1)
    numbers = iter([format_int(item["eventos"]), f"{pct:.1f}%".replace(".", ",")])
    return re.sub(r'(<p class="num">)[^<]*(</p>)', lambda m: m.group(1) + next(numbers, "") + m.group(2), card, count=2)


def render(review: ViewReview, start: date, end: date) -> str:
    tables = review.current()
    payload = _payload(tables)
    descriptions = {r["id"] + r["nombre"]: r["descripcion"] for r in tables["motivos"]}
    items = [{**item, "descripcion": descriptions.get(item["id"] + item["nombre"], "")} for item in payload["top5"]]
    if not items:
        raise ValueError("Se quitaron todos los motivos: no queda nada que mostrar en la vista.")

    doc = read_template(TEMPLATE)
    cards = list(_CARD_RE.finditer(doc))
    if len(cards) < TOP_N:
        raise ValueError(f"La plantilla '{TEMPLATE}' no tiene las {TOP_N} tarjetas esperadas.")
    # De atrás hacia adelante para que las posiciones de las tarjetas anteriores no cambien.
    for idx in reversed(range(TOP_N)):
        match = cards[idx]
        new_card = _fill_card(match.group(0), items[idx]) if idx < len(items) else ""
        doc = doc[: match.start()] + new_card + doc[match.end():]

    doc = doc.replace(
        "<p>Periodo: último trimestre • Se muestran eventos detectados/registrados por la herramienta</p>",
        f"<p>Periodo: {start.isoformat()} al {end.isoformat()} • {format_int(payload['total_eventos'])} eventos "
        "registrados por Intrusion Prevention en Bancolombia, BAES y BAM</p>",
        1,
    )
    doc = doc.replace("</head>", f"<style>{FIX_CSS}</style>\n</head>", 1)

    history.record(KIND, start, end, history_data(review, _payload))
    return doc


def build(checklist: ChecklistData, start: date, end: date) -> str:
    return render(prepare(checklist, start, end), start, end)
