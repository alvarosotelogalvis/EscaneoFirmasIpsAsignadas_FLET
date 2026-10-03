"""Vista 10 — Top 5 equipos con más intentos de intrusión, por filial.

Sin equivalente en el portal original (la plantilla 10TopEquiposMasIntentosFilialesv2.html existía
pero nunca se rellenaba). Cuenta los eventos de dbIntrusion del periodo por equipo (columna
"Maquina", el nombre corto) dentro de cada filial y arma un bloque por filial con su top 5:
hostname, IP y eventos.

- La plantilla trae 4 bloques de ejemplo ("Banca Digital", "Retail"...); se reemplaza el grid
  entero por uno de 3 columnas con las filiales de `FILIALES`, en su orden. Una filial sin eventos
  muestra un aviso en vez de la lista.
- La IP sale de dbComputer ("Last IP Used" de la última foto del inventario hasta el fin del
  periodo), cruzando por nombre corto. No se toma de dbIntrusion: según la dirección del tráfico el
  equipo es el origen o el destino, y Excel convirtió algunas IPs en números.

Revisable: una tabla por filial con las filas de reserva; se pueden quitar equipos y corregir
hostname, IP o eventos.
"""

import html
import re
from collections import Counter
from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData, Table
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template
from src.services.monthly.views.common import FILIALES
from src.services.monthly.views.intrusion_common import format_int, period_events

TEMPLATE = "10TopEquiposMasIntentosFilialesv2.html"
KIND = "top_equipos_intentos"
TOP_N = 5
RESERVE = 5

COMPUTER_SHEET = "dbComputer"
COMPUTER_DATE = "Fecha Log"

_GRID_RE = re.compile(r'<section class="grid">.*?</section>', re.DOTALL)

# 3 filiales en vez de los 4 bloques de ejemplo; y un hostname largo (FQDN) no debe empujar la
# cantidad de eventos fuera del bloque.
FIX_CSS = (
    ".grid{grid-template-columns:repeat(3,minmax(0,1fr));}"
    "@media (max-width:1100px){.grid{grid-template-columns:1fr;}}"
    ".host{min-width:0;}"
    ".hostname{overflow-wrap:anywhere;}"
    ".empty{margin:0;padding:14px 4px;color:var(--muted);font-size:.92rem;}"
)


def _short_name(value) -> str:
    return str(value or "").strip().split(".")[0].strip().lower()


def _computer_ips(checklist: ChecklistData, end: date) -> dict[str, str]:
    """{nombre corto en minúsculas: IP} de la última foto de dbComputer hasta `end`."""
    table = checklist.table(COMPUTER_SHEET)
    date_idx = table.index(COMPUTER_DATE)
    table = Table(headers=table.headers, rows=[r for r in table.rows if r[date_idx].date() <= end])
    table = table.latest_snapshot(COMPUTER_DATE)
    name_idx, host_idx, ip_idx = table.index("Name"), table.index("Hostname"), table.index("Last IP Used")
    ips = {}
    for row in table.rows:
        ip = str(row[ip_idx] or "").strip()
        if not ip:
            continue
        for value in (row[name_idx], row[host_idx]):
            if _short_name(value):
                ips.setdefault(_short_name(value), ip)
    return ips


def compute_top(checklist: ChecklistData, start: date, end: date, n: int) -> dict[str, list[dict]]:
    """{filial: [{hostname, ip, eventos}]} con los `n` equipos con más eventos de cada filial."""
    table = period_events(checklist, start, end)
    bank_idx, host_idx = table.index("Banco"), table.index("Maquina")

    counts = {key.upper(): Counter() for key, _ in FILIALES}
    names: dict[str, str] = {}  # nombre corto en minúsculas -> como aparece la primera vez
    for row in table.rows:
        bank = counts.get(str(row[bank_idx] or "").strip().upper())
        host = str(row[host_idx] or "").strip()
        if bank is None or not host:
            continue
        names.setdefault(host.lower(), host)
        bank[host.lower()] += 1

    ips = _computer_ips(checklist, end)
    return {
        key: [
            {"hostname": names[host], "ip": ips.get(_short_name(host), ""), "eventos": events}
            for host, events in sorted(counts[key.upper()].items(), key=lambda item: (-item[1], item[0]))[:n]
        ]
        for key, _ in FILIALES
    }


def prepare(checklist: ChecklistData, start: date, end: date) -> ViewReview:
    top = compute_top(checklist, start, end, TOP_N + RESERVE)
    tables = [
        ReviewTable(
            key=key,
            title=f"{key} · equipos con más intentos",
            columns=[
                Column("hostname", "Equipo", TEXT, width=220),
                Column("ip", "IP", TEXT, width=130),
                Column("eventos", "Eventos", INT, width=80),
            ],
            rows=top[key],
            removable=True,
            note=f"En la vista salen los {TOP_N} primeros que no estén quitados, ordenados por eventos; "
                 "los siguientes son de reserva. La IP viene de dbComputer (vacía si el equipo no está ahí).",
        )
        for key, _ in FILIALES
    ]
    return ViewReview(KIND, "Top 5 equipos con más intentos", tables)


def _payload(tables: dict[str, list[dict]]) -> dict:
    return {
        key: sorted(tables[key], key=lambda r: r["eventos"], reverse=True)[:TOP_N]
        for key, _ in FILIALES
    }


def _block(key: str, card: int, items: list[dict]) -> str:
    if items:
        rows = "".join(
            f'<div class="item"><div class="rank">#{rank}</div>'
            f'<div class="host"><p class="hostname">{html.escape(item["hostname"])}</p>'
            f'<p class="ip">{html.escape(item["ip"] or "—")}</p></div>'
            f'<div class="events">{format_int(item["eventos"])}</div></div>'
            for rank, item in enumerate(items, start=1)
        )
    else:
        rows = '<p class="empty">Sin intentos de intrusión en el periodo.</p>'
    return (
        f'<div class="biz l{card}"><div class="biz-header">'
        f'<h3 class="biz-title">{html.escape(key)}</h3>'
        f'<span class="biz-badge"><span class="dot" style="background:var(--accent-l{card})"></span> Top {TOP_N}</span>'
        f'</div><div class="list">{rows}</div></div>'
    )


def render(review: ViewReview, start: date, end: date) -> str:
    payload = _payload(review.current())
    grid = '<section class="grid">' + "".join(_block(key, card, payload[key]) for key, card in FILIALES) + "</section>"

    doc = read_template(TEMPLATE)
    doc, replaced = _GRID_RE.subn(lambda _: grid, doc, count=1)
    if not replaced:
        raise ValueError(f"La plantilla '{TEMPLATE}' no tiene el bloque <section class=\"grid\"> esperado.")
    doc = doc.replace(
        "<p>Una página • Por línea de negocio • Hostname y cantidad de eventos (contenidos por el agente de IPS)</p>",
        f"<p>Periodo: {start.isoformat()} al {end.isoformat()} • Por filial • Hostname, IP y cantidad de "
        "eventos contenidos por el agente de IPS</p>",
        1,
    )
    doc = doc.replace("</head>", f"<style>{FIX_CSS}</style>\n</head>", 1)

    history.record(KIND, start, end, history_data(review, _payload))
    return doc


def build(checklist: ChecklistData, start: date, end: date) -> str:
    return render(prepare(checklist, start, end), start, end)
