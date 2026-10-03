"""Vista 4 — Top 5 reglas IPS más asignadas.

Portada de ModuloConstruirVistaTop5ReglasAsignadas del portal original. Cuenta en cuántos equipos
de la consola está asignada cada regla IPS (`intrusionPrevention.ruleIDs`), toma las 5 primeras y
rellena las 5 tarjetas de 4Top5ReglasMayorProteccionv3.html: nombre (45 caracteres + "ver más"),
severidad (también el color de la tarjeta), CVSS, equipos asignados y barras proporcionales.

No usa el checklist: es una foto actual de Trend Micro (ver trend_data.py), así que el periodo solo
define el mes del histórico. Las tarjetas no tienen id en la plantilla, así que se reescriben con
regex dentro de cada <article class="card"> (el original usaba BeautifulSoup).

Diferencias con el original:
- Se reemplazan los textos de ejemplo de la plantilla (subtítulo y pie) por la fuente real de los
  datos: cliente, fecha de la consulta y cantidad de equipos.
- Si hubiera menos de 5 reglas asignadas, sobran tarjetas: se quitan en vez de dejar las de ejemplo.
- Empates de equipos (comunes: las reglas de la política base van en casi todos) se ordenan por
  severidad, CVSS e ID; CVSS -1 (sin puntaje) se muestra como N/A.
- El título deja espacio al badge "#n", que en la plantilla lo tapaba.
- Se guarda el top 5 en el histórico ("top5_reglas_asignadas"); el original no lo guardaba.
"""

import html
import re
from collections import Counter
from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData
from src.services.monthly.templates import read_template
from src.services.monthly.trend_data import get_snapshot

TEMPLATE = "4Top5ReglasMayorProteccionv3.html"
TOP_N = 5
TITLE_CHARS = 45

SEVERITY = {  # severidad de la API -> (clase CSS de la plantilla, etiqueta)
    "critical": ("critica", "Crítica"),
    "high": ("alta", "Alta"),
    "medium": ("media", "Media"),
    "low": ("baja", "Baja"),
}
DEFAULT_SEVERITY = ("media", "Media")

_CARD_RE = re.compile(r'<article class="card[^"]*".*?</article>', re.DOTALL)

TOGGLE_JS = """
  function toggleNombre(spanId, dotsId, btn) {
    var el = document.getElementById(spanId);
    var dots = document.getElementById(dotsId);
    if (!el) return;
    var hidden = el.style.display === 'none';
    el.style.display = hidden ? 'inline' : 'none';
    if (dots) dots.style.display = hidden ? 'none' : 'inline';
    btn.textContent = hidden ? 'ver menos' : 'ver más';
  }
"""


def _cvss(rule: dict) -> float | None:
    """CVSS de la regla; la API devuelve -1 cuando no tiene puntaje."""
    try:
        value = float(rule.get("CVSSScore"))
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def compute_top(snapshot, n: int = TOP_N) -> list[dict]:
    """[{id, identifier, name, severity, cvss, equipos}] de las `n` reglas asignadas a más equipos.
    A igual cantidad de equipos (es común: las reglas de la política base van en casi todos), va
    primero la más severa, luego la de mayor CVSS y luego la de menor ID, para que el orden no
    dependa del orden en que llegan los equipos."""
    counter = Counter(rid for c in snapshot.computers for rid in snapshot.assigned_rule_ids(c))
    severity_rank = {key: i for i, key in enumerate(SEVERITY)}

    def sort_key(item):
        rule_id, count = item
        rule = snapshot.rules.get(str(rule_id), {})
        severity = str(rule.get("severity") or "medium").lower()
        return (-count, severity_rank.get(severity, len(severity_rank)), -(_cvss(rule) or 0), rule_id)

    top = []
    for rule_id, count in sorted(counter.items(), key=sort_key)[:n]:
        rule = snapshot.rules.get(str(rule_id), {})
        cvss = _cvss(rule)
        top.append({
            "id": rule_id,
            "identifier": rule.get("identifier", ""),
            "name": rule.get("name") or f"Regla ID {rule_id}",
            "severity": str(rule.get("severity") or "medium").lower(),
            "cvss": f"{cvss:.1f}" if cvss is not None else "N/A",
            "equipos": count,
        })
    return top


