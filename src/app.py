"""Controlador principal de la aplicación: arma la UI y conecta las acciones con los servicios."""

import asyncio
import json
import os
import threading
import webbrowser
from datetime import datetime

import flet as ft

from src import theme
from src.auth_config import AuthConfig
from src.config import ClientStore
from src.services import update_check
from src.services.central_config import AccessList
from src.services.data_freshness import file_time, is_today, today_file_time
from src.services.recommendations_scanner import ScanCancelled, scan_recommendations
from src.services.report_builder import (
    build_groups_report,
    build_recommendations_report,
    build_signatures_report,
    timestamped_filename,
)
from src.services.trendmicro_api import OperationCancelled, TrendMicroApiError, TrendMicroClient
from src.services.vuln_csv_loader import EXPECTED_HEADERS as VULN_CSV_HEADERS
from src.ui.auth_config_dialog import open_auth_config_dialog
from src.ui.clients_dialog import open_clients_dialog
from src.ui.fresh_data_dialog import ask_use_today_data
from src.ui.components import menu_item, role_chip, section_card, side_menu, stat_tile, step_badge
from src.ui.log_panel import LogPanel
from src.ui.login_view import LoginView
from src.ui.monthly_report_view import MonthlyReportView
from src.ui.saved_file_dialog import show_saved_file_dialog
from src.ui.trend_explorer_view import TrendExplorerView
from src.ui.vuln_management_view import VulnManagementView
from src.utils.paths import (
    assets_dir,
    groups_cache_file,
    output_dir,
    recommendations_cache_file,
    rules_cache_file,
)
from src.version import APP_VERSION

APP_OWNER = "Interlan SAS"
APP_CONTACT = "desarrollo1@interlan.com.co"
# Alto del panel de Actividad respecto al alto de la ventana.
ACTIVITY_HEIGHT_RATIO = 0.8


