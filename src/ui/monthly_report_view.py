"""Pantalla del módulo "Informe mensual": origen de datos (checklist en Excel + histórico de KPIs),
periodo del informe y la lista de vistas a generar (ver src/services/monthly/catalog.py).

Comparte el panel de Actividad con el resto de la app, pero lleva su propio estado de ocupado:
así una carga del checklist en curso no bloquea el módulo de firmas, y viceversa.
"""

import asyncio
import calendar
from pathlib import Path
from datetime import date, datetime

import flet as ft

from src import theme
from src.services.monthly import history
from src.services.monthly.catalog import VIEWS, ReportView
from src.services.monthly.review import ViewReview
from src.services.monthly.checklist_loader import DATA_SHEETS, ChecklistData, ChecklistError, load_checklist
from src.services.monthly.settings import MonthlyReportSettings
from src.services.monthly.templates import open_in_browser, save_view
from src.ui.components import section_card, stat_tile, step_badge
from src.ui.log_panel import LogPanel
from src.ui.review_dialog import open_review_dialog
from src.utils.paths import monthly_output_dir


def _current_month_range(today: date) -> tuple[date, date]:
    last_day = calendar.monthrange(today.year, today.month)[1]
    return today.replace(day=1), today.replace(day=last_day)


class MonthlyReportView:
    def __init__(self, page: ft.Page, log_panel: LogPanel):
        self.page = page
        self.log_panel = log_panel
        self.settings = MonthlyReportSettings.load()
        self.checklist: ChecklistData | None = None
        self._busy = False
        self._auto_load_attempted = False

        self.path_field = ft.TextField(
            label="Archivo del checklist (.xlsx)",
            value=self.settings.effective_checklist_path(),
            read_only=True,
            expand=True,
            dense=True,
        )
        self.btn_pick = ft.OutlinedButton(
            "Seleccionar", icon=ft.Icons.FOLDER_OPEN_OUTLINED, on_click=self._on_pick_excel
        )
        self.btn_default_path = ft.TextButton(
            "Usar ruta por defecto",
            icon=ft.Icons.RESTART_ALT,
            tooltip="Vuelve a la ruta del checklist sincronizada desde SharePoint por OneDrive.",
            visible=bool(self.settings.checklist_path),
            on_click=self._on_use_default_path,
        )
        # Aún no implementado: cuando se conecte, leerá el checklist directo de SharePoint vía
        # Microsoft Graph en vez de la copia sincronizada por OneDrive.
        self.sharepoint_check = ft.Checkbox(
            label="Leer el checklist directamente desde SharePoint (próximamente)",
            value=False,
            disabled=True,
            tooltip="Próximamente: descargará el archivo desde SharePoint sin depender de la sincronización de OneDrive.",
        )
        self.btn_load = ft.FilledButton(
            "Cargar datos", icon=ft.Icons.DOWNLOAD_OUTLINED, on_click=self._on_load_click
        )
        self.btn_import_history = ft.TextButton(
            "Importar histórico anterior",
            icon=ft.Icons.HISTORY,
            tooltip="Trae el historial_kpis.json del portal anterior para no perder las comparaciones con meses previos.",
            on_click=self._on_import_history,
        )
        self.coverage_text = ft.Text("", size=12, color=theme.MUTED_LIGHT, selectable=True)

        start, end = _current_month_range(date.today())
        self.start_field = ft.TextField(
            label="Fecha inicio", value=start.isoformat(), width=150, dense=True,
            on_blur=self._on_period_change, on_submit=self._on_period_change,
        )
        self.end_field = ft.TextField(
            label="Fecha fin", value=end.isoformat(), width=150, dense=True,
            on_blur=self._on_period_change, on_submit=self._on_period_change,
        )

        self.progress = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        self.status_text = ft.Text(
            "Carga los datos del checklist para comenzar.", size=12, italic=True, selectable=True
        )

        self.review_check = ft.Checkbox(
            label="Revisar y corregir los datos antes de generar cada vista",
            value=self.settings.review_before_generate,
            tooltip="Muestra los datos calculados para corregir valores o quitar filas antes de crear la vista. "
                    "Lo corregido también queda en el histórico.",
            on_change=self._on_review_toggle,
        )

        self._stats_row = ft.Row(spacing=7)
        self._views_column = ft.Column(spacing=4)

    # ------------------------------------------------------------------ UI

    def build(self) -> ft.Control:
        self._refresh_stats(update=False)
        self._refresh_views(update=False)

        source_card = section_card(
            self.page,
            title="Datos de origen",
            icon=ft.Icons.TABLE_CHART_OUTLINED,
            subtitle="Checklist CWS Global (Excel) e histórico de KPIs de meses anteriores, ambos en SharePoint.",
            content=ft.Column(
                spacing=7,
                controls=[
                    ft.Row(spacing=5, controls=[self.path_field, self.btn_pick, self.btn_load]),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[self.sharepoint_check, self.btn_default_path],
                    ),
                    self._stats_row,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[self.coverage_text, self.btn_import_history],
                    ),
                    ft.Text(
                        f"Histórico de KPIs compartido (SharePoint): {self.settings.effective_history_path()}",
                        size=11, color=theme.MUTED_LIGHT, selectable=True,
                    ),
                ],
            ),
        )

        period_card = section_card(
            self.page,
            title="Periodo del informe",
            icon=ft.Icons.DATE_RANGE_OUTLINED,
            subtitle="Formato AAAA-MM-DD. Por defecto, el mes actual completo; solo se usan los datos de este rango.",
            content=ft.Row(
                spacing=5,
                controls=[
                    self.start_field,
                    ft.IconButton(
                        ft.Icons.CALENDAR_MONTH_OUTLINED, tooltip="Elegir fecha",
                        on_click=lambda e: self._open_date_picker(self.start_field),
                    ),
                    self.end_field,
                    ft.IconButton(
                        ft.Icons.CALENDAR_MONTH_OUTLINED, tooltip="Elegir fecha",
                        on_click=lambda e: self._open_date_picker(self.end_field),
                    ),
                ],
            ),
        )

        views_card = section_card(
            self.page,
            title="Vistas del informe",
            icon=ft.Icons.DASHBOARD_OUTLINED,
            subtitle="Cada vista se genera por separado y se abre en el navegador.",
            content=ft.Column(
                spacing=7,
                controls=[
                    self.review_check,
                    self._views_column,
                    ft.Row(spacing=5, controls=[self.progress, self.status_text]),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        controls=[
                            ft.TextButton(
                                "Abrir carpeta de vistas", icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                on_click=lambda e: open_in_browser(monthly_output_dir()),
                            ),
                        ],
                    ),
                ],
            ),
        )

        return ft.Column(spacing=9, controls=[source_card, period_card, views_card])

    def _check_history(self) -> None:
        """Verifica el histórico compartido y lo crea si es la primera vez (fusionando el local
        anterior y el del portal), avisando en Actividad."""
        try:
            if history.ensure():
                self.log_panel.log(
                    f"Se creó el histórico de KPIs compartido en {history.history_file()} con los meses del "
                    "portal anterior y los generados antes en esta máquina.",
                    "success",
                )
        except history.HistoryUnavailable as ex:
            self.log_panel.log(f"{ex} Las vistas no podrán guardar ni comparar KPIs hasta resolverlo.", "error")
        self._refresh_stats(update=False)

    def on_show(self) -> None:
        """Se llama cada vez que el usuario entra al módulo: la primera vez revisa el histórico
        compartido y carga el checklist (la ruta elegida o, si no hay, la ruta por defecto), desde el
        caché si el Excel no cambió."""
        if self._auto_load_attempted or self._busy or self.checklist:
            return
        self._auto_load_attempted = True
        self._check_history()
        path = self.settings.effective_checklist_path()
        if not Path(path).exists():
            self.log_panel.log(
                f"No se encontró el checklist en {path}. Verifica que la biblioteca de SharePoint esté "
                "sincronizada con OneDrive, o usa 'Seleccionar' para elegir otro archivo.",
                "warning",
            )
            return
        self.page.run_task(self._load_async)

    def _refresh_stats(self, update: bool = True) -> None:
        """Los contadores reflejan solo las filas dentro del periodo elegido (el checklist completo
        sigue en memoria para poder cambiar el periodo sin volver a leer el Excel)."""
        start = self._parse_date(self.start_field.value)
        end = self._parse_date(self.end_field.value)
        period_ok = bool(start and end and start <= end)

        counts: dict[str, int | None] = {}
        for sheet in DATA_SHEETS:
            if not self.checklist or sheet not in self.checklist.tables or not period_ok:
                counts[sheet] = None
            else:
                table = self.checklist.tables[sheet]
                counts[sheet] = len(table.filter_dates(DATA_SHEETS[sheet], start, end).rows)

        def fmt(value: int | None) -> str:
            return "—" if value is None else f"{value:,}".replace(",", ".")

        try:
            history_months = str(history.months_count())
        except history.HistoryUnavailable:
            history_months = "—"
        self._stats_row.controls = [
            stat_tile("Equipos en el periodo", fmt(counts["dbComputer"]), ft.Icons.COMPUTER_OUTLINED, theme.PRIMARY),
            stat_tile("Intrusiones en el periodo", fmt(counts["dbIntrusion"]), ft.Icons.GPP_MAYBE_OUTLINED, theme.WARNING),
            stat_tile("Meses en histórico", history_months, ft.Icons.HISTORY, theme.ACCENT),
        ]

        if not self.checklist:
            self.coverage_text.value = "Sin datos cargados."
        elif not period_ok:
            self.coverage_text.value = "Periodo inválido: revisa las fechas."
        else:
            text = f"Periodo: {start.isoformat()} → {end.isoformat()}"
            # Aviso útil si el mes aún no tiene registros (p. ej. el checklist se actualiza con retraso).
            empty = [sheet for sheet, n in counts.items() if n == 0]
            if empty:
                last_dates = []
                for sheet in empty:
                    span = self.checklist.date_range(sheet)
                    if span:
                        last_dates.append(f"{sheet} tiene datos hasta {span[1].isoformat()}")
                text += "   ·   Sin registros en el periodo" + (f" ({'; '.join(last_dates)})" if last_dates else "")
            self.coverage_text.value = text
        if update:
            self.page.update()

    def _refresh_views(self, update: bool = True) -> None:
        self._views_column.controls = [self._view_row(view) for view in VIEWS]
        if update:
            self.page.update()

    def _view_row(self, view: ReportView) -> ft.Control:
        ready = view.builder is not None
        if ready:
            action = ft.FilledButton(
                "Generar", icon=ft.Icons.OPEN_IN_BROWSER,
                disabled=self._busy or self.checklist is None,
                on_click=lambda e, v=view: self.page.run_task(self._generate_async, v),
            )
        else:
            action = ft.Container(
                content=ft.Text("Pronto", size=11, weight=ft.FontWeight.W_600, color=theme.MUTED_LIGHT, selectable=True),
                bgcolor=ft.Colors.with_opacity(0.12, theme.MUTED_LIGHT),
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            )
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=6, vertical=5),
            border=ft.Border.all(1, theme.border(self.page)),
            border_radius=10,
            content=ft.Row(
                spacing=10,
                controls=[
                    step_badge(view.number, active=ready),
                    ft.Column(
                        spacing=0,
                        expand=True,
                        controls=[
                            ft.Text(view.title, size=13, weight=ft.FontWeight.W_600, selectable=True),
                            ft.Text(view.sources, size=11, color=theme.MUTED_LIGHT, selectable=True),
                        ],
                    ),
                    ft.Icon(
                        ft.Icons.EDIT_NOTE, size=20, color=theme.PRIMARY,
                        tooltip="Permite revisar y corregir los datos antes de generar",
                        visible=view.reviewable,
                    ),
                    action,
                ],
            ),
        )

    def _set_busy(self, busy: bool, status: str = "") -> None:
        self._busy = busy
        self.progress.visible = busy
        if status:
            self.status_text.value = status
        self.btn_pick.disabled = busy
        self.btn_load.disabled = busy
        self.btn_default_path.disabled = busy
        self.btn_import_history.disabled = busy
        self.review_check.disabled = busy
        self._refresh_views(update=False)
        self.page.update()

    def _notify(self, message: str) -> None:
        dialog = ft.AlertDialog(
            title=ft.Text("Aviso", selectable=True),
            content=ft.Text(message, selectable=True),
            actions=[ft.TextButton("Aceptar", on_click=lambda e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)

    # ------------------------------------------------------------ periodo

    def _open_date_picker(self, field: ft.TextField) -> None:
        current = self._parse_date(field.value) or date.today()

        def on_change(e):
            if e.control.value:
                field.value = e.control.value.date().isoformat()
                self._refresh_stats()

        picker = ft.DatePicker(
            value=datetime(current.year, current.month, current.day),
            first_date=datetime(2020, 1, 1),
            last_date=datetime(2100, 12, 31),
            on_change=on_change,
        )
        self.page.show_dialog(picker)

    def _on_period_change(self, e) -> None:
        self._refresh_stats()

    @staticmethod
    def _parse_date(value: str | None) -> date | None:
        try:
            return date.fromisoformat((value or "").strip())
        except ValueError:
            return None

    def _read_period(self) -> tuple[date, date] | None:
        start = self._parse_date(self.start_field.value)
        end = self._parse_date(self.end_field.value)
        if not start or not end:
            self._notify("Las fechas del periodo deben tener el formato AAAA-MM-DD.")
            return None
        if start > end:
            self._notify("La fecha de inicio no puede ser mayor que la fecha de fin.")
            return None
        return start, end

    # ------------------------------------------------------------ acciones

    async def _on_pick_excel(self, e) -> None:
        files = await ft.FilePicker().pick_files(
            dialog_title="Selecciona el Checklist CWS Global",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["xlsx", "xlsm"],
        )
        if not files or not files[0].path:
            return
        self.settings.checklist_path = files[0].path
        self.settings.save()
        self.path_field.value = files[0].path
        self.btn_default_path.visible = True
        self.checklist = None
        self.log_panel.log(f"Checklist seleccionado: {files[0].path}", "info")
        await self._load_async()

    async def _on_use_default_path(self, e) -> None:
        self.settings.checklist_path = ""
        self.settings.save()
        self.path_field.value = self.settings.effective_checklist_path()
        self.btn_default_path.visible = False
        self.checklist = None
        self.log_panel.log(f"Se usará la ruta por defecto del checklist: {self.path_field.value}", "info")
        await self._load_async()

    def _on_load_click(self, e) -> None:
        self.page.run_task(self._load_async)

    async def _load_async(self) -> None:
        path = self.settings.effective_checklist_path()

        self._set_busy(True, "Cargando checklist...")
        self.log_panel.log("Cargando checklist del informe mensual...", "info")

        def progress_cb(message: str):
            self.status_text.value = message
            self.log_panel.log(message, "info")
            self.page.update()

        try:
            self.checklist = await asyncio.to_thread(load_checklist, path, progress_cb)
            if self.checklist.missing_sheets:
                self.log_panel.log(
                    "El checklist no tiene estas hojas (las vistas que dependen de ellas no podrán generarse): "
                    + ", ".join(self.checklist.missing_sheets),
                    "warning",
                )
            self.log_panel.log("Checklist listo para generar vistas.", "success")
            self._set_busy(False, "Checklist cargado.")
        except ChecklistError as ex:
            self.log_panel.log(str(ex), "error")
            self._set_busy(False, "No se pudo cargar el checklist.")
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"Error inesperado cargando el checklist: {ex}", "error")
            self._set_busy(False, "Ocurrió un error inesperado.")
        finally:
            self._refresh_stats()

    async def _on_import_history(self, e) -> None:
        files = await ft.FilePicker().pick_files(
            dialog_title="Selecciona el historial_kpis.json del portal anterior",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["json"],
        )
        if not files or not files[0].path:
            return
        try:
            imported = await asyncio.to_thread(history.import_legacy, files[0].path)
            self.log_panel.log(
                f"Histórico importado: {imported} registros nuevos (los meses que ya existían no se modificaron).",
                "success",
            )
        except (ValueError, OSError) as ex:
            self.log_panel.log(f"No se pudo importar el histórico: {ex}", "error")
        self._refresh_stats()

    def _on_review_toggle(self, e) -> None:
        self.settings.review_before_generate = bool(e.control.value)
        self.settings.save()

    def _report_failure(self, view: ReportView, ex: Exception) -> None:
        if isinstance(ex, (ChecklistError, FileNotFoundError, ValueError)):
            self.log_panel.log(f"No se pudo generar '{view.title}': {ex}", "error")
            self._set_busy(False, "No se pudo generar la vista.")
        else:
            self.log_panel.log(f"Error inesperado generando '{view.title}': {ex}", "error")
            self._set_busy(False, "Ocurrió un error inesperado.")

    def _publish(self, view: ReportView, html: str, start: date, end: date) -> None:
        path = save_view(html, view.key, start, end)
        open_in_browser(path)
        self.log_panel.log(f"Vista generada: {path.name}", "success")
        self._set_busy(False, f"'{view.title}' generada.")

    async def _generate_async(self, view: ReportView) -> None:
        period = self._read_period()
        if not period or not self.checklist:
            return
        start, end = period
        review_first = view.reviewable and self.settings.review_before_generate

        self._set_busy(True, f"{'Calculando datos de' if review_first else 'Generando'} '{view.title}'...")
        self.log_panel.log(f"Generando vista '{view.title}' ({start.isoformat()} a {end.isoformat()})...", "info")
        try:
            if not review_first:
                html = await asyncio.to_thread(view.builder, self.checklist, start, end)
                self._publish(view, html, start, end)
                return
            review = await asyncio.to_thread(view.prepare, self.checklist, start, end)
        except Exception as ex:  # noqa: BLE001
            self._report_failure(view, ex)
            return
        finally:
            self._refresh_stats()

        def on_cancel():
            self.log_panel.log(f"Generación de '{view.title}' cancelada en la revisión de datos.", "warning")
            self._set_busy(False, "Generación cancelada.")

        self.status_text.value = f"Revisa los datos de '{view.title}'..."
        self.page.update()
        open_review_dialog(
            self.page, review,
            on_confirm=lambda r: self.page.run_task(self._render_async, view, r, start, end),
            on_cancel=on_cancel,
        )

    async def _render_async(self, view: ReportView, review: ViewReview, start: date, end: date) -> None:
        self.status_text.value = f"Generando '{view.title}'..."
        self.page.update()
        changes = review.changes()
        try:
            html = await asyncio.to_thread(view.render, review, start, end)
            if changes:
                self.log_panel.log(
                    f"'{view.title}' se generó con {len(changes)} dato(s) corregido(s) en la revisión "
                    "(también quedan así en el histórico):",
                    "warning",
                )
                for change in changes:
                    self.log_panel.log(f"  {change}", "warning")
            self._publish(view, html, start, end)
        except Exception as ex:  # noqa: BLE001
            self._report_failure(view, ex)
        finally:
            self._refresh_stats()
