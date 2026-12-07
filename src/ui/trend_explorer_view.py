"""Pantalla del módulo "Datos de Trend Micro": lo que la app consulta a la API de un cliente
(equipos, reglas IPS y grupos/filiales), para buscar, filtrar, ver el detalle completo de cada uno
y exportar a Excel con los campos que elija el usuario. Solo lectura; la ven todos los usuarios.

Los datos salen del caché del día (src/services/trend_cache.py): si ya hay de hoy se pregunta si
usarlos o consultar de nuevo. El modelo (filas, filtros, relaciones, exportación) está en
src/services/trend_explorer.py.
"""

import asyncio
import os

import flet as ft
import requests

from src import theme
from src.config import ClientStore
from src.services import trend_cache
from src.services.report_builder import timestamped_filename
from src.services.trend_explorer import ALL, CALC, COLUMNS, FILTERS, TITLES, Dataset
from src.services.trendmicro_api import TrendMicroApiError
from src.ui.components import section_card
from src.ui.fresh_data_dialog import choose_trend_refresh
from src.ui.log_panel import LogPanel
from src.utils.paths import trend_output_dir

PAGE_SIZE = 100
MAX_RELATION_ITEMS = 300
KINDS = (trend_cache.COMPUTERS, trend_cache.RULES, trend_cache.GROUPS)


def _fmt_int(value: int) -> str:
    return f"{value:,}".replace(",", ".")


