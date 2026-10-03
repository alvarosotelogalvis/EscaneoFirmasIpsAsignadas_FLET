"""Vista 11 — Top 3 CVE con más intentos, por filial.

Sin equivalente en el portal original (la plantilla 11CvesMasIntentosv3.html existía pero nunca se
rellenaba). Cuenta los eventos de dbIntrusion del periodo por CVE dentro de cada filial y
reemplaza el `const DATA = [...]` del <script> de la plantilla, que dibuja una tarjeta por filial
con su top 3: CVE, severidad e intentos.

- El CVE sale del catálogo de reglas (`get_rules_catalog`, campo `CVE`, una lista), cruzando el
  identifier de la regla de "Reason"; la severidad es la de la regla. Los eventos genéricos del
  motor IPS no tienen regla ni CVE, así que no cuentan aquí (en jul-2026 fueron todos los eventos).
- Una regla puede cubrir varios CVE: su evento suma a cada uno, pero el total de la filial cuenta
  eventos, no la suma de los CVE.
- Siempre las 3 filiales de `FILIALES`, una debajo de otra; la que no tuvo intentos sobre CVE
  muestra un aviso (la plantilla la ocultaba). La barra de búsqueda/orden de la plantilla se oculta:
  la vista es una diapositiva. El adorno "sparkline" se reemplaza por la regla que detectó el CVE.

Revisable: una tabla de CVE por filial (con reserva) y el total de intentos de cada filial.
"""

import json
import re
from collections import Counter
from datetime import date

from src.config import Client
from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData
from src.services.monthly.review import CHOICE, INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.trend_data import get_rules_catalog
from src.services.monthly.views.common import FILIALES
from src.services.monthly.views.intrusion_common import parse_reason, period_events, short_text

TEMPLATE = "11CvesMasIntentosv3.html"
KIND = "top_cves_intentos"
TOP_N = 3
RESERVE = 3
RULE_CHARS = 70

# Severidad del catálogo de Trend Micro -> etiqueta en la revisión -> clave del JS de la plantilla.
SEVERITIES = {"critical": "Crítica", "high": "Alta", "medium": "Media", "low": "Baja"}
_JS_SEVERITY = {"Crítica": "critica", "Alta": "alta", "Media": "media", "Baja": "baja"}

_JS_FIXES = [
    # Total de la filial calculado en Python (eventos, no la suma de los CVE de la lista).
    ("const totalInLob = totalAttemptsInLob(filtered);",
     "const totalInLob = TOTALS[lob] ?? totalAttemptsInLob(filtered);"),
    # Mostrar también la filial sin intentos, con un aviso.
    ("if (filtered.length === 0) return;", ""),
    ('grid.className = "cve-grid";',
     'grid.className = "cve-grid";\n'
     '        if (!top3.length) { grid.innerHTML = \'<p class="empty">Sin intentos de intrusión sobre CVE '
     'conocidos en el periodo.</p>\'; }'),
    ('meta.textContent = "Top 3 CVE por intentos detectados";',
     'meta.textContent = `Top ${top3.length || 3} CVE por intentos detectados`;'),
    ("totalBadge.textContent = `Intentos totales: ${fmt(totalInLob)}`;",
     "totalBadge.textContent = `Intentos sobre CVE: ${fmt(totalInLob)}`;"),
    # La regla que detectó el CVE en lugar del adorno sin datos.
    ('spark.className = "sparkline";', 'spark.className = "rule";\n          spark.textContent = RULES[cve] || "";'),
    ('spark.setAttribute("aria-hidden", "true");', ""),
    # La etiqueta se armaba capitalizando la clave ("Critica", sin tilde).
    ('const toLabel = (sev) => (sev || "").charAt(0).toUpperCase() + (sev || "").slice(1);',
     "const toLabel = (sev) => (" + json.dumps({v: k for k, v in _JS_SEVERITY.items()}, ensure_ascii=False)
     + ")[sev] || sev;"),
    ('tip.textContent = "Franja vertical y sombra tonal según criticidad";',
     'tip.textContent = `Severidad ${toLabel(severidad)}`;'),
]

FIX_CSS = (
    ".toolbar{display:none;}"
    ".lob-grid{grid-template-columns:1fr;gap:18px;}"
    ".rule{font-size:12px;color:var(--muted);overflow-wrap:anywhere;}"
    ".empty{margin:0;color:var(--muted);font-size:13px;grid-column:1/-1;}"
)