class AppController:
    def __init__(
        self, page: ft.Page, auth_config: AuthConfig, access: AccessList, store: ClientStore,
        current_user_email: str, on_logout,
    ):
        self.page = page
        self.auth_config = auth_config
        self.access = access
        self.current_user_email = current_user_email
        self._on_logout = on_logout
        self.is_admin = access.is_admin(current_user_email)
        self.store = store
        self.selected_client_name: str | None = None
        # Solo cachés de hoy (src/services/data_freshness.py): los de días anteriores no se cargan.
        self.rules_cache: dict | None = None
        self.rules_cache_time: datetime | None = None
        self.groups_cache: dict | None = None
        self.groups_cache_time: datetime | None = None
        self.recommendations_cache: dict | None = None
        self.last_report_path = None
        self._active_task: "asyncio.Future | None" = None
        self._cancel_event = threading.Event()
        self._config_expanded = False
        self._help_expanded = False
        self._active_module = "firmas"
        self.monthly_view: MonthlyReportView | None = None
        self.explorer_view: TrendExplorerView | None = None
        self.vuln_view: VulnManagementView | None = None

        self.log_panel = LogPanel()

        self.client_dropdown = ft.Dropdown(
            label="Cliente",
            options=[ft.dropdown.Option(key=name, text=name) for name in self.store.names()],
            expand=True,
            on_select=self._on_client_change,
        )

        self.btn_rules = ft.FilledButton(
            "1. Actualizar reglas IPS", icon=ft.Icons.SYNC, on_click=self._on_generate_rules, width=260
        )
        self.btn_groups = ft.OutlinedButton(
            "2. Actualizar grupos / filiales (opcional)", icon=ft.Icons.ACCOUNT_TREE_OUTLINED,
            on_click=self._on_generate_groups, width=260,
        )
        self.btn_report = ft.FilledButton(
            "3. Generar reporte de firmas", icon=ft.Icons.DESCRIPTION_OUTLINED,
            on_click=self._on_generate_report, width=260, disabled=True,
        )
        self.btn_recommendations = ft.FilledButton(
            "4. Generar reporte de recomendaciones", icon=ft.Icons.RECOMMEND_OUTLINED,
            on_click=self._on_generate_recommendations, width=260, disabled=True,
        )
        self.resume_field = ft.TextField(
            label="Reanudar desde posición", value="0", width=260,
            tooltip="Si el escaneo de recomendaciones se interrumpe, aquí queda la posición para continuar.",
        )

        self.progress = ft.ProgressRing(width=18, height=18, stroke_width=2, visible=False)
        self.status_text = ft.Text("Selecciona un cliente para comenzar.", size=12, italic=True, selectable=True)
        self.cancel_button = ft.TextButton(
            "Cancelar",
            icon=ft.Icons.CANCEL_OUTLINED,
            icon_color=theme.ERROR,
            visible=False,
            on_click=self._on_cancel,
        )

        self.theme_toggle = ft.IconButton(
            icon=ft.Icons.DARK_MODE_OUTLINED, tooltip="Cambiar tema", on_click=self._toggle_theme
        )
        self.logout_button = ft.IconButton(
            icon=ft.Icons.LOGOUT, tooltip="Cerrar sesión", on_click=self._on_logout_click
        )

    # ------------------------------------------------------------------ UI

    def _build_side_menu(self) -> ft.Control:
        self._config_chevron = ft.Icon(
            ft.Icons.EXPAND_LESS if self._config_expanded else ft.Icons.EXPAND_MORE,
            size=16, color=ft.Colors.WHITE,
        )
        config_header = ft.Container(
            content=ft.Row(
                spacing=5,
                controls=[
                    ft.Icon(ft.Icons.SETTINGS_OUTLINED, size=18, color=ft.Colors.WHITE),
                    ft.Text(
                        "Configuración", size=13, weight=ft.FontWeight.W_400,
                        color=ft.Colors.WHITE, selectable=True, expand=True,
                    ),
                    self._config_chevron,
                ],
            ),
            padding=ft.Padding.symmetric(horizontal=7, vertical=6),
            border_radius=10,
            on_click=self._toggle_config_menu,
            ink=True,
        )
        self._config_submenu = ft.Column(
            spacing=2,
            visible=self._config_expanded,
            controls=[
                menu_item(
                    ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED, "Gestionar autenticación",
                    enabled=self.is_admin, indent=True, on_click=self._open_auth_settings,
                    disabled_tooltip="Requiere rol de administrador",
                ),
                menu_item(
                    ft.Icons.MANAGE_ACCOUNTS_OUTLINED, "Gestionar clientes",
                    enabled=self.is_admin, indent=True, on_click=self._open_clients,
                    disabled_tooltip="Requiere rol de administrador",
                ),
            ],
        )
        self._help_chevron = ft.Icon(
            ft.Icons.EXPAND_LESS if self._help_expanded else ft.Icons.EXPAND_MORE,
            size=16, color=ft.Colors.WHITE,
        )
        help_header = ft.Container(
            content=ft.Row(
                spacing=5,
                controls=[
                    ft.Icon(ft.Icons.HELP_OUTLINE, size=18, color=ft.Colors.WHITE),
                    ft.Text(
                        "Ayuda", size=13, weight=ft.FontWeight.W_400,
                        color=ft.Colors.WHITE, selectable=True, expand=True,
                    ),
                    self._help_chevron,
                ],
            ),
            padding=ft.Padding.symmetric(horizontal=7, vertical=6),
            border_radius=10,
            on_click=self._toggle_help_menu,
            ink=True,
        )
        self._help_submenu = ft.Column(
            spacing=2,
            visible=self._help_expanded,
            controls=[
                menu_item(ft.Icons.INFO_OUTLINE, "Acerca de", indent=True, on_click=self._open_about),
                menu_item(ft.Icons.MENU_BOOK_OUTLINED, "Uso de la app", indent=True, on_click=self._open_usage_guide),
            ],
        )
        return side_menu([
            menu_item(
                ft.Icons.SHIELD_OUTLINED, "Gestor Firmas Ips", active=self._active_module == "firmas",
                on_click=lambda e: self._select_module("firmas"),
            ),
            menu_item(
                ft.Icons.BUG_REPORT_OUTLINED, "Análisis Vuln. Management", active=self._active_module == "vuln", badge="Nuevo",
                on_click=lambda e: self._select_module("vuln"),
            ),
            menu_item(
                ft.Icons.CALENDAR_MONTH_OUTLINED, "Informe mensual", active=self._active_module == "informe",
                on_click=lambda e: self._select_module("informe"),
            ),
            menu_item(
                ft.Icons.TRAVEL_EXPLORE, "Datos de Trend Micro", active=self._active_module == "datos", badge="Nuevo",
                on_click=lambda e: self._select_module("datos"),
            ),
            config_header,
            self._config_submenu,
            help_header,
            self._help_submenu,
        ])

    def _select_module(self, module: str):
        """Cambia el panel central entre módulos. Cada módulo conserva su estado (y sus tareas en
        curso) al salir y volver; el panel de Actividad es compartido."""
        if module == self._active_module:
            return
        self._active_module = module
        if module == "informe":
            if self.monthly_view is None:
                self.monthly_view = MonthlyReportView(self.page, self.log_panel, self.store)
                self._monthly_panel = self.monthly_view.build()
            self._module_container.content = self._monthly_panel
            # Actividad (expand=11) queda al 80% de su ancho en Firmas: 11/25 = 44% vs 11/20 = 55%.
            self._module_container.expand = 14
        elif module == "vuln":
            if self.vuln_view is None:
                self.vuln_view = VulnManagementView(self.page, self.log_panel, self.store, self.current_user_email)
                self._vuln_panel = self.vuln_view.build()
            self._module_container.content = self._vuln_panel
            self._module_container.expand = 14
        elif module == "datos":
            if self.explorer_view is None:
                self.explorer_view = TrendExplorerView(self.page, self.log_panel, self.store)
                self._explorer_panel = self.explorer_view.build()
            self._module_container.content = self._explorer_panel
            # Las tablas son anchas: más espacio que los demás módulos (Actividad queda más angosta).
            self._module_container.expand = 22
        else:
            self._module_container.content = self._firmas_panel
            self._module_container.expand = 9
        self._side_menu_holder.content = self._build_side_menu()
        self.page.update()
        if module == "informe":
            self.monthly_view.on_show()
        elif module == "datos":
            self.explorer_view.on_show()
        elif module == "vuln":
            self.vuln_view.on_show()

    def _toggle_config_menu(self, e):
        self._config_expanded = not self._config_expanded
        self._config_submenu.visible = self._config_expanded
        self._config_chevron.icon = ft.Icons.EXPAND_LESS if self._config_expanded else ft.Icons.EXPAND_MORE
        self.page.update()

    def _toggle_help_menu(self, e):
        self._help_expanded = not self._help_expanded
        self._help_submenu.visible = self._help_expanded
        self._help_chevron.icon = ft.Icons.EXPAND_LESS if self._help_expanded else ft.Icons.EXPAND_MORE
        self.page.update()

    def _open_about(self, e):
        dialog = ft.AlertDialog(
            title=ft.Text("Acerca de", selectable=True),
            content=ft.Column(
                spacing=6,
                tight=True,
                controls=[
                    ft.Text("Gestor de Firmas IPS", size=14, weight=ft.FontWeight.W_600, selectable=True),
                    ft.Text(f"Versión {APP_VERSION}", size=13, selectable=True),
                    ft.Text(f"Propietario: {APP_OWNER}", size=13, selectable=True),
                    ft.Text(f"Contacto: {APP_CONTACT}", size=13, selectable=True),
                    ft.TextButton(
                        "Abrir carpeta de la app en OneDrive",
                        icon=ft.Icons.FOLDER_SHARED_OUTLINED,
                        tooltip="Solo pueden abrirla las personas con permiso sobre la carpeta.",
                        on_click=lambda e: webbrowser.open(update_check.FOLDER_URL),
                    ),
                ],
            ),
            actions=[ft.TextButton("Cerrar", on_click=lambda e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)

    def _open_usage_guide(self, e):
        steps = [
            (
                "Selecciona un cliente",
                "Elige el cliente sobre el que quieres trabajar en el desplegable 'Cliente'. "
                "Solo aparecen los que tienes asignados; un administrador los asigna desde "
                "Configuración → Gestionar autenticación.",
            ),
            (
                "Actualiza las reglas IPS",
                "Botón '1. Actualizar reglas IPS': descarga y guarda en caché todas las reglas "
                "de Intrusion Prevention de Trend Micro Cloud One. Los reportes siempre usan datos "
                "del día: si las reglas (o los grupos) en caché no son de hoy, los pasos 3 y 4 las "
                "descargan solos; si son de hoy, preguntan si usarlas o descargarlas de nuevo.",
            ),
            (
                "Actualiza grupos / filiales (opcional)",
                "Botón '2. Actualizar grupos / filiales': descarga los grupos de cómputo para "
                "que los reportes muestren el nombre de la filial en vez del ID numérico.",
            ),
            (
                "Genera el reporte de firmas",
                "Botón '3. Generar reporte de firmas': cruza los equipos del cliente con las "
                "reglas IPS asignadas y genera un Excel en la carpeta de reportes.",
            ),
            (
                "Genera el reporte de recomendaciones",
                "Botón '4. Generar reporte de recomendaciones': revisa equipo por equipo las "
                "reglas recomendadas para asignar o quitar. Puede tardar bastante con muchos "
                "equipos; si se interrumpe o la cancelas, retómala desde la posición indicada "
                "en 'Reanudar desde posición'.",
            ),
            (
                "Revisa el progreso",
                "El panel 'Actividad' muestra cada acción con su resultado (éxito, advertencia "
                "o error), y 'Abrir carpeta de reportes' en el pie de página abre directamente "
                "los Excel generados.",
            ),
        ]
        vuln_steps = [
            (
                "Selecciona el cliente",
                "En el menú 'Análisis Vuln. Management', elige el cliente en su propio desplegable "
                "(es independiente del cliente elegido en Gestor Firmas Ips).",
            ),
            (
                "Carga el archivo CSV",
                "Botón 'Seleccionar': archivo 'CSV UTF-8 (delimitado por comas)' con exactamente estas "
                "columnas, en este orden: " + ", ".join(VULN_CSV_HEADERS) + ". 'Regla IPS' es el número "
                "identifier de la regla (p. ej. 1012276). Usa 'Ver formato del CSV' para el detalle y "
                "'Descargar plantilla' para partir de un archivo de ejemplo. Si el formato no cumple, el "
                "archivo se rechaza completo y se indica qué corregir.",
            ),
            (
                "Revisa la comprobación",
                "Al cargar el archivo, la app comprueba que los equipos (por hostname) y las reglas existan "
                "en la consola del cliente. Si ya hay equipos y reglas consultados hoy, pregunta si usarlos o "
                "consultar de nuevo (también al verificar y al asignar); si el archivo trae reglas nuevas, "
                "descarga el catálogo. Lo que no exista se muestra en un aviso y esas filas se omitirán.",
            ),
            (
                "Asigna las reglas",
                "Botón 'Asignar reglas IPS': confirma en el diálogo que el cliente es el correcto. La API key "
                "de ese cliente debe tener permisos para hacer cambios en la consola de Trend Vision One; con "
                "una de solo lectura, la asignación se rechaza y no se cambia nada. Se omiten "
                "las reglas que el equipo ya tiene y el resto se envía equipo por equipo, con reintentos "
                "automáticos ante fallos de red. Puedes cancelar en cualquier momento.",
            ),
            (
                "Verifica la asignación",
                "Botón 'Verificar reglas asignadas en equipos': no cambia nada; revisa si cada equipo del "
                "archivo ya tiene su regla. Para verificar más tarde, vuelve a cargar el mismo archivo.",
            ),
            (
                "Consulta los resultados",
                "'Abrir carpeta de resultados' (output/vuln_management): Excel con el estado de cada fila y, "
                "si algo falló o quedó sin procesar, un CSV 'Pendientes_...' en el mismo formato para volver "
                "a cargarlo. Si una asignación se corta, basta con procesar de nuevo el mismo archivo: lo ya "
                "asignado se omite.",
            ),
        ]

        def step_rows(items):
            return [
                ft.Row(
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                    controls=[
                        step_badge(i, active=True),
                        ft.Column(
                            spacing=2,
                            expand=True,
                            controls=[
                                ft.Text(title, size=13, weight=ft.FontWeight.W_600, selectable=True),
                                ft.Text(description, size=12, color=theme.MUTED_LIGHT, selectable=True),
                            ],
                        ),
                    ],
                )
                for i, (title, description) in enumerate(items, start=1)
            ]

        def module_heading(icon, text):
            return ft.Row(
                spacing=6,
                controls=[
                    ft.Icon(icon, size=18, color=theme.PRIMARY),
                    ft.Text(text, size=15, weight=ft.FontWeight.W_700, selectable=True),
                ],
            )

        dialog = ft.AlertDialog(
            title=ft.Text("Uso de la app", selectable=True),
            content=ft.Container(
                width=460,
                content=ft.Column(
                    spacing=14, tight=True, scroll=ft.ScrollMode.AUTO, height=500,
                    controls=[
                        module_heading(ft.Icons.SHIELD_OUTLINED, "Gestor Firmas Ips"),
                        *step_rows(steps),
                        ft.Divider(),
                        module_heading(ft.Icons.BUG_REPORT_OUTLINED, "Análisis Vuln. Management"),
                        *step_rows(vuln_steps),
                    ],
                ),
            ),
            actions=[ft.TextButton("Cerrar", on_click=lambda e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)

    def build(self) -> ft.Control:
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.theme = theme.build_theme()
        self.page.dark_theme = theme.build_dark_theme()
        self.page.bgcolor = theme.SURFACE_LIGHT
        self.page.padding = 0
        self.page.title = "Gestor de Firmas IPS"

        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=14, vertical=8),
            bgcolor=theme.card_bg(self.page),
            border=ft.Border.only(bottom=ft.BorderSide(1, theme.border(self.page))),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Row(
                        spacing=7,
                        controls=[
                            ft.Image(src=str(assets_dir() / "logo1.png"), height=40, fit=ft.BoxFit.CONTAIN),
                            ft.VerticalDivider(width=1),
                            ft.Column(
                                spacing=0,
                                controls=[
                                    ft.Text("Gestor de Firmas IPS", size=18, weight=ft.FontWeight.BOLD, selectable=True),
                                    ft.Text(
                                        "Auditoría de reglas de Intrusion Prevention por cliente",
                                        size=11, color=theme.MUTED_LIGHT, selectable=True,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=7,
                        controls=[
                            ft.Image(src=str(assets_dir() / "logo2.png"), height=32, fit=ft.BoxFit.CONTAIN),
                            role_chip(self.is_admin),
                            self.theme_toggle,
                            self.logout_button,
                        ],
                    ),
                ],
            ),
        )

        client_card = section_card(
            self.page,
            title="Cliente",
            icon=ft.Icons.BUSINESS_OUTLINED,
            subtitle="Selecciona el cliente sobre el que quieres trabajar.",
            content=self.client_dropdown,
        )

        stats_row = ft.Row(
            spacing=7,
            controls=[
                stat_tile("Reglas en caché", "0", ft.Icons.SHIELD_OUTLINED, theme.PRIMARY),
                stat_tile("Grupos / filiales", "0", ft.Icons.ACCOUNT_TREE_OUTLINED, theme.ACCENT),
                stat_tile("Último reporte", "—", ft.Icons.INSERT_DRIVE_FILE_OUTLINED, theme.SUCCESS),
            ],
        )
        self._stats_row = stats_row

        process_card = section_card(
            self.page,
            title="Proceso",
            icon=ft.Icons.PLAY_CIRCLE_OUTLINE,
            subtitle="Sigue los pasos en orden: primero las reglas, luego el reporte.",
            content=ft.Column(
                spacing=7,
                controls=[
                    stats_row,
                    ft.Divider(),
                    ft.Column(
                        spacing=5,
                        controls=[
                            self.btn_rules,
                            self.btn_groups,
                            self.btn_report,
                            self.btn_recommendations,
                            self.resume_field,
                        ],
                    ),
                    ft.Row(spacing=5, controls=[self.progress, self.status_text, self.cancel_button]),
                ],
            ),
        )

        activity_card = section_card(
            self.page,
            title="Actividad",
            icon=ft.Icons.TERMINAL,
            content=ft.Container(
                content=self.log_panel.control,
                bgcolor=theme.SURFACE_LIGHT,
                border_radius=10,
                padding=5,
                expand=True,
            ),
        )
        # La tarjeta de Actividad (compartida por todos los módulos) mide el 80% del alto de la
        # ventana y se recalcula al redimensionarla.
        activity_card.height = self._activity_height()
        self._activity_card = activity_card
        self.page.on_resize = self._on_page_resize

        footer = ft.Container(
            padding=ft.Padding.symmetric(horizontal=14, vertical=5),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        "© Interlan · Trend Micro Cloud One Workload Security",
                        size=11, color=theme.MUTED_LIGHT, selectable=True,
                    ),
                    ft.TextButton("Abrir carpeta de reportes", icon=ft.Icons.FOLDER_OPEN_OUTLINED, on_click=self._open_output_folder),
                ],
            ),
        )

        self._firmas_panel = ft.Column(spacing=9, controls=[client_card, process_card])
        self._module_container = ft.Container(self._firmas_panel, expand=9)
        # Rejilla de 40 columnas (no 12) para que el menú ocupe 9/40 = 22,5%, el 90% del 3/12 original.
        self._side_menu_holder = ft.Container(self._build_side_menu(), col={"xs": 40, "md": 9})

        body = ft.Container(
            expand=True,
            padding=14,
            content=ft.Column(
                spacing=9,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    ft.ResponsiveRow(
                        columns=40,
                        spacing=9,
                        run_spacing=9,
                        controls=[
                            self._side_menu_holder,
                            ft.Container(
                                ft.Row(
                                    spacing=9,
                                    vertical_alignment=ft.CrossAxisAlignment.START,
                                    controls=[
                                        self._module_container,
                                        ft.Container(activity_card, expand=11),
                                    ],
                                ),
                                col={"xs": 40, "md": 31},
                            ),
                        ],
                    ),
                ],
            ),
        )

        self.log_panel.log("Aplicación iniciada.", "info")
        if not self.store.clients:
            self.log_panel.log(
                "No hay clientes configurados. Usa 'Gestionar clientes' para agregar uno." if self.is_admin
                else "No tienes clientes asignados. Pide a un administrador que te asigne uno y vuelve a iniciar sesión.",
                "warning",
            )
        try:
            notice = self.store.clean_local_secrets()
        except (OSError, ValueError) as ex:
            notice = f"No se pudieron borrar los secretos que la versión anterior guardaba en config/: {ex}"
        if notice:
            self.log_panel.log(notice, "warning")

        # Aviso de versión nueva: lo llena check_for_update cuando la app ya está en pantalla.
        self._update_banner = ft.Container(visible=False)

        return ft.Column(expand=True, spacing=0, controls=[header, self._update_banner, body, footer])

    # ------------------------------------------------------------ versión nueva

    async def check_for_update(self):
        """Muestra la franja de versión nueva si la hay. Si no se puede consultar (sin conexión, sin
        permiso), solo queda en Actividad: nunca impide usar la app."""
        try:
            update = await asyncio.to_thread(update_check.find_update)
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"No se pudo comprobar si hay una versión nueva: {ex}", "warning")
            return
        if update:
            self._show_update_banner(update)
            self.log_panel.log(f"Hay una versión nueva de la app: {update.version} (tienes la {APP_VERSION}).", "warning")

    def _show_update_banner(self, update: update_check.Update):
        def close(e):
            self._update_banner.visible = False
            self.page.update()

        text = f"Hay una versión nueva de la app: {update.version} (tienes la {APP_VERSION})."
        if update.mandatory:
            text += " Es necesario actualizar."
        white = ft.ButtonStyle(color=ft.Colors.WHITE)
        controls = [
            ft.Icon(ft.Icons.NEW_RELEASES_OUTLINED, size=18, color=ft.Colors.WHITE),
            ft.Text(text, size=13, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE, expand=True, selectable=True),
        ]
        if update.notes:
            controls.append(ft.TextButton("Ver novedades", style=white, on_click=lambda e: self._open_update_notes(update)))
        controls.append(ft.TextButton(
            "Abrir carpeta", icon=ft.Icons.FOLDER_SHARED_OUTLINED, style=white,
            on_click=lambda e: webbrowser.open(update_check.FOLDER_URL),
        ))
        if not update.mandatory:
            controls.append(ft.IconButton(
                icon=ft.Icons.CLOSE, icon_size=16, icon_color=ft.Colors.WHITE,
                tooltip="Cerrar (vuelve a salir en el próximo inicio)", on_click=close,
            ))
        self._update_banner.content = ft.Row(spacing=7, controls=controls)
        self._update_banner.bgcolor = theme.ERROR if update.mandatory else theme.INFO
        self._update_banner.padding = ft.Padding.symmetric(horizontal=14, vertical=3)
        self._update_banner.visible = True
        self.page.update()

    def _open_update_notes(self, update: update_check.Update):
        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text(f"Novedades de la versión {update.version}", selectable=True),
            content=ft.Container(
                width=560, height=380,
                content=ft.Column(scroll=ft.ScrollMode.AUTO, controls=[ft.Markdown(update.notes, selectable=True)]),
            ),
            actions=[ft.TextButton("Cerrar", on_click=lambda e: self.page.pop_dialog())],
        ))

    # ------------------------------------------------------------ helpers

    def _activity_height(self, page_height: float | None = None) -> int:
        height = page_height or self.page.height or self.page.window.height or 640
        return max(200, int(height * ACTIVITY_HEIGHT_RATIO))

    def _on_page_resize(self, e: ft.PageResizeEvent):
        self._activity_card.height = self._activity_height(e.height)
        self._activity_card.update()

    def _current_client(self):
        if not self.selected_client_name:
            return None
        return self.store.get(self.selected_client_name)

    def _notify(self, message: str):
        dialog = ft.AlertDialog(
            title=ft.Text("Aviso", selectable=True),
            content=ft.Text(message, selectable=True),
            actions=[ft.TextButton("Aceptar", on_click=lambda e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)

    def _set_busy(self, busy: bool, status: str = ""):
        self.progress.visible = busy
        self.cancel_button.visible = busy
        self.cancel_button.disabled = False
        if status:
            self.status_text.value = status
        self.btn_rules.disabled = busy
        self.btn_groups.disabled = busy
        self.btn_report.disabled = busy or not self.selected_client_name
        self.btn_recommendations.disabled = busy or not self.selected_client_name
        self.resume_field.disabled = busy
        if not busy:
            self._active_task = None
        self.page.update()

    def _on_cancel(self, e):
        if not self._active_task or self._active_task.done():
            return
        self._cancel_event.set()
        self._active_task.cancel()
        self.cancel_button.disabled = True
        self.status_text.value = "Cancelando..."
        self.page.update()
        self.log_panel.log("Cancelación solicitada por el usuario.", "warning")

    def _refresh_stats(self):
        rules_count = len(self.rules_cache) if self.rules_cache else 0
        groups_count = len(self.groups_cache) if self.groups_cache else 0
        report_name = self.last_report_path.name if self.last_report_path else "—"
        self._stats_row.controls = [
            stat_tile("Reglas en caché", str(rules_count), ft.Icons.SHIELD_OUTLINED, theme.PRIMARY),
            stat_tile("Grupos / filiales", str(groups_count), ft.Icons.ACCOUNT_TREE_OUTLINED, theme.ACCENT),
            stat_tile("Último reporte", report_name, ft.Icons.INSERT_DRIVE_FILE_OUTLINED, theme.SUCCESS),
        ]
        self.page.update()

    def _try_load_caches(self) -> list[str]:
        """Carga los cachés del cliente que sean de hoy. Devuelve avisos de los que se ignoraron por
        ser de días anteriores (los datos de Trend Micro siempre deben ser del día)."""
        self.rules_cache = self.groups_cache = self.recommendations_cache = None
        self.rules_cache_time = self.groups_cache_time = None
        self.resume_field.value = "0"
        client = self._current_client()
        if not client:
            return []
        ignored = []

        def load_today(path, label):
            moment = today_file_time(path)
            if moment:
                return json.loads(path.read_text(encoding="utf-8")), moment
            if path.exists():
                ignored.append(f"{label} en caché son del {file_time(path):%d/%m/%Y}: no se usan.")
            return None, None

        self.rules_cache, self.rules_cache_time = load_today(rules_cache_file(client.name), "Las reglas IPS")
        groups, self.groups_cache_time = load_today(groups_cache_file(client.name), "Los grupos/filiales")
        self.groups_cache = None if groups is None else {g.get("ID"): g for g in groups}
        self.recommendations_cache, _ = load_today(
            recommendations_cache_file(client.name), "Los datos del escaneo de recomendaciones a medias"
        )
        self.resume_field.value = (
            str(self.recommendations_cache["last_position"]) if self.recommendations_cache else "0"
        )
        return ignored

    # ------------------------------------------------------------ actions

    def _on_client_change(self, e):
        self.selected_client_name = self.client_dropdown.value
        ignored = self._try_load_caches()
        self.btn_report.disabled = not self.selected_client_name
        self.btn_recommendations.disabled = not self.selected_client_name
        self.log_panel.log(f"Cliente seleccionado: {self.selected_client_name}", "info")
        for message in ignored:
            self.log_panel.log(f"{message} Se consultarán de nuevo en Trend Micro cuando se necesiten.", "info")
        self._refresh_stats()

    def _open_clients(self, e):
        def on_change():
            self.client_dropdown.options = [ft.dropdown.Option(name) for name in self.store.names()]
            if self.vuln_view is not None:
                self.vuln_view.refresh_clients()
            if self.monthly_view is not None:
                self.monthly_view.refresh_clients()
            if self.explorer_view is not None:
                self.explorer_view.refresh_clients()
            self.page.update()

        open_clients_dialog(self.page, self.store, on_change)

    def _open_auth_settings(self, e):
        open_auth_config_dialog(
            self.page, self.auth_config, self.access, self.store.names(), self.current_user_email
        )

    def _toggle_theme(self, e):
        is_dark = self.page.theme_mode == ft.ThemeMode.DARK
        self.page.theme_mode = ft.ThemeMode.LIGHT if is_dark else ft.ThemeMode.DARK
        self.page.bgcolor = theme.SURFACE_DARK if not is_dark else theme.SURFACE_LIGHT
        self.theme_toggle.icon = ft.Icons.LIGHT_MODE_OUTLINED if not is_dark else ft.Icons.DARK_MODE_OUTLINED
        self.page.update()

    def _on_logout_click(self, e):
        def confirm(e):
            self.page.pop_dialog()
            if self._active_task and not self._active_task.done():
                self._cancel_event.set()
                self._active_task.cancel()
            self._on_logout()

        dialog = ft.AlertDialog(
            title=ft.Text("Cerrar sesión", selectable=True),
            content=ft.Text(
                f"¿Seguro que quieres cerrar la sesión de {self.current_user_email}?", selectable=True
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda e: self.page.pop_dialog()),
                ft.FilledButton("Cerrar sesión", on_click=confirm),
            ],
        )
        self.page.show_dialog(dialog)

    def _open_output_folder(self, e):
        os.startfile(output_dir())

    def _on_generate_rules(self, e):
        self._cancel_event.clear()
        self._active_task = self.page.run_task(self._generate_rules_async)

    async def _generate_rules_async(self):
        client = self._current_client()
        if not client:
            self._notify("Debe seleccionar un cliente.")
            return

        self._set_busy(True, "Descargando reglas IPS desde Trend Micro...")
        self.log_panel.log(f"Iniciando descarga de reglas para '{client.name}'...", "info")
        try:
            rules = await self._download_rules(client, TrendMicroClient(client.api_key, client.region))
            self.log_panel.log(f"Se generaron {len(rules)} reglas para '{client.name}'.", "success")
            self._set_busy(False, f"Reglas actualizadas: {len(rules)}")
        except OperationCancelled:
            self.log_panel.log("Descarga de reglas cancelada por el usuario.", "warning")
            self._set_busy(False, "Descarga de reglas cancelada.")
        except asyncio.CancelledError:
            self.log_panel.log("Descarga de reglas cancelada por el usuario.", "warning")
            self._set_busy(False, "Descarga de reglas cancelada.")
            raise
        except TrendMicroApiError as ex:
            self.log_panel.log(f"Error al consultar la API: {ex}", "error")
            self._set_busy(False, "Ocurrió un error al actualizar las reglas.")
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"Error inesperado: {ex}", "error")
            self._set_busy(False, "Ocurrió un error inesperado.")
        finally:
            self._refresh_stats()

    async def _download_rules(self, client, api: TrendMicroClient) -> dict:
        def progress_cb(count):
            self.status_text.value = f"Reglas descargadas hasta ahora: {count}"
            self.page.update()

        rules = await asyncio.to_thread(api.fetch_intrusion_prevention_rules, progress_cb, self._cancel_event.is_set)
        rules_cache_file(client.name).write_text(json.dumps(rules, indent=2, ensure_ascii=False), encoding="utf-8")
        self.rules_cache = {str(k): v for k, v in rules.items()}
        self.rules_cache_time = datetime.now()
        return rules

    async def _download_groups(self, client, api: TrendMicroClient) -> list:
        groups = await asyncio.to_thread(api.fetch_computer_groups)
        groups_cache_file(client.name).write_text(json.dumps(groups, ensure_ascii=False), encoding="utf-8")
        self.groups_cache = {g.get("ID"): g for g in groups}
        self.groups_cache_time = datetime.now()
        return groups

    async def _choose_cache_refresh(self, client) -> tuple[bool, bool] | None:
        """Antes de los pasos 3 y 4: qué cachés hay que descargar, (reglas, grupos), o None si el
        usuario canceló. Lo que no sea de hoy se descarga sin preguntar; si hay datos de hoy, se
        pregunta si usarlos. Los grupos siempre se necesitan, para la filial de cada equipo."""
        rules_today = self.rules_cache is not None and is_today(self.rules_cache_time)
        groups_today = self.groups_cache is not None and is_today(self.groups_cache_time)

        today = []
        if rules_today:
            today.append(("las reglas IPS", self.rules_cache_time))
        if groups_today:
            today.append(("los grupos/filiales", self.groups_cache_time))
        refresh = False
        if today:
            what = " y ".join(label for label, _ in today) + f" de {client.name}"
            refresh = await ask_use_today_data(self.page, what, min(t for _, t in today), "uno o dos minutos")
            if refresh is None:
                return None
        return (refresh or not rules_today, refresh or not groups_today)

    async def _refresh_caches(self, client, api: TrendMicroClient, rules: bool, groups: bool) -> None:
        if rules:
            self.status_text.value = "Descargando las reglas IPS de hoy..."
            self.page.update()
            self.log_panel.log(f"Descargando las reglas IPS de '{client.name}' (datos del día)...", "info")
            count = len(await self._download_rules(client, api))
            self.log_panel.log(f"Reglas IPS actualizadas: {count}.", "info")
        elif self.rules_cache_time:
            self.log_panel.log(f"Se usan las reglas IPS de hoy ({self.rules_cache_time:%H:%M}).", "info")
        if groups:
            self.log_panel.log(f"Descargando los grupos/filiales de '{client.name}' (datos del día)...", "info")
            count = len(await self._download_groups(client, api))
            self.log_panel.log(f"Grupos/filiales actualizados: {count}.", "info")
        self._refresh_stats()

    def _on_generate_groups(self, e):
        self._cancel_event.clear()
        self._active_task = self.page.run_task(self._generate_groups_async)

    async def _generate_groups_async(self):
        client = self._current_client()
        if not client:
            self._notify("Debe seleccionar un cliente.")
            return

        self._set_busy(True, "Descargando grupos / filiales...")
        self.log_panel.log(f"Iniciando descarga de grupos/filiales para '{client.name}'...", "info")
        try:
            groups = await self._download_groups(client, TrendMicroClient(client.api_key, client.region))

            output_path = output_dir() / timestamped_filename(f"Filiales_{client.name}")
            await asyncio.to_thread(build_groups_report, groups, output_path)

            self.log_panel.log(f"Se encontraron {len(groups)} grupos/filiales. Excel: {output_path.name}", "success", file=output_path)
            self._set_busy(False, f"Grupos actualizados: {len(groups)}")
            show_saved_file_dialog(
                self.page, self.log_panel, "Reporte de grupos / filiales listo",
                f"{client.name}: {len(groups)} grupos/filiales.", output_path,
            )
        except asyncio.CancelledError:
            self.log_panel.log("Descarga de grupos/filiales cancelada por el usuario.", "warning")
            self._set_busy(False, "Descarga de grupos/filiales cancelada.")
            raise
        except TrendMicroApiError as ex:
            self.log_panel.log(f"Error al consultar la API: {ex}", "error")
            self._set_busy(False, "Ocurrió un error al actualizar los grupos.")
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"Error inesperado: {ex}", "error")
            self._set_busy(False, "Ocurrió un error inesperado.")
        finally:
            self._refresh_stats()

    def _on_generate_report(self, e):
        self._cancel_event.clear()
        self._active_task = self.page.run_task(self._generate_report_async)

    async def _generate_report_async(self):
        client = self._current_client()
        if not client:
            self._notify("Debe seleccionar un cliente.")
            return
        refresh = await self._choose_cache_refresh(client)
        if refresh is None:
            self.log_panel.log("Generación del reporte de firmas cancelada.", "warning")
            return

        self._set_busy(True, "Descargando equipos y generando el reporte...")
        self.log_panel.log(f"Iniciando generación de reporte para '{client.name}'...", "info")
        try:
            api = TrendMicroClient(client.api_key, client.region)
            await self._refresh_caches(client, api, *refresh)
            self.status_text.value = "Descargando equipos y generando el reporte..."
            self.page.update()
            computers = await asyncio.to_thread(api.fetch_computers)
            self.log_panel.log(f"Se obtuvieron {len(computers)} equipos.", "info")

            output_path = output_dir() / timestamped_filename("ReporteFirmasIPs")
            stats = await asyncio.to_thread(
                build_signatures_report, computers, self.rules_cache, output_path, self.groups_cache
            )

            self.last_report_path = output_path
            self.log_panel.log(
                f"Reporte generado: {output_path.name} "
                f"({stats['total_computers']} equipos, {stats['total_rows']} filas, "
                f"{stats['computers_without_rules']} sin reglas asignadas).",
                "success",
                file=output_path,
            )
            self._set_busy(False, "Reporte generado correctamente.")
            show_saved_file_dialog(
                self.page, self.log_panel, "Reporte de firmas listo",
                f"{client.name}: {stats['total_computers']} equipos, {stats['total_rows']} filas.", output_path,
            )
        except asyncio.CancelledError:
            self.log_panel.log("Generación del reporte de firmas cancelada por el usuario.", "warning")
            self._set_busy(False, "Generación del reporte cancelada.")
            raise
        except TrendMicroApiError as ex:
            self.log_panel.log(f"Error al consultar la API: {ex}", "error")
            self._set_busy(False, "Ocurrió un error al generar el reporte.")
        except Exception as ex:  # noqa: BLE001
            self.log_panel.log(f"Error inesperado: {ex}", "error")
            self._set_busy(False, "Ocurrió un error inesperado.")
        finally:
            self._refresh_stats()

    def _on_generate_recommendations(self, e):
        self._cancel_event.clear()
        self._active_task = self.page.run_task(self._generate_recommendations_async)

    async def _generate_recommendations_async(self):
        client = self._current_client()
        if not client:
            self._notify("Debe seleccionar un cliente.")
            return
        refresh = await self._choose_cache_refresh(client)
        if refresh is None:
            self.log_panel.log("Generación del reporte de recomendaciones cancelada.", "warning")
            return

        try:
            start_index = max(0, int(self.resume_field.value))
        except (TypeError, ValueError):
            start_index = 0
        self.resume_field.value = str(start_index)

        existing_rows = existing_missing_ids = None
        if start_index > 0 and self.recommendations_cache:
            existing_rows = self.recommendations_cache.get("rows", [])
            existing_missing_ids = self.recommendations_cache.get("missing_ids", [])

        cache_path = recommendations_cache_file(client.name)
        self._set_busy(True, "Descargando equipos para el escaneo de recomendaciones...")
        self.log_panel.log(
            f"Iniciando escaneo de recomendaciones para '{client.name}' desde la posición {start_index}...", "info"
        )
        try:
            api = TrendMicroClient(client.api_key, client.region)
            await self._refresh_caches(client, api, *refresh)
            self.status_text.value = "Descargando equipos para el escaneo de recomendaciones..."
            self.page.update()
            computers = await asyncio.to_thread(api.fetch_computers)

            if start_index > 0 and self.recommendations_cache:
                cached_total = self.recommendations_cache.get("total_computers")
                if cached_total is not None and cached_total != len(computers):
                    self.log_panel.log(
                        f"Aviso: la cantidad de equipos cambió desde el último escaneo "
                        f"({cached_total} -> {len(computers)}). La posición de reanudo podría no "
                        "corresponder exactamente al mismo equipo.",
                        "warning",
                    )

            def progress_cb(position, total, missing_count):
                self.resume_field.value = str(position)
                self.status_text.value = f"Recomendaciones: {position}/{total} equipos (fallidos: {missing_count})"
                self.log_panel.log(
                    f"Progreso recomendaciones: {position}/{total} equipos revisados, {missing_count} fallidos.",
                    "info",
                )
                self.page.update()

            result = await asyncio.to_thread(
                scan_recommendations,
                api,
                computers,
                self.rules_cache,
                cache_path,
                start_index,
                existing_rows,
                existing_missing_ids,
                50,
                progress_cb,
                self._cancel_event.is_set,
            )

            output_path = output_dir() / timestamped_filename(f"ReporteRecomendaciones_{client.name}")
            stats = await asyncio.to_thread(build_recommendations_report, result["rows"], output_path, self.groups_cache)

            self.last_report_path = output_path
            cache_path.unlink(missing_ok=True)
            self._try_load_caches()

            self.log_panel.log(
                f"Reporte de recomendaciones generado: {output_path.name} "
                f"({stats['total_rows']} equipos, {len(result['missing_ids'])} fallidos).",
                "success",
                file=output_path,
            )
            self._set_busy(False, "Reporte de recomendaciones generado correctamente.")
            show_saved_file_dialog(
                self.page, self.log_panel, "Reporte de recomendaciones listo",
                f"{client.name}: {stats['total_rows']} equipos, {len(result['missing_ids'])} fallidos.", output_path,
            )
        except ScanCancelled:
            self._try_load_caches()
            self.log_panel.log(
                f"Escaneo de recomendaciones cancelado por el usuario. "
                f"Posición para reanudar: {self.resume_field.value}.",
                "warning",
            )
            self._set_busy(False, "Escaneo de recomendaciones cancelado.")
        except asyncio.CancelledError:
            self.log_panel.log("Escaneo de recomendaciones cancelado por el usuario.", "warning")
            self._set_busy(False, "Escaneo de recomendaciones cancelado.")
            raise
        except TrendMicroApiError as ex:
            self.log_panel.log(f"Error al consultar la API: {ex}", "error")
            self._set_busy(False, "Ocurrió un error al generar el reporte de recomendaciones.")
        except Exception as ex:  # noqa: BLE001
            self._try_load_caches()
            self.log_panel.log(
                f"El escaneo de recomendaciones se interrumpió: {ex}. "
                f"Posición para reanudar: {self.resume_field.value}.",
                "warning",
            )
            self._set_busy(False, "El escaneo de recomendaciones se interrumpió.")
        finally:
            self._refresh_stats()


