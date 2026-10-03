"""Diálogos "Ver histórico" del cliente elegido: Vuln. Management (src/services/vuln_history.py) e
Informe mensual (src/services/monthly/history.py). Solo lectura."""

from datetime import datetime

import flet as ft

from src import theme

MAX_RUNS_SHOWN = 100


def _fmt_int(value) -> str:
    return f"{int(value or 0):,}".replace(",", ".")


def _fmt_datetime(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return value or "—"


def _cell(content, width: int) -> ft.Control:
    if isinstance(content, str):
        content = ft.Text(content, size=12, selectable=True)
    return ft.Container(content, width=width)


def _table(columns: list[tuple[str, int]], rows: list[list]) -> ft.Control:
    header = ft.Row(
        spacing=8,
        controls=[_cell(ft.Text(label, size=12, weight=ft.FontWeight.W_600, selectable=True), w) for label, w in columns],
    )
    body = [
        ft.Row(spacing=8, controls=[_cell(value, w) for value, (_, w) in zip(row, columns)])
        for row in rows
    ]
    return ft.Row(
        scroll=ft.ScrollMode.AUTO,
        controls=[ft.Column(spacing=6, controls=[header, ft.Divider(height=1), *body])],
    )


def _section(title: str, content: ft.Control) -> list[ft.Control]:
    return [ft.Text(title, size=14, weight=ft.FontWeight.W_700, color=theme.PRIMARY, selectable=True), content]


def _show(page: ft.Page, title: str, controls: list[ft.Control]) -> None:
    dialog = ft.AlertDialog(
        title=ft.Text(title, selectable=True),
        content=ft.Container(
            width=900,
            content=ft.Column(spacing=10, scroll=ft.ScrollMode.AUTO, height=480, controls=controls),
        ),
        actions=[ft.TextButton("Cerrar", on_click=lambda e: page.pop_dialog())],
    )
    page.show_dialog(dialog)


def _empty(text: str) -> ft.Control:
    return ft.Text(text, size=12, italic=True, color=theme.MUTED_LIGHT, selectable=True)


def open_vuln_history_dialog(page: ft.Page, client_name: str, history: dict, csv_url_of, open_url) -> None:
    """`history`: vuln_history.client_history(). `csv_url_of(run)` da el enlace de SharePoint del CSV
    si aún existe y `open_url(url)` lo abre en el navegador."""
    months = history.get("months", {})
    month_rows = [
        [
            month,
            _fmt_int(m.get("ejecuciones")),
            _fmt_int(m.get("reglas_asignadas")),
            _fmt_int(len(m.get("equipos", []))),
            _fmt_int(len(m.get("reglas", []))),
            _fmt_int(len(m.get("vulnerabilidades", []))),
            _fmt_int(m.get("fallos")),
            ", ".join(f"{k}: {_fmt_int(v)}" for k, v in sorted(m.get("por_filial", {}).items())) or "—",
        ]
        for month, m in sorted(months.items(), reverse=True)
    ]

    runs = list(reversed(history.get("runs", [])))[:MAX_RUNS_SHOWN]
    run_rows = []
    for run in runs:
        url = csv_url_of(run)
        if url:
            csv_control = ft.TextButton(
                "Abrir CSV", icon=ft.Icons.OPEN_IN_NEW, tooltip="Abre la copia guardada en SharePoint.",
                on_click=lambda e, u=url: open_url(u),
            )
        elif run.get("csv_eliminado"):
            csv_control = "Eliminado (más de 1 año)"
        else:
            csv_control = "No disponible"
        run_rows.append([
            _fmt_datetime(run.get("fecha")),
            run.get("usuario", "—"),
            run.get("csv_original", "—"),
            _fmt_int(run.get("filas")),
            _fmt_int(run.get("asignadas")),
            _fmt_int(run.get("ya_asignadas")),
            _fmt_int(run.get("errores")),
            run.get("estado", "—"),
            csv_control,
        ])

    controls = _section(
        "Totales por mes",
        _table(
            [("Mes", 70), ("Ejecuciones", 85), ("Reglas asignadas", 115), ("Equipos", 70), ("Reglas distintas", 110),
             ("Vulnerabilidades", 115), ("Fallos", 60), ("Por filial", 220)],
            month_rows,
        ) if month_rows else _empty("Aún no hay asignaciones registradas para este cliente."),
    )
    controls += _section(
        f"Ejecuciones de \"Asignar\" (las {MAX_RUNS_SHOWN} más recientes)" if len(history.get("runs", [])) > MAX_RUNS_SHOWN
        else "Ejecuciones de \"Asignar\"",
        _table(
            [("Fecha", 115), ("Usuario", 190), ("Archivo", 190), ("Filas", 55), ("Asignadas", 75), ("Ya asignadas", 90),
             ("Errores", 60), ("Estado", 80), ("CSV", 170)],
            run_rows,
        ) if run_rows else _empty("Sin ejecuciones."),
    )
    controls.append(_empty(
        "Reglas asignadas cuenta cada par regla × equipo que Trend Micro aceptó; lo que ya estaba asignado no suma. "
        "Los CSV se conservan un año; después se borran y la ejecución queda registrada."
    ))
    _show(page, f"Histórico de Vuln. Management · {client_name}", controls)


def open_monthly_history_dialog(page: ft.Page, client_name: str, months: dict, titles: dict[str, str]) -> None:
    """`months`: history.client_months(); `titles`: {kind del histórico: título de la vista}."""
    rows = []
    for month, kinds in sorted(months.items(), reverse=True):
        generated = max((entry.get("fecha_generacion", "") for entry in kinds.values()), default="")
        edited = [titles.get(kind, kind) for kind, entry in kinds.items() if entry.get("data", {}).get("editado")]
        rows.append([
            month,
            ", ".join(sorted(titles.get(kind, kind) for kind in kinds)),
            _fmt_datetime(generated) if generated else "—",
            ", ".join(edited) or "—",
        ])
    content = _table(
        [("Mes", 70), ("Vistas con KPI guardado", 430), ("Última generación", 120), ("Con datos corregidos", 220)], rows,
    ) if rows else _empty("Aún no hay KPIs guardados para este cliente.")
    _show(page, f"Histórico del informe mensual · {client_name}", [
        *_section("KPIs por mes", content),
        _empty("Cada vista guarda su KPI del mes (el mes de la fecha fin del periodo); regenerarla lo reemplaza."),
    ])