def compute_top(checklist: ChecklistData, start: date, end: date, n: int, client: Client) -> tuple[dict[str, list[dict]], dict[str, int]]:
    """({filial: [{cve, severidad, intentos, regla}]} con los `n` CVE con más intentos,
    {filial: eventos con al menos un CVE})."""
    table = period_events(checklist, start, end)
    bank_idx, reason_idx = table.index("Banco"), table.index("Reason")

    catalog = None
    counts = {key.upper(): Counter() for key, _ in FILIALES}
    totals = {key.upper(): 0 for key, _ in FILIALES}
    info: dict[str, dict] = {}  # cve -> {severidad, regla} de la primera regla que lo detectó
    for row in table.rows:
        bank = str(row[bank_idx] or "").strip().upper()
        reason = parse_reason(row[reason_idx])
        if bank not in counts or not reason.is_rule:
            continue
        if catalog is None:
            catalog = {str(r.get("identifier")): r for r in get_rules_catalog(client).values()}
        rule = catalog.get(reason.identifier, {})
        cves = [str(c).strip() for c in rule.get("CVE") or [] if str(c).strip()]
        if not cves:
            continue
        totals[bank] += 1
        for cve in cves:
            counts[bank][cve] += 1
            info.setdefault(cve, {
                "severidad": SEVERITIES.get(str(rule.get("severity", "")).lower(), "Media"),
                "regla": short_text(f"Regla {reason.identifier} · {rule.get('name') or reason.name}", RULE_CHARS),
            })

    top = {
        key: [
            {"cve": cve, **info[cve], "intentos": events}
            for cve, events in sorted(counts[key.upper()].items(), key=lambda item: (-item[1], item[0]))[:n]
        ]
        for key, _ in FILIALES
    }
    return top, {key: totals[key.upper()] for key, _ in FILIALES}


def prepare(checklist: ChecklistData, start: date, end: date, client: Client) -> ViewReview:
    top, totals = compute_top(checklist, start, end, TOP_N + RESERVE, client)
    tables = [
        ReviewTable(
            key=key,
            title=f"{key} · CVE con más intentos",
            columns=[
                Column("cve", "CVE", TEXT, width=150),
                Column("severidad", "Severidad", CHOICE, choices=list(SEVERITIES.values()), width=120),
                Column("intentos", "Intentos", INT, width=80),
                Column("regla", "Regla", TEXT, width=260),
            ],
            rows=top[key],
            removable=True,
            note=f"En la vista salen los {TOP_N} primeros que no estén quitados, ordenados por intentos; "
                 "los siguientes son de reserva.",
        )
        for key, _ in FILIALES
    ]
    tables.append(ReviewTable(
        key="totales",
        title="Intentos sobre CVE por filial",
        columns=[
            Column("filial", "Filial", TEXT, editable=False, width=140),
            Column("intentos", "Intentos", INT, width=80),
        ],
        rows=[{"filial": key, "intentos": totals[key]} for key, _ in FILIALES],
        note="Eventos de reglas con CVE (un evento cuenta una vez aunque la regla cubra varios CVE). "
             "Es la base de la barra de cada filial.",
    ))
    return ViewReview(
        KIND, "Top 3 CVE con más intentos", tables,
        note="Los eventos genéricos del motor IPS no tienen CVE, así que no cuentan en esta vista.",
    )


def _payload(tables: dict[str, list[dict]]) -> dict:
    totals = {r["filial"]: r["intentos"] for r in tables["totales"]}
    return {
        key: {
            "total": totals.get(key, 0),
            "top3": sorted(tables[key], key=lambda r: r["intentos"], reverse=True)[:TOP_N],
        }
        for key, _ in FILIALES
    }


def _js(value) -> str:
    # "</" dentro de un <script> lo cerraría.
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def render(review: ViewReview, start: date, end: date) -> str:
    payload = _payload(review.current())
    data = [
        {"lob": key, "items": [
            {"cve": r["cve"], "intentos": r["intentos"], "severidad": _JS_SEVERITY.get(r["severidad"], "media")}
            for r in payload[key]["top3"]
        ]}
        for key, _ in FILIALES
    ]
    totals = {key: payload[key]["total"] for key, _ in FILIALES}
    rules = {r["cve"]: r["regla"] for key, _ in FILIALES for r in payload[key]["top3"]}

    doc = read_template(TEMPLATE)
    doc, replaced = re.subn(
        r"const DATA = \[.*?\n    \];",
        lambda _: f"const DATA = {_js(data)};\n    const TOTALS = {_js(totals)};\n    const RULES = {_js(rules)};",
        doc,
        count=1,
        flags=re.DOTALL,
    )
    if not replaced:
        raise ValueError(f"La plantilla '{TEMPLATE}' no tiene el bloque 'const DATA = [...]' esperado.")
    for old, new in _JS_FIXES:
        if old not in doc:
            raise ValueError(f"La plantilla '{TEMPLATE}' cambió: no se encontró '{old}'.")
        doc = doc.replace(old, new, 1)

    doc = doc.replace("Top 3 CVE por Línea de Negocio</div>", "Top 3 CVE con más intentos por filial</div>", 1)
    doc = doc.replace(
        "Detecciones de intentos de explotación — Agente Server & Workload Protection</div>",
        f"Periodo: {start.isoformat()} al {end.isoformat()} • Detecciones de intentos de explotación — "
        "Agente Server & Workload Protection</div>",
        1,
    )
    doc = doc.replace(
        "• UI con franja vertical y sombra por severidad",
        "• Severidad y CVE según el catálogo de reglas de Intrusion Prevention",
        1,
    )
    doc = doc.replace("</head>", f"<style>{FIX_CSS}</style>\n</head>", 1)

    history.record(KIND, start, end, history_data(review, _payload), client=review.client)
    return doc
