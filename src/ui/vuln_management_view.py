"""Pantalla del módulo "Análisis Vuln. Management": se elige un cliente y el CSV (UTF-8, delimitado
por comas; formato en src/services/vuln_csv_loader.py) y desde ahí se asignan las reglas IPS a los
equipos o se verifica si ya las tienen (lógica en src/services/vuln_assigner.py).

Comparte el panel de Actividad con el resto de la app y lleva su propio estado de ocupado, igual
que el módulo de Informe mensual. La selección de cliente es propia del módulo (no la del Gestor de
Firmas), pero ambas leen la misma lista de clientes (`ClientStore`).

Pensado para archivos grandes: en pantalla solo se muestran totales y progreso; el detalle fila
por fila va al Excel de resultado en output/vuln_management/, que también se sube al histórico
compartido (src/services/vuln_history.py) en cada "Asignar" y "Verificar".
"""

import asyncio
import os
import threading
import time
from pathlib import Path

import flet as ft
import requests

from src import theme
from src.config import Client, ClientStore
from src.services import app_store, trend_cache
from src.services import vuln_assigner as va
from src.services import vuln_history
from src.services.report_builder import build_vuln_results_report, timestamped_filename
from src.services.trendmicro_api import (
    OperationCancelled,
    TrendMicroApiError,
    TrendMicroAuthError,
    TrendMicroClient,
    TrendMicroConnectionError,
)
from src.services.vuln_csv_loader import (
    COLUMN_SPECS,
    EXPECTED_HEADERS,
    VulnCsvError,
    VulnRow,
    load_vuln_csv,
    template_preview,
    write_template,
    write_vuln_csv,
)
from src.ui.components import section_card, stat_tile
from src.ui.fresh_data_dialog import choose_trend_refresh
from src.ui.history_dialog import open_vuln_history_dialog
from src.ui.log_panel import LogPanel
from src.utils.paths import vuln_output_dir

# Cada cuántos equipos se escribe el avance de la asignación en Actividad (para no saturarla).
LOG_EVERY_COMPUTERS = 50
# Mínimo de segundos entre refrescos de pantalla durante la asignación.
UI_REFRESH_SECONDS = 0.5
# Cuántos equipos/reglas no encontrados se listan en el aviso; el resto va al Excel de comprobación.
MAX_ITEMS_IN_DIALOG = 10


def _safe_name(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name)