def _title_html(name: str, idx: int) -> str:
    if len(name) <= TITLE_CHARS:
        return html.escape(name)
    short, rest = html.escape(name[:TITLE_CHARS]), html.escape(name[TITLE_CHARS:])
    return (
        f'{short}<span id="expand-nombre-{idx}" style="display:none">{rest}</span>'
        f'<span id="dots-nombre-{idx}">...</span>'
        f"<button onclick=\"toggleNombre('expand-nombre-{idx}','dots-nombre-{idx}',this)\" "
        'style="background:none;border:none;cursor:pointer;font-size:11px;'
        'color:var(--accent);padding:0 4px;vertical-align:middle;">ver más</button>'
    )


def _bar_heights(count: int, max_count: int) -> list[int]:
    """5 alturas proporcionales al conteo, con la misma variación visual del original."""
    base = round(count / max_count * 100) if max_count else 50
    return [max(10, min(100, base + delta)) for delta in (0, -8, -4, -12, -6)]


def _fill_card(card: str, rule: dict, idx: int, max_count: int) -> str:
    sev_class, sev_label = SEVERITY.get(rule["severity"], DEFAULT_SEVERITY)
    card = re.sub(r'class="card[^"]*"', f'class="card {sev_class}"', card, count=1)
    card = re.sub(
        r'(<div[^>]*class="title"[^>]*>).*?(</div>)',
        lambda m: m.group(1) + _title_html(rule["name"], idx) + m.group(2),
        card, count=1, flags=re.DOTALL,
    )
    pill_texts = iter([f"<strong>{sev_label}</strong>", html.escape(f"CVSSScore: {rule['cvss']}")])
    card = re.sub(
        r'(<span[^>]*class="pill"[^>]*>).*?(</span>)',
        lambda m: m.group(1) + next(pill_texts, "") + m.group(2),
        card, count=2, flags=re.DOTALL,
    )
    card = re.sub(r'(<span class="stat-num">)[^<]*(</span>)', rf"\g<1>{rule['equipos']}\g<2>", card, count=1)
    heights = iter(_bar_heights(rule["equipos"], max_count))
    return re.sub(r'class="fill" style="height:\d+%"', lambda m: f'class="fill" style="height:{next(heights, 10)}%"', card)


def build(checklist: ChecklistData, start: date, end: date) -> str:
    snapshot = get_snapshot()
    top = compute_top(snapshot)
    if not top:
        raise ValueError(f"Ningún equipo de '{snapshot.client_name}' tiene reglas IPS asignadas.")

    doc = read_template(TEMPLATE)
    cards = list(_CARD_RE.finditer(doc))
    if len(cards) < TOP_N:
        raise ValueError(f"La plantilla '{TEMPLATE}' no tiene las {TOP_N} tarjetas esperadas.")
    max_count = top[0]["equipos"]
    # De atrás hacia adelante para que las posiciones de las tarjetas anteriores no cambien.
    for idx in reversed(range(TOP_N)):
        match = cards[idx]
        new_card = _fill_card(match.group(0), top[idx], idx, max_count) if idx < len(top) else ""
        doc = doc[: match.start()] + new_card + doc[match.end():]

    taken = snapshot.taken_at.strftime("%Y-%m-%d %H:%M")
    doc = doc.replace(
        "<p>Visual con criticidad por color y descripción externa debajo de cada elemento.</p>",
        f"<p>Reglas asignadas a más equipos en la consola de {html.escape(snapshot.client_name)} "
        f"({len(snapshot.computers)} equipos), consultada el {taken}.</p>",
        1,
    )
    doc = doc.replace(
        "<small>Edita nombres, criticidad, “Score” y descripción según tus datos.</small>",
        "<small>Fuente: Trend Micro Cloud One – Workload Security. Foto actual de la consola, no del periodo.</small>",
        1,
    )
    doc = doc.replace("<script>", "<script>" + TOGGLE_JS, 1)
    # En la plantilla el badge "#n" (absoluto, arriba a la derecha) tapa el final del título.
    doc = doc.replace("</head>", "<style>.card .title{padding-right:38px;}</style>\n</head>", 1)

    history.record(
        "top5_reglas_asignadas",
        start,
        end,
        {"total_equipos": len(snapshot.computers), "consultado": taken, "top5": top},
    )
    return doc