def main(page: ft.Page) -> None:
    page.title = "Gestor de Firmas IPS"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = theme.build_theme()
    page.dark_theme = theme.build_dark_theme()
    page.bgcolor = theme.SURFACE_LIGHT
    page.padding = 0

    page.window.width = 460
    page.window.height = 640
    page.window.center()

    auth_config = AuthConfig.load()

    def show_login():
        page.on_resize = None  # el controlador anterior (si hubo sesión) ya no está en pantalla
        page.controls.clear()
        login_view = LoginView(page, auth_config)
        page.add(login_view.build(on_success=show_app))
        page.update()

    def show_app(user_email: str, access: AccessList, store: ClientStore):
        page.controls.clear()
        page.window.maximized = True
        page.window.update()
        controller = AppController(page, auth_config, access, store, user_email, on_logout=show_login)
        page.add(controller.build())
        controller.log_panel.mounted = True
        page.update()
        page.run_task(controller.check_for_update)

    if auth_config is None:
        page.add(
            ft.Container(
                expand=True,
                alignment=ft.alignment.Alignment.CENTER,
                content=ft.Text(
                    "Falta el archivo config/auth_config.json, o no es válido. "
                    "Pídelo a un administrador y cópialo en la carpeta config, junto a la app.",
                    size=14, color=theme.ERROR, text_align=ft.TextAlign.CENTER, selectable=True,
                ),
            )
        )
        return

    show_login()
