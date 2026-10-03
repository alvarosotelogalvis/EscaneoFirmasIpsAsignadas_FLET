"""Vista 5 — Sistemas operativos obsoletos.

Portada de ModuloConstruirVistaOSObsoletos del portal original. Cuenta los equipos de dbComputer
por "Platform", se queda con los SO que la hoja "Politicas sin dueño y SO" marca como "Obsoleto"
(columnas E:F, "Sistema operativo" / "Estado") y dibuja la gráfica de barras de
OS_obsoletos2.html (Chart.js desde CDN: necesita internet para verse).

Diferencia con el original: se usa solo la foto más reciente de dbComputer dentro del periodo
(`Table.latest_snapshot`).

Revisable (ver review.py): antes de generar se puede corregir el nombre o la cantidad de cada SO,
o quitar filas.
"""

import json
from collections import Counter
from datetime import date

from src.services.monthly import history
from src.services.monthly.checklist_loader import ChecklistData, ChecklistError
from src.services.monthly.review import INT, TEXT, Column, ReviewTable, ViewReview, history_data
from src.services.monthly.templates import read_template

SHEET = "dbComputer"
DATE_COLUMN = "Fecha Log"
REFERENCE_SHEET = "Politicas sin dueño y SO"
TEMPLATE = "OS_obsoletos2.html"

# Columnas E y F de la hoja de referencia (0-based).
REF_OS_COL = 4
REF_STATE_COL = 5

PALETTE = [
    "#3f6ad8", "#45b08c", "#f59e0b", "#ef4444", "#8b5cf6",
    "#06b6d4", "#f97316", "#ec4899", "#14b8a6", "#a855f7",
    "#0ea5e9", "#d97706",
]

HEADER_CSS = (
    ".header-card{background:linear-gradient(135deg,#e8f0fe 0%,#dce8fb 100%);"
    "border-radius:12px;padding:16px 20px;margin-bottom:12px;}"
    ".header-title{font-size:18px;font-weight:700;color:#1a1a2e;margin:0 0 4px 0;}"
    ".header-subtitle{font-size:12px;color:#6b7280;margin:0 0 8px 0;}"
    ".header-tags{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;}"
    ".tag{background:white;border:1px solid #d1d5db;border-radius:20px;"
    "padding:3px 12px;font-size:11px;color:#374151;}"
)

HEADER_HTML = (
    '<div class="header-card">'
    '<h2 class="header-title">Inventario de Sistemas Operativos — Resumen</h2>'
    '<p class="header-subtitle">Visual para presentar: top por cantidad, '
    "estado de soporte, riesgo por familia y por área.</p>"
    '<div class="header-tags">'
    '<span class="tag">EOL = Fin de soporte</span>'
    '<span class="tag">Soporte extendido = contrato</span>'
    '<span class="tag">BYOD = dispositivos personales</span>'
    "</div>"
    "</div>"
)


def obsolete_systems(checklist: ChecklistData) -> set[str]:
    rows = checklist.raw(REFERENCE_SHEET)
    header_idx = next(
        (
            i for i, row in enumerate(rows[:15])
            if len(row) > REF_STATE_COL and str(row[REF_OS_COL] or "").strip().lower() == "sistema operativo"
        ),
        None,
    )
    if header_idx is None:
        raise ChecklistError(
            f"No se encontró la columna 'Sistema operativo' (columna E) en la hoja '{REFERENCE_SHEET}'."
        )
    return {
        str(row[REF_OS_COL]).strip()
        for row in rows[header_idx + 1:]
        if len(row) > REF_STATE_COL
        and row[REF_OS_COL] not in (None, "")
        and str(row[REF_STATE_COL] or "").strip().lower() == "obsoleto"
    }


def compute_metrics(checklist: ChecklistData, start: date, end: date) -> list[tuple[str, int]]:
    """[(sistema operativo obsoleto, cantidad de equipos)] de mayor a menor."""
    table = checklist.table(SHEET).filter_dates(DATE_COLUMN, start, end).latest_snapshot(DATE_COLUMN)
    if not table.rows:
        raise ChecklistError(
            f"La hoja '{SHEET}' no tiene registros entre {start.isoformat()} y {end.isoformat()}."
        )
    obsolete = obsolete_systems(checklist)
    platform_idx = table.index("Platform")
    counts = Counter(str(row[platform_idx]).strip() for row in table.rows if row[platform_idx])
    return sorted(((name, n) for name, n in counts.items() if name in obsolete), key=lambda x: x[1], reverse=True)


def _dynamic_script(results: list[tuple[str, int]]) -> str:
    chart_data = [
        {"nombre": name, "valor": qty, "color": PALETTE[i % len(PALETTE)]} for i, (name, qty) in enumerate(results)
    ]
    height = max(200, len(results) * 35 + 80)
    return f"""
<script>
  window.addEventListener('load', function() {{
    document.body.style.padding = '8px';
    var card = document.querySelector('.card');
    if (card) {{ card.style.padding = '10px 15px'; card.style.marginTop = '0'; }}

    var endLabelsPlugin = {{
      id: 'endLabels',
      afterDatasetsDraw: function(ch) {{
        var ctx = ch.ctx;
        ch.data.datasets.forEach(function(dataset, i) {{
          ch.getDatasetMeta(i).data.forEach(function(bar, index) {{
            ctx.save();
            ctx.fillStyle = '#333';
            ctx.font = 'bold 11px Arial';
            ctx.textAlign = 'left';
            ctx.textBaseline = 'middle';
            ctx.fillText(dataset.data[index], bar.x + 5, bar.y);
            ctx.restore();
          }});
        }});
      }}
    }};
    Chart.register(endLabelsPlugin);

    chart.options.layout = {{ padding: {{ right: 45 }} }};
    document.querySelector('.chart-container').style.height = '{height}px';
    chart.resize();

    actualizarGrafico({json.dumps(chart_data, ensure_ascii=False)});
    cambiarTitulo('OS Obsoletos detectados ({len(results)} tipos)');
  }});
</script>
"""


def prepare(checklist: ChecklistData, start: date, end: date) -> ViewReview:
    results = compute_metrics(checklist, start, end)
    table = ReviewTable(
        key="so",
        title="Sistemas operativos obsoletos",
        columns=[
            Column("so", "Sistema operativo", TEXT, width=320),
            Column("equipos", "Equipos", INT),
        ],
        rows=[{"so": name, "equipos": qty} for name, qty in results],
        removable=True,
        note="La gráfica se ordena de mayor a menor cantidad de equipos.",
    )
    return ViewReview("os_obsoletos", "Sistemas operativos obsoletos", [table])


def _payload(tables: dict[str, list[dict]]) -> dict:
    rows = tables["so"]
    return {
        "total": sum(r["equipos"] for r in rows),
        "cantidad_tipos": len(rows),
        "por_so": {r["so"]: r["equipos"] for r in rows},
    }


def render(review: ViewReview, start: date, end: date) -> str:
    rows = sorted(review.current()["so"], key=lambda r: r["equipos"], reverse=True)
    results = [(r["so"], r["equipos"]) for r in rows]

    doc = read_template(TEMPLATE)
    doc = doc.replace("</head>", f"<style>{HEADER_CSS}</style>\n</head>", 1)
    doc = doc.replace("<body>", "<body>\n" + HEADER_HTML, 1)
    doc = doc.replace("</body>", _dynamic_script(results) + "</body>", 1)

    history.record("os_obsoletos", start, end, history_data(review, _payload))
    return doc


def build(checklist: ChecklistData, start: date, end: date) -> str:
    return render(prepare(checklist, start, end), start, end)