class VulnManagementView:
    def __init__(self, page: ft.Page, log_panel: LogPanel, store: ClientStore, user_email: str):
        self.page = page
        self.log_panel = log_panel
        self.store = store
        self.user_email = user_email  # queda en el histórico de cada asignación
        self._purge_attempted = False
        self._busy = False
        self._cancel_event = threading.Event()
        self.selected_client_name: str | None = None
        self.csv_path: str | None = None
        # Solo se llena si el archivo pasó la validación completa; si no, queda vacío y no se puede seguir.
        self.csv_rows: list[VulnRow] = []

        self.client_dropdown = ft.Dropdown(
            label="Cliente",
            options=self._client_options(),
            expand=True,
            on_select=self._on_client_change,
        )

        self.csv_field = ft.TextField(
            label="Archivo CSV UTF-8 (delimitado por comas)",
            read_only=True,
            expand=True,
            dense=True,
        )
        self.btn_pick_csv = ft.OutlinedButton(
            "Seleccionar", icon=ft.Icons.FOLDER_OPEN_OUTLINED, on_click=self._on_pick_csv, disabled=True,
        )
        self.csv_info = ft.Text("Selecciona primero un cliente.", size=12, color=theme.MUTED_LIGHT, selectable=True)

        self.btn_assign = ft.FilledButton(
            "Asignar reglas IPS", icon=ft.Icons.PLAYLIST_ADD_CHECK, disabled=True,
            tooltip="Se habilita cuando el archivo cumple el formato esperado.",
            on_click=lambda e: self.page.run_task(self._prepare_assignment_async),
        )
        self.btn_verify = ft.OutlinedButton(
            "Verificar reglas asignadas en equipos", icon=ft.Icons.FACT_CHECK_OUTLINED, disabled=True,
            tooltip="Revisa, sin cambiar nada, si los equipos del archivo ya tienen sus reglas.",
            on_click=lambda e: self.page.run_task(self._verify_async),
        )

        self.btn_history = ft.TextButton(
            "Ver histórico", icon=ft.Icons.HISTORY, disabled=True,
            tooltip="Asignaciones y verificaciones del cliente: totales por mes y cada ejecución con su CSV y su Excel de resultado.",
            on_click=lambda e: self.page.run_task(self._show_history_async),
        )

        self.progress = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        self.status_text = ft.Text("Selecciona un cliente para comenzar.", size=12, italic=True, selectable=True)
        self.cancel_button = ft.TextButton(
            "Cancelar", icon=ft.Icons.CANCEL_OUTLINED, icon_color=theme.ERROR, visible=False, on_click=self._on_cancel,
        )
        # Contadores en filas de 2 (no un Row con wrap: los stat_tile usan expand y Flutter no los
        # dibuja dentro de un Wrap, deja el área en gris).
        self._stats_row = ft.Column(spacing=7)
        self._set_stats([])

    # ------------------------------------------------------------------ UI

    def build(self) -> ft.Control:
        client_card = section_card(
            self.page,
            title="Cliente",
            icon=ft.Icons.BUSINESS_OUTLINED,
            subtitle="Selecciona el cliente sobre el que quieres trabajar.",
            content=self.client_dropdown,
        )
        csv_card = section_card(
            self.page,
            title="Archivo de vulnerabilidades",
            icon=ft.Icons.UPLOAD_FILE_OUTLINED,
            subtitle="CSV UTF-8 (delimitado por comas) con las columnas: " + ", ".join(EXPECTED_HEADERS) + ".",
            content=ft.Column(
                spacing=7,
                controls=[
                    ft.Row(spacing=5, controls=[self.csv_field, self.btn_pick_csv]),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Container(self.csv_info, expand=True),
                            ft.Row(
                                spacing=2,
                                controls=[
                                    ft.TextButton(
                                        "Ver formato del CSV", icon=ft.Icons.HELP_OUTLINE,
                                        on_click=lambda e: self._show_format_dialog(),
                                    ),
                                    ft.TextButton(
                                        "Descargar plantilla", icon=ft.Icons.DOWNLOAD_OUTLINED,
                                        on_click=self._on_download_template,
                                    ),
                                ],
                            ),
                        ],
                    ),
                ],
            ),
        )
        actions_card = section_card(
            self.page,
            title="Reglas IPS",
            icon=ft.Icons.SHIELD_OUTLINED,
            subtitle="Asigna las reglas del archivo a sus equipos, o verifica si ya quedaron asignadas. "
                     "El detalle de cada fila queda en el Excel de resultado.",
            content=ft.Column(
                spacing=7,
                controls=[
                    ft.Row(spacing=7, wrap=True, controls=[self.btn_assign, self.btn_verify]),
                    self._stats_row,
                    ft.Row(spacing=5, controls=[self.progress, self.status_text, self.cancel_button]),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        controls=[
                            self.btn_history,
                            ft.TextButton(
                                "Abrir carpeta de resultados", icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                on_click=lambda e: os.startfile(vuln_output_dir()),
                            ),
                        ],
                    ),
                ],
            ),
        )
        return ft.Column(spacing=9, controls=[client_card, csv_card, actions_card])

    def on_show(self) -> None:
        """Se llama cada vez que el usuario entra al módulo: refresca la lista de clientes por si se
        editó desde 'Gestionar clientes' y, la primera vez, aplica la retención del histórico."""
        self.refresh_clients()
        if not self._purge_attempted:
            self._purge_attempted = True
            self.page.run_task(self._purge_history_async)

    async def _purge_history_async(self) -> None:
        try:
            deleted, interrupted = await asyncio.to_thread(vuln_history.purge_old)
        except (ValueError, OSError) as ex:
            self.log_panel.log(f"Vuln. Management · no se pudo revisar la retención del histórico: {ex}", "warning")
            return
        if deleted:
            self.log_panel.log(
                f"Vuln. Management · se borraron del histórico {deleted} ejecución(es) con más de "
                f"{vuln_history.RETENTION_DAYS} días, con su CSV y su Excel (los totales del mes se conservan).",
                "info",
            )
        if interrupted:
            self.log_panel.log(
                f"Vuln. Management · {interrupted} asignación(es) seguían \"En curso\" tras "
                f"{vuln_history.STALE_RUNNING_HOURS} h; quedan como \"Interrumpida\" (la app se cerró a mitad). "
                "Usa Verificar con su CSV para saber qué quedó asignado.",
                "warning",
            )

    async def _show_history_async(self) -> None:
        client = self.store.get(self.selected_client_name or "")
        if not client:
            return
        try:
            data = await asyncio.to_thread(vuln_history.client_history, client.name)
        except (ValueError, OSError) as ex:
            self._notify("Histórico no disponible", str(ex))
            return
        open_vuln_history_dialog(self.page, client.name, data, lambda path: self.page.run_task(self._open_history_file, path))

    async def _open_history_file(self, path: str) -> None:
        """Descarga un archivo del histórico y lo abre: la carpeta compartida no es accesible para los
        usuarios, solo para la app."""
        local = vuln_output_dir() / "historico" / path.rsplit("/", 1)[-1]
        try:
            if not local.exists():
                content = await asyncio.to_thread(app_store.download, path)
                local.parent.mkdir(exist_ok=True)
                local.write_bytes(content)
        except (ValueError, OSError) as ex:
            self._notify("No se pudo abrir el archivo", str(ex))
            return
        self.log_panel.log(f"Archivo del histórico descargado: {local.name}", "success", file=local)
        self.log_panel.open_path(local)

    def refresh_clients(self) -> None:
        self.client_dropdown.options = self._client_options()
        if self.selected_client_name not in self.store.names():
            self.selected_client_name = None
            self.client_dropdown.value = None
            self._clear_csv()
        self._update_controls()
        self.page.update()

    def _client_options(self) -> list[ft.dropdown.Option]:
        return [ft.dropdown.Option(key=name, text=name) for name in self.store.names()]

    def _update_controls(self) -> None:
        ready = not self._busy and bool(self.selected_client_name) and bool(self.csv_rows)
        self.btn_pick_csv.disabled = self._busy or not self.selected_client_name
        self.btn_assign.disabled = not ready
        self.btn_verify.disabled = not ready
        self.btn_history.disabled = self._busy or not self.selected_client_name
        self.client_dropdown.disabled = self._busy
        self.progress.visible = self._busy
        self.cancel_button.visible = self._busy

    def _set_busy(self, busy: bool, status: str = "") -> None:
        self._busy = busy
        if busy:
            self._cancel_event.clear()
            self.cancel_button.disabled = False
        if status:
            self.status_text.value = status
        self._update_controls()
        self.page.update()

    def _set_stats(self, tiles: list[tuple[str, int, str, str]]) -> None:
        def fmt(value: int) -> str:
            return f"{value:,}".replace(",", ".")

        cells = [stat_tile(label, fmt(value), icon, color) for label, value, icon, color in tiles]
        self._stats_row.controls = [ft.Row(spacing=7, controls=cells[i:i + 2]) for i in range(0, len(cells), 2)]
        self._stats_row.visible = bool(tiles)

    def _clear_csv(self) -> None:
        self.csv_path = None
        self.csv_rows = []
        self.csv_field.value = ""
        self.csv_info.value = "Selecciona el archivo CSV." if self.selected_client_name else "Selecciona primero un cliente."
        self._set_stats([])

    def _notify(self, title: str, message: str) -> None:
        dialog = ft.AlertDialog(
            title=ft.Text(title, selectable=True),
            content=ft.Text(message, selectable=True),
            actions=[ft.TextButton("Aceptar", on_click=lambda e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)

    def _show_invalid_file_dialog(self, file_name: str, error: VulnCsvError) -> None:
        details = [ft.Text(p, size=12, selectable=True) for p in error.problems]
        dialog = ft.AlertDialog(
            title=ft.Text("Archivo no válido", selectable=True),
            content=ft.Column(
                spacing=6,
                tight=True,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    ft.Text(f"{file_name}: {error.summary}", size=13, weight=ft.FontWeight.W_600, selectable=True),
                    *details,
                    ft.Text(
                        "Corrige el archivo y vuelve a seleccionarlo. Debe ser 'CSV UTF-8 (delimitado por comas)' "
                        "con las columnas: " + ", ".join(EXPECTED_HEADERS) + ".",
                        size=12, color=theme.MUTED_LIGHT, selectable=True,
                    ),
                ],
            ),
            actions=[
                ft.TextButton("Ver formato del CSV", on_click=lambda e: self._show_format_dialog(replace_current=True)),
                ft.TextButton("Aceptar", on_click=lambda e: self.page.pop_dialog()),
            ],
        )
        self.page.show_dialog(dialog)

    # ------------------------------------------------------------ ayuda del formato

    def _show_format_dialog(self, replace_current: bool = False) -> None:
        """Explica el formato exigido por src/services/vuln_csv_loader.py (sale de COLUMN_SPECS).
        `replace_current` cierra antes el diálogo abierto (cuando se llega desde "Archivo no válido")."""
        if replace_current:
            self.page.pop_dialog()

        def heading(text: str) -> ft.Control:
            return ft.Text(text, size=13, weight=ft.FontWeight.W_600, selectable=True)

        def body(text: str) -> ft.Control:
            return ft.Text(text, size=12, selectable=True)

        column_rows = [
            ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[
                    ft.Container(
                        content=ft.Text(f"{i}. {name}", size=12, weight=ft.FontWeight.W_600, selectable=True),
                        width=120,
                    ),
                    ft.Column(
                        spacing=1,
                        expand=True,
                        controls=[
                            body(rule),
                            ft.Text(f"Ejemplo: {example}", size=11, color=theme.MUTED_LIGHT, selectable=True),
                        ],
                    ),
                ],
            )
            for i, (name, rule, example) in enumerate(COLUMN_SPECS, start=1)
        ]
        preview = ft.Container(
            content=ft.Text(template_preview(), size=11, font_family="Consolas", selectable=True),
            bgcolor=ft.Colors.with_opacity(0.06, theme.PRIMARY),
            border_radius=8,
            padding=8,
        )
        dialog = ft.AlertDialog(
            title=ft.Text("Formato del archivo CSV", selectable=True),
            content=ft.Container(
                width=560,
                content=ft.Column(
                    spacing=8,
                    tight=True,
                    scroll=ft.ScrollMode.AUTO,
                    height=480,
                    controls=[
                        heading("Tipo de archivo"),
                        body("CSV en UTF-8, delimitado por comas (no punto y coma), con extensión .csv."),
                        heading("Columnas (exactamente estas 5, en este orden, con esta fila de encabezado)"),
                        *column_rows,
                        heading("Reglas generales"),
                        body("• Ninguna celda puede ir vacía; las filas totalmente en blanco se ignoran."),
                        body("• Una fila por cada regla a asignar: un equipo con 3 reglas son 3 filas."),
                        body("• Si cualquier fila no cumple, el archivo se rechaza completo y no se procesa nada."),
                        body("• Equipos o reglas que no existan en la consola no bloquean: se avisa al cargar "
                             "el archivo y esas filas se omiten."),
                        heading("Ejemplo (así se ve el archivo abierto en el Bloc de notas)"),
                        preview,
                        heading("Cómo guardarlo desde Excel"),
                        body("1. Deja en la primera fila los encabezados exactos de arriba."),
                        body("2. Archivo → Guardar como → Tipo: \"CSV UTF-8 (delimitado por comas) (*.csv)\"."),
                        body("3. No uses \"CSV (delimitado por comas)\" a secas: en Excel en español suele "
                             "guardar con punto y coma y sin UTF-8, y el archivo será rechazado."),
                        ft.Text(
                            "Con 'Descargar plantilla' obtienes un archivo de ejemplo que ya cumple este formato.",
                            size=12, color=theme.MUTED_LIGHT, selectable=True,
                        ),
                    ],
                ),
            ),
            actions=[
                ft.TextButton("Descargar plantilla", icon=ft.Icons.DOWNLOAD_OUTLINED, on_click=self._on_download_template),
                ft.TextButton("Cerrar", on_click=lambda e: self.page.pop_dialog()),
            ],
        )
        self.page.show_dialog(dialog)

    async def _on_download_template(self, e) -> None:
        path = await ft.FilePicker().save_file(
            dialog_title="Guardar plantilla del CSV",
            file_name="plantilla_asignar_ips.csv",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["csv"],
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            write_template(path)
            self.log_panel.log(f"Plantilla del CSV guardada en {path}.", "success")
        except OSError as ex:
            self.log_panel.log(f"No se pudo guardar la plantilla: {ex}", "error")

    # ------------------------------------------------------------ CSV

    def _on_client_change(self, e) -> None:
        self.selected_client_name = self.client_dropdown.value
        self._clear_csv()
        self.status_text.value = "Selecciona el archivo CSV de vulnerabilidades."
        self.log_panel.log(f"Vuln. Management · cliente seleccionado: {self.selected_client_name}", "info")
        self._update_controls()
        self.page.update()

    async def _on_pick_csv(self, e) -> None:
        files = await ft.FilePicker().pick_files(
            dialog_title="Selecciona el CSV de vulnerabilidades",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["csv"],
        )
        if not files or not files[0].path:
            return
        path = files[0].path
        file_name = Path(path).name

        self._clear_csv()
        self._set_busy(True, "Validando archivo...")
        try:
            rows = await asyncio.to_thread(load_vuln_csv, path)
            self.csv_path, self.csv_rows = path, rows
            self.csv_field.value = path
            hosts = len({row.hostname.casefold() for row in rows})
            self.csv_info.value = f"{len(rows)} fila(s) · {hosts} equipo(s). Formato correcto."
            self.status_text.value = "Archivo válido. Puedes asignar o verificar las reglas."
            self.log_panel.log(
                f"CSV válido para {self.selected_client_name}: {file_name} ({len(rows)} filas, {hosts} equipos).",
                "success",
            )
        except VulnCsvError as ex:
            self.csv_field.value = path
            self.csv_info.value = "El archivo no cumple el formato esperado. Corrígelo y vuelve a seleccionarlo."
            self.status_text.value = "Archivo no válido."
            self.log_panel.log(f"CSV rechazado ({file_name}): {ex.summary}", "error")
            for problem in ex.problems:
                self.log_panel.log(f"  {problem}", "error")
            self._show_invalid_file_dialog(file_name, ex)
        except OSError as ex:
            self.status_text.value = "No se pudo leer el archivo."
            self.log_panel.log(f"No se pudo leer el CSV ({file_name}): {ex}", "error")
        finally:
            self._set_busy(False)
        if self.csv_rows:
            await self._check_existence_async()

    async def _check_existence_async(self) -> None:
        """Al cargar el CSV, comprueba contra la consola que existan sus equipos y reglas y avisa de
        lo que falte. No bloquea: las filas válidas se pueden procesar y las demás se omiten."""
        client = self.store.get(self.selected_client_name or "")
        if not client:
            return
        refresh = await self._choose_data_source(client)
        if refresh is None:
            self.log_panel.log("Comprobación de equipos y reglas cancelada; se hará al asignar o verificar.", "warning")
            return
        self._set_busy(True, "Comprobando que los equipos y las reglas del archivo existan en la consola...")
        try:
            api, plan = await self._prepare(client, refresh)
        except Exception as ex:  # noqa: BLE001
            self._handle_error(ex, "Comprobación de equipos y reglas")
            self.csv_info.value += " No se pudo comprobar que existan los equipos y reglas; se intentará de nuevo al asignar o verificar."
            self.page.update()
            return

        counts = va.count_by_status(plan.results)
        total_hosts = len({row.hostname.casefold() for row in self.csv_rows})
        total_rules = len({row.rule_identifier for row in self.csv_rows})
        missing_hosts = len(plan.missing_hostnames) + len(plan.duplicated_hostnames)
        self._set_stats([
            ("Equipos encontrados", total_hosts - missing_hosts, ft.Icons.COMPUTER_OUTLINED, theme.PRIMARY),
            ("Equipos no encontrados", missing_hosts, ft.Icons.DEVICE_UNKNOWN_OUTLINED,
             theme.ERROR if missing_hosts else theme.SUCCESS),
            ("Reglas no encontradas", len(plan.missing_rules), ft.Icons.RULE,
             theme.ERROR if plan.missing_rules else theme.SUCCESS),
            ("Reglas por asignar", plan.pending_rules_count, ft.Icons.PLAYLIST_ADD, theme.ACCENT),
        ])

        if not plan.has_missing:
            self.log_panel.log(
                f"Comprobación: los {total_hosts} equipos y las {total_rules} reglas del archivo existen en {client.name}. "
                f"{plan.pending_rules_count} regla(s) por asignar, {counts.get(va.ALREADY_ASSIGNED, 0)} ya asignada(s).",
                "success",
            )
            self._set_busy(False, "Todos los equipos y reglas existen. Puedes asignar o verificar.")
            return

        self.log_panel.log(
            f"Comprobación: {len(plan.missing_hostnames)} equipo(s) no existen, {len(plan.duplicated_hostnames)} "
            f"hostname(s) repetidos y {len(plan.missing_rules)} regla(s) no existen en {client.name}.",
            "warning",
        )
        problem_rows = [r for r in plan.results if r.status in (va.COMPUTER_NOT_FOUND, va.DUPLICATE_HOSTNAME, va.RULE_NOT_FOUND)]
        excel_name = ""
        try:
            excel_path = vuln_output_dir() / timestamped_filename(f"Comprobacion_{_safe_name(client.name)}")
            await asyncio.to_thread(
                build_vuln_results_report, problem_rows, excel_path, "Equipos y reglas no encontrados", client.name,
                [("Filas del archivo", len(plan.results)), ("Filas con problemas", len(problem_rows)),
                 ("Equipos no encontrados", len(plan.missing_hostnames)),
                 ("Hostnames repetidos en la consola", len(plan.duplicated_hostnames)),
                 ("Reglas no encontradas", len(plan.missing_rules))],
            )
            excel_name = excel_path.name
            self.log_panel.log(f"Detalle de lo no encontrado en {excel_name}.", "warning", file=excel_path)
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"No se pudo guardar el detalle de lo no encontrado: {ex}", "error")
        self._set_busy(False, "Hay equipos o reglas que no existen. Revisa el aviso.")
        self._show_missing_dialog(client, plan, problem_rows, excel_name)

    def _show_missing_dialog(self, client: Client, plan: va.Plan, problem_rows: list, excel_name: str) -> None:
        def section(title: str, items: list[str]) -> list[ft.Control]:
            if not items:
                return []
            shown = items[:MAX_ITEMS_IN_DIALOG]
            controls = [ft.Text(f"{title} ({len(items)}):", size=13, weight=ft.FontWeight.W_600, selectable=True)]
            controls += [ft.Text(f"• {item}", size=12, selectable=True) for item in shown]
            if len(items) > len(shown):
                controls.append(ft.Text(f"... y {len(items) - len(shown)} más.", size=12, italic=True, selectable=True))
            return controls

        valid = len(plan.results) - len(problem_rows)
        dialog = ft.AlertDialog(
            title=ft.Text("Equipos o reglas no encontrados", selectable=True),
            content=ft.Column(
                spacing=4,
                tight=True,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    ft.Text(f"Se comparó el archivo con la consola de {client.name}.", size=13, selectable=True),
                    *section("Equipos que no existen", plan.missing_hostnames),
                    *section("Hostnames que corresponden a más de un equipo", plan.duplicated_hostnames),
                    *section("Reglas IPS que no existen", plan.missing_rules),
                    ft.Text(
                        f"{len(problem_rows)} fila(s) se omitirán al asignar; las otras {valid} se pueden procesar."
                        + (f" Detalle completo en output/vuln_management/{excel_name}." if excel_name else ""),
                        size=12, color=theme.MUTED_LIGHT, selectable=True,
                    ),
                ],
            ),
            actions=[ft.TextButton("Aceptar", on_click=lambda e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)

    # ------------------------------------------------------------ preparación común

    def _on_cancel(self, e) -> None:
        self._cancel_event.set()
        self.cancel_button.disabled = True
        self.status_text.value = "Cancelando..."
        self.page.update()
        self.log_panel.log("Vuln. Management · cancelación solicitada por el usuario.", "warning")

    def _status_from_thread(self, message: str, level: str = "info") -> None:
        self.status_text.value = message
        self.log_panel.log(message, level)
        self.page.update()

    async def _choose_data_source(self, client: Client) -> bool | None:
        """Si ya hay equipos o reglas de hoy (caché del día), pregunta si usarlos: True = consultar
        todo de nuevo, False = usar los de hoy (lo que no sea de hoy se consulta igual), None = cancelar."""
        return await choose_trend_refresh(
            self.page, client.name, (trend_cache.COMPUTERS, trend_cache.RULES), "unos minutos"
        )

    async def _prepare(self, client: Client, refresh: bool = False) -> tuple[TrendMicroClient, va.Plan]:
        """Catálogo de reglas + equipos del cliente (del caché del día, o de la API si no hay de hoy o
        si `refresh`) y cruce con el CSV."""
        api = TrendMicroClient(client.api_key, client.region)

        def rules_progress(count: int) -> None:
            self.status_text.value = f"Descargando reglas IPS, espera por favor... ({count} descargadas)"
            self.page.update()

        def computers_progress(count: int) -> None:
            self.status_text.value = f"Descargando los equipos de {client.name}, espera por favor... ({count} descargados)"
            self.page.update()

        if refresh or not trend_cache.today_time(client.name, trend_cache.RULES):
            self._status_from_thread(f"Descargando las reglas IPS de {client.name}, espera por favor...")
        rules, _ = await asyncio.to_thread(
            trend_cache.get, client, trend_cache.RULES, refresh=refresh,
            on_progress=rules_progress, should_cancel=self._cancel_event.is_set,
        )
        missing = va.missing_identifiers(rules, {row.rule_identifier for row in self.csv_rows})
        if missing and not refresh:
            self._status_from_thread(
                f"{len(missing)} regla(s) del archivo no están en el catálogo de hoy (pueden ser reglas nuevas). "
                "Actualizando reglas IPS, espera por favor...", "warning",
            )
            rules, _ = await asyncio.to_thread(
                trend_cache.get, client, trend_cache.RULES, refresh=True,
                on_progress=rules_progress, should_cancel=self._cancel_event.is_set,
            )
        if self._cancel_event.is_set():
            raise OperationCancelled()

        reuse = not refresh and trend_cache.today_time(client.name, trend_cache.COMPUTERS)
        if not reuse:
            self._status_from_thread(f"Descargando los equipos de {client.name} desde Trend Micro, espera por favor...")
        computers, taken_at = await asyncio.to_thread(
            trend_cache.get, client, trend_cache.COMPUTERS, refresh=refresh,
            on_progress=computers_progress, should_cancel=self._cancel_event.is_set,
        )
        source = f"consultados a las {taken_at:%H:%M}" if reuse else "descargados ahora"
        self.log_panel.log(f"{len(computers)} equipos de {client.name} ({source}).", "info")
        return api, va.resolve(self.csv_rows, rules, computers)

    def _handle_error(self, ex: Exception, action: str) -> None:
        if isinstance(ex, OperationCancelled):
            self.log_panel.log(f"{action} cancelada por el usuario.", "warning")
            self._set_busy(False, f"{action} cancelada.")
        elif isinstance(ex, TrendMicroAuthError):
            self.log_panel.log(f"La API key del cliente no es válida o no tiene permisos: {ex}", "error")
            self._set_busy(False, "Error de autenticación con Trend Micro.")
        elif isinstance(ex, (requests.RequestException, TrendMicroConnectionError)):
            self.log_panel.log(f"No hay conexión con Trend Micro: {ex}", "error")
            self._set_busy(False, "Sin conexión con Trend Micro. Revisa la red e inténtalo de nuevo.")
        elif isinstance(ex, TrendMicroApiError):
            self.log_panel.log(f"Error al consultar la API: {ex}", "error")
            self._set_busy(False, f"Ocurrió un error en {action.lower()}.")
        else:
            self.log_panel.log(f"Error inesperado en {action.lower()}: {ex}", "error")
            self._set_busy(False, "Ocurrió un error inesperado.")

    def _write_outputs(self, prefix: str, client: Client, results: list[va.RowResult], title: str, summary) -> Path:
        """Excel con el detalle y, si hay filas que vale la pena reintentar, un CSV con solo esas.
        Devuelve la ruta del Excel."""
        name = f"{prefix}_{_safe_name(client.name)}"
        excel_path = vuln_output_dir() / timestamped_filename(name)
        build_vuln_results_report(results, excel_path, title, client.name, summary)
        self.log_panel.log(f"Resultado guardado en {excel_path.name}.", "success", file=excel_path)

        retry_rows = [r.row for r in results if r.status in va.RETRYABLE_STATUSES]
        if retry_rows:
            csv_path = vuln_output_dir() / timestamped_filename(f"Pendientes_{_safe_name(client.name)}", "csv")
            write_vuln_csv(retry_rows, csv_path)
            self.log_panel.log(
                f"{len(retry_rows)} fila(s) por reintentar guardadas en {csv_path.name} "
                "(cárgalo en este módulo para volver a asignarlas).",
                "warning",
                file=csv_path,
            )
        return excel_path

    # ------------------------------------------------------------ verificar

    async def _verify_async(self) -> None:
        client = self.store.get(self.selected_client_name or "")
        if not client or not self.csv_rows:
            return
        refresh = await self._choose_data_source(client)
        if refresh is None:
            self.log_panel.log("Verificación cancelada.", "warning")
            return
        self._set_stats([])
        self._set_busy(True, "Preparando verificación...")
        self.log_panel.log(f"Verificando reglas asignadas en {client.name} ({len(self.csv_rows)} filas)...", "info")
        try:
            _, plan = await self._prepare(client, refresh)
            va.mark_for_verification(plan)
            counts = va.count_by_status(plan.results)
            not_found = counts.get(va.COMPUTER_NOT_FOUND, 0) + counts.get(va.DUPLICATE_HOSTNAME, 0)
            self._set_stats([
                ("Asignadas", counts.get(va.ASSIGNED, 0), ft.Icons.CHECK_CIRCLE_OUTLINE, theme.SUCCESS),
                ("No asignadas", counts.get(va.NOT_ASSIGNED, 0), ft.Icons.REMOVE_CIRCLE_OUTLINE, theme.WARNING),
                ("Equipos no encontrados", not_found, ft.Icons.DEVICE_UNKNOWN_OUTLINED, theme.ERROR),
                ("Reglas no encontradas", counts.get(va.RULE_NOT_FOUND, 0), ft.Icons.RULE, theme.ERROR),
            ])
            summary = [("Filas del archivo", len(plan.results))] + sorted(counts.items())
            excel_path = await asyncio.to_thread(
                self._write_outputs, "Verificacion", client, plan.results, "Verificación de reglas IPS asignadas", summary,
            )
            self.log_panel.log(
                f"Verificación terminada: {counts.get(va.ASSIGNED, 0)} asignadas, "
                f"{counts.get(va.NOT_ASSIGNED, 0)} no asignadas, {not_found} equipos no encontrados, "
                f"{counts.get(va.RULE_NOT_FOUND, 0)} reglas no encontradas.",
                "success",
            )
        except Exception as ex:  # noqa: BLE001
            self._handle_error(ex, "Verificación")
            return
        self.status_text.value = "Guardando la verificación en el histórico de Vuln. Management..."
        self.page.update()
        try:
            await asyncio.to_thread(
                vuln_history.record_verification, client.name, self.user_email, Path(self.csv_path).name,
                plan.results, excel_path,
            )
            self.log_panel.log("Verificación registrada en el histórico de Vuln. Management (con su Excel).", "info")
        except (ValueError, OSError) as ex:
            self.log_panel.log(f"La verificación se hizo, pero no se pudo registrar en el histórico: {ex}", "warning")
        self._set_busy(False, "Verificación terminada.")

    # ------------------------------------------------------------ asignar

    async def _prepare_assignment_async(self) -> None:
        client = self.store.get(self.selected_client_name or "")
        if not client or not self.csv_rows:
            return
        refresh = await self._choose_data_source(client)
        if refresh is None:
            self.log_panel.log(f"Asignación en {client.name} cancelada antes de empezar; no se cambió nada.", "warning")
            return
        self._set_stats([])
        self._set_busy(True, "Preparando asignación...")
        self.log_panel.log(f"Preparando asignación de reglas IPS en {client.name} ({len(self.csv_rows)} filas)...", "info")
        try:
            api, plan = await self._prepare(client, refresh)
        except Exception as ex:  # noqa: BLE001
            self._handle_error(ex, "Asignación")
            return

        counts = va.count_by_status(plan.results)
        if not plan.pending:
            self.log_panel.log("No hay reglas por asignar: todas ya estaban asignadas o tienen errores.", "warning")
            await asyncio.to_thread(self._write_assignment_outputs, client, plan, va.AssignOutcome())
            self._set_busy(False, "No hay reglas por asignar.")
            return

        self._set_busy(False, "Esperando confirmación...")
        self._confirm_assignment(api, client, plan, counts)

    def _confirm_assignment(self, api: TrendMicroClient, client: Client, plan: va.Plan, counts: dict) -> None:
        already = counts.get(va.ALREADY_ASSIGNED, 0)
        blocked = len(plan.results) - counts.get(va.PENDING, 0) - already

        def accept(e):
            self.page.pop_dialog()
            self.page.run_task(self._execute_assignment_async, api, client, plan)

        def reject(e):
            self.page.pop_dialog()
            self.log_panel.log(f"Asignación en {client.name} cancelada antes de empezar; no se cambió nada.", "warning")
            self.status_text.value = "Asignación cancelada; no se cambió nada."
            self.page.update()

        lines = [f"Se asignarán {plan.pending_rules_count} regla(s) en {len(plan.pending)} equipo(s)."]
        if already:
            lines.append(f"{already} fila(s) ya estaban asignadas y se omiten.")
        if blocked:
            lines.append(f"{blocked} fila(s) no se pueden asignar (equipo o regla no encontrados); quedan en el Excel.")
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Confirmar asignación", selectable=True),
            content=ft.Column(
                spacing=8,
                tight=True,
                controls=[
                    ft.Text("¿Aceptas la asignación de las reglas IPS al cliente?", size=14, selectable=True),
                    ft.Container(
                        content=ft.Text(client.name, size=20, weight=ft.FontWeight.W_700, color=theme.PRIMARY, selectable=True),
                        bgcolor=ft.Colors.with_opacity(0.08, theme.PRIMARY),
                        border_radius=8,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                    ),
                    *[ft.Text(line, size=12, selectable=True) for line in lines],
                    ft.Container(
                        content=ft.Row(
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.START,
                            controls=[
                                ft.Icon(ft.Icons.KEY_OUTLINED, size=18, color=theme.WARNING),
                                ft.Text(
                                    f"La API key configurada para {client.name} debe tener permisos para hacer "
                                    "cambios en la consola de Trend Vision One (asignar reglas de Intrusion "
                                    "Prevention a los equipos). Con una API key de solo lectura, Trend Micro "
                                    "rechaza la asignación y no se cambia nada.",
                                    size=12, selectable=True, expand=True,
                                ),
                            ],
                        ),
                        bgcolor=ft.Colors.with_opacity(0.08, theme.WARNING),
                        border_radius=8,
                        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                    ),
                    ft.Text(
                        "Este cambio se aplica directamente en la consola de Trend Micro del cliente.",
                        size=12, color=theme.WARNING, selectable=True,
                    ),
                ],
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=reject),
                ft.FilledButton("Aceptar", icon=ft.Icons.CHECK, on_click=accept),
            ],
        )
        self.page.show_dialog(dialog)

    async def _execute_assignment_async(self, api: TrendMicroClient, client: Client, plan: va.Plan) -> None:
        total = len(plan.pending)
        # Toda asignación queda registrada (CSV, usuario y fecha) antes de cambiar nada en la consola.
        self._set_busy(True, "Guardando el CSV en el histórico de Vuln. Management...")
        try:
            run_id = await asyncio.to_thread(
                vuln_history.start_run, client.name, self.user_email, self.csv_path, len(plan.results)
            )
        except (ValueError, OSError) as ex:
            self.log_panel.log(f"No se pudo registrar la asignación en el histórico: {ex}", "error")
            self._set_busy(False, "Asignación no iniciada: no se pudo registrar en el histórico.")
            self._notify(
                "Asignación no iniciada",
                f"{ex}\n\nCada asignación debe quedar registrada en el histórico compartido, así que no se cambió "
                "nada en la consola. Revisa la conexión e inténtalo de nuevo.",
            )
            return
        self.log_panel.log("Asignación registrada en el histórico de Vuln. Management (copia del CSV guardada).", "info")
        self._set_busy(True, f"Asignando reglas: 0/{total} equipos...")
        self.log_panel.log(
            f"Asignando {plan.pending_rules_count} regla(s) en {total} equipo(s) de {client.name}...", "info"
        )
        last_refresh = 0.0

        def progress_cb(done: int, total_: int, assigned: int, errors: int) -> None:
            nonlocal last_refresh
            self.status_text.value = f"Asignando reglas: {done}/{total_} equipos (asignadas {assigned}, errores {errors})"
            if done % LOG_EVERY_COMPUTERS == 0 or done == total_:
                self.log_panel.log(
                    f"Avance: {done}/{total_} equipos, {assigned} reglas asignadas, {errors} con error.", "info"
                )
            now = time.monotonic()
            if now - last_refresh >= UI_REFRESH_SECONDS or done == total_:
                last_refresh = now
                self.page.update()

        try:
            outcome = await asyncio.to_thread(va.assign, api, plan, progress_cb, self._cancel_event.is_set)
        except Exception as ex:  # noqa: BLE001
            # assign() ya maneja red, auth y cancelación; esto es algo inesperado. Lo no enviado queda "No procesada".
            for result in plan.results:
                if result.status == va.PENDING:
                    result.status = va.NOT_PROCESSED
            outcome = va.AssignOutcome(aborted_reason=f"Error inesperado: {ex}")

        excel_path = None
        try:
            excel_path = await asyncio.to_thread(self._write_assignment_outputs, client, plan, outcome)
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"No se pudo guardar el Excel de resultado: {ex}", "error")

        assigned: dict[int, set[int]] = {}
        for result in plan.results:
            if result.status == va.ASSIGNED:
                assigned.setdefault(result.computer_id, set()).add(result.rule_id)
        try:
            await asyncio.to_thread(trend_cache.add_assigned_rules, client.name, assigned)
        except (OSError, ValueError) as ex:
            self.log_panel.log(f"No se pudo actualizar el caché de equipos de hoy: {ex}", "warning")

        state = (
            vuln_history.STOPPED if outcome.aborted_reason
            else vuln_history.CANCELLED if outcome.cancelled
            else vuln_history.FINISHED
        )
        self.status_text.value = "Guardando el resultado en el histórico de Vuln. Management..."
        self.page.update()
        try:
            await asyncio.to_thread(vuln_history.finish_run, client.name, run_id, state, plan.results, excel_path)
            self.log_panel.log("Resultado registrado en el histórico de Vuln. Management (con su Excel).", "info")
        except (ValueError, OSError) as ex:
            self.log_panel.log(f"La asignación se hizo, pero el histórico quedó incompleto: {ex}", "error")

        if outcome.aborted_reason:
            self.log_panel.log(f"Asignación detenida: {outcome.aborted_reason}", "error")
            self._set_busy(False, "Asignación detenida. Revisa Actividad y el Excel de resultado.")
            self._notify(
                "Asignación detenida",
                f"{outcome.aborted_reason}\n\nLo que alcanzó a asignarse quedó aplicado. Para continuar, vuelve a "
                "procesar el mismo archivo (o el CSV de pendientes): lo ya asignado se omite automáticamente.",
            )
        elif outcome.cancelled:
            self.log_panel.log(
                f"Asignación cancelada tras {outcome.processed_computers}/{total} equipos.", "warning"
            )
            self._set_busy(False, "Asignación cancelada. Lo ya enviado quedó asignado.")
        else:
            self.log_panel.log(f"Asignación terminada en {client.name}.", "success")
            self._set_busy(False, "Asignación terminada.")

    def _write_assignment_outputs(self, client: Client, plan: va.Plan, outcome: va.AssignOutcome) -> Path:
        counts = va.count_by_status(plan.results)
        not_found = counts.get(va.COMPUTER_NOT_FOUND, 0) + counts.get(va.DUPLICATE_HOSTNAME, 0)
        self._set_stats([
            ("Asignadas", counts.get(va.ASSIGNED, 0), ft.Icons.CHECK_CIRCLE_OUTLINE, theme.SUCCESS),
            ("Ya asignadas", counts.get(va.ALREADY_ASSIGNED, 0), ft.Icons.DONE_ALL, theme.PRIMARY),
            ("Con error / sin procesar", counts.get(va.ERROR, 0) + counts.get(va.NOT_PROCESSED, 0),
             ft.Icons.ERROR_OUTLINE, theme.ERROR),
            ("No encontradas", not_found + counts.get(va.RULE_NOT_FOUND, 0), ft.Icons.SEARCH_OFF, theme.WARNING),
        ])
        summary = [
            ("Filas del archivo", len(plan.results)),
            ("Equipos con reglas por asignar", len(plan.pending)),
            ("Equipos procesados", outcome.processed_computers),
            ("Cancelada por el usuario", "Sí" if outcome.cancelled else "No"),
            ("Detenida por", outcome.aborted_reason or "—"),
            ("", ""),
        ] + sorted(counts.items())
        return self._write_outputs("Asignacion", client, plan.results, "Asignación de reglas IPS", summary)