class TrendExplorerView:
    def __init__(self, page: ft.Page, log_panel: LogPanel, store: ClientStore):
        self.page = page
        self.log_panel = log_panel
        self.store = store
        self.selected_client_name: str | None = None
        self.dataset: Dataset | None = None
        self.kind = trend_cache.COMPUTERS
        self.filters: dict[str, str] = {}
        self.search = ""
        self.matches: list[int] = []
        self.page_index = 0
        self._busy = False

        self.client_dropdown = ft.Dropdown(
            label="Cliente", options=self._client_options(), width=260, dense=True, on_select=self._on_client_change,
        )
        self.btn_load = ft.FilledButton(
            "Consultar datos", icon=ft.Icons.CLOUD_DOWNLOAD_OUTLINED, disabled=True,
            on_click=lambda e: self.page.run_task(self._load_async),
        )
        self.progress = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        self.status_text = ft.Text("Elige un cliente y consulta sus datos.", size=12, italic=True, selectable=True)
        self.summary_text = ft.Text("", size=12, color=theme.MUTED_LIGHT, selectable=True)

        self.kind_buttons = ft.Row(spacing=6)
        self.search_field = ft.TextField(
            label="Buscar en todos los campos", prefix_icon=ft.Icons.SEARCH, dense=True, expand=True,
            hint_text="hostname, IP, CVE, identifier, nombre…", on_submit=self._on_search,
        )
        self.filters_row = ft.Row(spacing=6, wrap=True)
        self.result_text = ft.Text("", size=12, selectable=True)
        self.btn_prev = ft.IconButton(ft.Icons.CHEVRON_LEFT, tooltip="Anterior", on_click=lambda e: self._go_page(-1))
        self.btn_next = ft.IconButton(ft.Icons.CHEVRON_RIGHT, tooltip="Siguiente", on_click=lambda e: self._go_page(1))
        self.btn_export = ft.OutlinedButton(
            "Exportar a Excel", icon=ft.Icons.TABLE_VIEW_OUTLINED, on_click=lambda e: self._open_export_dialog(),
        )
        self.table_holder = ft.Column(spacing=0)
        self.data_card_body = ft.Column(spacing=8, visible=False)

    # ------------------------------------------------------------------ UI

    def build(self) -> ft.Control:
        source_card = section_card(
            self.page,
            title="Cliente",
            icon=ft.Icons.BUSINESS_OUTLINED,
            subtitle="Consulta en Trend Micro los equipos, las reglas IPS y los grupos/filiales del cliente (solo "
                     "lectura). Si ya hay datos de hoy, se pregunta si usarlos o consultar de nuevo.",
            content=ft.Column(
                spacing=6,
                controls=[
                    ft.Row(spacing=8, controls=[self.client_dropdown, self.btn_load, self.progress]),
                    self.status_text,
                    self.summary_text,
                ],
            ),
        )
        self.data_card_body.controls = [
            self.kind_buttons,
            ft.Row(
                spacing=6,
                controls=[
                    self.search_field,
                    ft.FilledButton("Buscar", icon=ft.Icons.SEARCH, on_click=self._on_search),
                    ft.TextButton("Limpiar", icon=ft.Icons.CLEAR_ALL, on_click=self._on_clear),
                ],
            ),
            self.filters_row,
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Row(spacing=0, controls=[self.btn_prev, self.result_text, self.btn_next]),
                    self.btn_export,
                ],
            ),
            ft.Text("Haz clic en una fila para ver todos sus campos y relaciones.", size=11, color=theme.MUTED_LIGHT),
            ft.Row(scroll=ft.ScrollMode.AUTO, controls=[self.table_holder]),
        ]
        data_card = section_card(
            self.page, title="Datos", icon=ft.Icons.STORAGE_OUTLINED, content=self.data_card_body,
        )
        return ft.Column(spacing=9, controls=[source_card, data_card])

    def on_show(self) -> None:
        self.client_dropdown.options = self._client_options()
        if self.selected_client_name not in self.store.names():
            self.selected_client_name = None
            self.client_dropdown.value = None
        self.btn_load.disabled = self._busy or not self.selected_client_name
        self.page.update()

    refresh_clients = on_show

    def _client_options(self) -> list[ft.dropdown.Option]:
        return [ft.dropdown.Option(key=name, text=name) for name in self.store.names()]

    def _on_client_change(self, e) -> None:
        self.selected_client_name = self.client_dropdown.value
        self.dataset = None
        self.data_card_body.visible = False
        self.summary_text.value = ""
        self.btn_load.disabled = self._busy or not self.selected_client_name
        self.status_text.value = "Consulta los datos del cliente."
        self.page.update()

    def _set_busy(self, busy: bool, status: str = "") -> None:
        self._busy = busy
        self.progress.visible = busy
        self.btn_load.disabled = busy or not self.selected_client_name
        self.client_dropdown.disabled = busy
        self.btn_export.disabled = busy
        if status:
            self.status_text.value = status
        self.page.update()

    def _notify(self, title: str, message: str, actions: list | None = None) -> None:
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(title, selectable=True),
            content=ft.Text(message, selectable=True),
            actions=actions or [ft.TextButton("Aceptar", on_click=lambda e: self.page.pop_dialog())],
        ))

    # ------------------------------------------------------------------ carga

    async def _load_async(self) -> None:
        client = self.store.get(self.selected_client_name or "")
        if not client:
            return
        refresh = await choose_trend_refresh(self.page, client.name, KINDS, "unos minutos")
        if refresh is None:
            return
        self._set_busy(True, f"Consultando los datos de {client.name}...")
        try:
            data, times = {}, {}
            for kind in KINDS:
                label = trend_cache.LABELS[kind]
                reuse = not refresh and trend_cache.today_time(client.name, kind)
                self.status_text.value = f"{'Leyendo' if reuse else 'Descargando'} {label} de {client.name}..."
                self.page.update()

                def progress(count: int, label=label) -> None:
                    self.status_text.value = f"Descargando {label} de {client.name}... ({_fmt_int(count)})"
                    self.page.update()

                data[kind], times[kind] = await asyncio.to_thread(
                    trend_cache.get, client, kind, refresh=refresh, on_progress=progress,
                )
            dataset = await asyncio.to_thread(
                Dataset, client.name, data[trend_cache.COMPUTERS], data[trend_cache.RULES], data[trend_cache.GROUPS], times,
            )
            await asyncio.to_thread(lambda: [dataset.rows(kind) for kind in KINDS])
        except (TrendMicroApiError, requests.RequestException, ValueError, OSError) as ex:
            self.log_panel.log(f"Datos de Trend Micro · no se pudieron consultar los datos de {client.name}: {ex}", "error")
            self._set_busy(False, "No se pudieron consultar los datos.")
            return

        self.dataset = dataset
        self.summary_text.value = "   ·   ".join(
            f"{TITLES[kind]}: {_fmt_int(len(dataset.objects[kind]))} (consultados a las {times[kind]:%H:%M})"
            for kind in KINDS
        )
        self.log_panel.log(f"Datos de Trend Micro · {client.name}: {self.summary_text.value}", "info")
        self.data_card_body.visible = True
        self._select_kind(self.kind, update=False)
        self._set_busy(False, f"Datos de {client.name} listos.")

    # ------------------------------------------------------------------ tabla

    def _select_kind(self, kind: str, update: bool = True) -> None:
        self.kind = kind
        self.filters = {}
        self.search = ""
        self.search_field.value = ""
        self.kind_buttons.controls = [
            (ft.FilledButton if k == kind else ft.OutlinedButton)(
                f"{TITLES[k]} ({_fmt_int(len(self.dataset.objects[k]))})", on_click=lambda e, k=k: self._select_kind(k),
            )
            for k in KINDS
        ]
        self.filters_row.controls = [self._filter_dropdown(f.label, f.field) for f in FILTERS[kind]]
        self._apply(update)

    def _filter_dropdown(self, label: str, field: str) -> ft.Control:
        options = [ft.dropdown.Option(key=ALL, text=ALL)] + [
            ft.dropdown.Option(key=value, text=f"{value} ({_fmt_int(count)})")
            for value, count in self.dataset.filter_options(self.kind, field)
        ]
        return ft.Dropdown(
            label=label, options=options, value=ALL, width=240 if field == "platform" else 190, dense=True,
            on_select=lambda e, f=field: self._on_filter(f, e.control.value),
        )

    def _on_filter(self, field: str, value: str) -> None:
        self.filters[field] = value
        self._apply()

    def _on_search(self, e) -> None:
        self.search = self.search_field.value or ""
        self._apply()

    def _on_clear(self, e) -> None:
        self._select_kind(self.kind)

    def _apply(self, update: bool = True) -> None:
        self.matches = self.dataset.query(self.kind, self.search, self.filters)
        self.page_index = 0
        self._render_table(update)

    def _go_page(self, delta: int) -> None:
        last = max(0, (len(self.matches) - 1) // PAGE_SIZE)
        self.page_index = min(max(0, self.page_index + delta), last)
        self._render_table()

    def _render_table(self, update: bool = True) -> None:
        total = len(self.matches)
        start = self.page_index * PAGE_SIZE
        shown = self.matches[start:start + PAGE_SIZE]
        self.result_text.value = (
            f"{_fmt_int(total)} resultado(s) · mostrando {_fmt_int(start + 1)}–{_fmt_int(start + len(shown))}"
            if total else "Sin resultados con esos filtros."
        )
        self.btn_prev.disabled = self.page_index == 0
        self.btn_next.disabled = start + PAGE_SIZE >= total
        self.btn_export.disabled = self._busy or not total

        columns = COLUMNS[self.kind]
        rows = self.dataset.rows(self.kind)
        self.table_holder.controls = [ft.DataTable(
            columns=[ft.DataColumn(ft.Text(c.label, size=12, weight=ft.FontWeight.W_600)) for c in columns],
            rows=[
                ft.DataRow(
                    cells=[
                        ft.DataCell(ft.Container(
                            ft.Text(rows[idx].get(c.field, ""), size=12, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                                    tooltip=rows[idx].get(c.field, "") or None),
                            width=c.width,
                        ))
                        for c in columns
                    ],
                    on_select_change=lambda e, i=idx: self._open_detail(i),
                )
                for idx in shown
            ],
            column_spacing=14,
            data_row_min_height=30,
            data_row_max_height=34,
            heading_row_height=36,
            show_checkbox_column=False,
        )]
        if update:
            self.page.update()

    # ------------------------------------------------------------------ detalle

    def _open_detail(self, idx: int) -> None:
        kind = self.kind
        row = self.dataset.rows(kind)[idx]
        obj = self.dataset.object(kind, idx)
        title = row.get("hostName") or row.get("name") or f"ID {row.get('ID')}"
        fields = sorted(row.items(), key=lambda item: (not item[0].startswith(CALC), item[0]))
        fields_column = ft.Column(spacing=2)
        relations = []
        for relation in self.dataset.relations(kind, obj):
            items = relation.items[:MAX_RELATION_ITEMS]
            extra = len(relation.items) - len(items)
            relations.append(ft.ExpansionTile(
                title=ft.Text(relation.title, size=13, weight=ft.FontWeight.W_600),
                expanded=len(relation.items) <= 3,
                controls=[ft.Text(item, size=12, selectable=True) for item in items]
                + ([ft.Text(f"… y {_fmt_int(extra)} más (usa Exportar a Excel para verlos todos).", size=11, italic=True)]
                   if extra else []),
            ))

        def render_fields(text: str = "") -> None:
            needle = text.casefold().strip()
            fields_column.controls = [
                ft.Row(
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                    controls=[
                        ft.Container(ft.Text(key, size=12, weight=ft.FontWeight.W_600, selectable=True), width=260),
                        ft.Text(value or "—", size=12, selectable=True, expand=True),
                    ],
                )
                for key, value in fields
                if not needle or needle in key.casefold() or needle in (value or "").casefold()
            ]

        def on_filter(e) -> None:
            render_fields(e.control.value or "")
            self.page.update()

        render_fields()
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"{TITLES[kind]} · {title}", selectable=True),
            content=ft.Container(
                width=920,
                content=ft.Column(
                    height=520,
                    scroll=ft.ScrollMode.AUTO,
                    spacing=8,
                    controls=[
                        *relations,
                        ft.Divider(),
                        ft.TextField(label="Filtrar campos", prefix_icon=ft.Icons.FILTER_LIST, dense=True, on_change=on_filter),
                        fields_column,
                    ],
                ),
            ),
            actions=[ft.TextButton("Cerrar", on_click=lambda e: self.page.pop_dialog())],
        ))

    # ------------------------------------------------------------------ exportar

    def _open_export_dialog(self) -> None:
        kind = self.kind
        fields = self.dataset.all_fields(kind)
        visible = {c.field for c in COLUMNS[kind]}
        checks = {field: ft.Checkbox(label=field, value=field in visible) for field in fields}
        checks_column = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO, height=340)
        count_text = ft.Text("", size=12)

        def refresh_list(text: str = "") -> None:
            needle = text.casefold().strip()
            checks_column.controls = [cb for field, cb in checks.items() if not needle or needle in field.casefold()]
            count_text.value = f"{sum(cb.value for cb in checks.values())} de {len(fields)} campos seleccionados."

        def set_all(value) -> None:
            for field, cb in checks.items():
                cb.value = value(field)
            refresh_list(search.value or "")
            self.page.update()

        def on_change(e) -> None:
            refresh_list(search.value or "")
            self.page.update()

        for cb in checks.values():
            cb.on_change = on_change
        search = ft.TextField(
            label="Buscar campo", prefix_icon=ft.Icons.SEARCH, dense=True,
            on_change=lambda e: (refresh_list(e.control.value or ""), self.page.update()),
        )
        refresh_list()

        def do_export(e) -> None:
            chosen = [field for field, cb in checks.items() if cb.value]
            if not chosen:
                count_text.value = "Elige al menos un campo."
                self.page.update()
                return
            self.page.pop_dialog()
            self.page.run_task(self._export_async, kind, list(self.matches), chosen)

        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"Exportar a Excel · {TITLES[kind]}", selectable=True),
            content=ft.Container(
                width=560,
                content=ft.Column(
                    spacing=8,
                    tight=True,
                    controls=[
                        ft.Text(
                            f"Se exportan las {_fmt_int(len(self.matches))} filas que cumplen la búsqueda y los "
                            f"filtros actuales. Elige los campos (los que empiezan con \"{CALC.strip()}\" los calcula "
                            "la app a partir de las relaciones).",
                            size=12, selectable=True,
                        ),
                        search,
                        ft.Row(spacing=4, controls=[
                            ft.TextButton("Todos", on_click=lambda e: set_all(lambda f: True)),
                            ft.TextButton("Ninguno", on_click=lambda e: set_all(lambda f: False)),
                            ft.TextButton("Columnas visibles", on_click=lambda e: set_all(lambda f: f in visible)),
                        ]),
                        checks_column,
                        count_text,
                    ],
                ),
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda e: self.page.pop_dialog()),
                ft.FilledButton("Exportar", icon=ft.Icons.DOWNLOAD, on_click=do_export),
            ],
        ))

    async def _export_async(self, kind: str, indices: list[int], fields: list[str]) -> None:
        client = self.dataset.client_name
        safe_client = "".join(c if c.isalnum() else "_" for c in client)
        path = trend_output_dir() / timestamped_filename(f"{TITLES[kind].split(' ')[0]}_{safe_client}")
        self._set_busy(True, f"Exportando {_fmt_int(len(indices))} filas a Excel...")
        try:
            await asyncio.to_thread(self.dataset.export, kind, indices, fields, path)
        except OSError as ex:
            self.log_panel.log(f"Datos de Trend Micro · no se pudo exportar: {ex}", "error")
            self._set_busy(False, "No se pudo exportar.")
            return
        self.log_panel.log(f"Datos de Trend Micro · exportado {path.name} ({_fmt_int(len(indices))} filas, {len(fields)} campos).", "success")
        self._set_busy(False, f"Exportado: {path.name}")
        self._notify(
            "Exportación lista",
            f"Se guardó {path.name} en {path.parent}.",
            actions=[
                ft.TextButton("Abrir carpeta", on_click=lambda e: (self.page.pop_dialog(), os.startfile(path.parent))),
                ft.FilledButton("Abrir archivo", on_click=lambda e: (self.page.pop_dialog(), os.startfile(path))),
            ],
        )
