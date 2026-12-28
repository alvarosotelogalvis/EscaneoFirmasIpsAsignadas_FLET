"""Pantalla de login: correo @interlan.com.co + código OTP de 6 dígitos enviado por correo.

La lista de usuarios se lee de la configuración central en cada intento, y las API keys solo después
de verificar el código. Sin conexión con esa configuración no se puede entrar."""

import asyncio

import flet as ft

from src import theme
from src.auth_config import AuthConfig
from src.config import ClientStore
from src.services.central_config import AccessList
from src.services.graph_mailer import GraphMailer, GraphMailerError
from src.services.otp_service import OtpManager
from src.ui.components import section_card
from src.utils.paths import assets_dir, is_dev_environment

# Dominio que se muestra antes de poder leer el de la configuración central.
DEFAULT_DOMAIN = "interlan.com.co"


class LoginView:
    def __init__(self, page: ft.Page, auth_config: AuthConfig):
        self.page = page
        self.auth_config = auth_config
        self.otp_manager = OtpManager()
        self.access: AccessList | None = None
        self.mailer: GraphMailer | None = None
        self._verified = False  # código correcto; si falla la carga de clientes no hay que pedir otro
        self._active = True
        self._email = ""
        self._countdown_task = None

        self.email_field = ft.TextField(
            label="Correo corporativo", hint_text="usuario", width=320, autofocus=True,
            suffix=f"@{DEFAULT_DOMAIN}",
            value="alvarosg" if is_dev_environment() else None,
            on_submit=self._on_send_code,
        )
        self.code_field = ft.TextField(
            label="Código de verificación", width=320, max_length=6,
            keyboard_type=ft.KeyboardType.NUMBER, on_submit=self._on_verify_code,
        )
        self.send_button = ft.FilledButton("Enviar código", icon=ft.Icons.MAIL_OUTLINE, on_click=self._on_send_code)
        self.verify_button = ft.FilledButton("Verificar", icon=ft.Icons.LOGIN, on_click=self._on_verify_code)
        self.resend_button = ft.TextButton("Reenviar código", on_click=self._on_resend_code, disabled=True)
        self.change_email_button = ft.TextButton("Cambiar correo", on_click=self._on_change_email)
        self.progress = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)
        self.error_text = ft.Text("", size=12, color=theme.ERROR, selectable=True)
        self.countdown_text = ft.Text("", size=12, color=theme.MUTED_LIGHT, selectable=True)

        self.step_1 = ft.Column(
            spacing=7,
            controls=[
                ft.Text(
                    "Ingresa tu correo corporativo para recibir un código de acceso de un solo uso.",
                    size=12, color=theme.MUTED_LIGHT, selectable=True,
                ),
                self.email_field,
                ft.Row(spacing=5, controls=[self.send_button, self.progress]),
            ],
        )
        self.step2_hint = ft.Text("", size=12, color=theme.MUTED_LIGHT, selectable=True)
        self.step_2 = ft.Column(
            spacing=7,
            visible=False,
            controls=[
                self.step2_hint,
                self.code_field,
                ft.Row(spacing=5, controls=[self.verify_button, self.progress]),
                self.countdown_text,
                ft.Row(spacing=2, wrap=True, controls=[self.resend_button, self.change_email_button]),
            ],
        )

    def build(self, on_success) -> ft.Control:
        self._on_success = on_success

        card = section_card(
            self.page,
            title="Iniciar sesión",
            icon=ft.Icons.LOCK_OUTLINE,
            subtitle="Acceso restringido a usuarios autorizados de Interlan.",
            content=ft.Column(
                spacing=7,
                controls=[self.step_1, self.step_2, self.error_text],
            ),
        )

        return ft.Container(
            expand=True,
            alignment=ft.alignment.Alignment.CENTER,
            bgcolor=theme.SURFACE_LIGHT,
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Image(src=str(assets_dir() / "logo1.png"), height=48, fit=ft.BoxFit.CONTAIN),
                    ft.Container(height=6),
                    ft.Container(card, width=380),
                ],
            ),
        )

    # ------------------------------------------------------------ helpers

    def _set_error(self, message: str):
        self.error_text.value = message
        self.page.update()

    def _set_busy(self, busy: bool):
        self.progress.visible = busy
        self.send_button.disabled = busy
        self.verify_button.disabled = busy
        self.page.update()

    def _on_change_email(self, e):
        if self._countdown_task:
            self._countdown_task.cancel()
        self._verified = False
        self.code_field.value = ""
        self.error_text.value = ""
        self.step_1.visible = True
        self.step_2.visible = False
        self.page.update()

    # ------------------------------------------------------------ paso 1: enviar código

    def _on_send_code(self, e):
        self.page.run_task(self._send_code_async)

    async def _send_code_async(self):
        raw = (self.email_field.value or "").strip().lower()
        self.error_text.value = ""
        if not raw:
            self._set_error("Ingresa tu correo corporativo.")
            return
        email = raw if "@" in raw else f"{raw}@{DEFAULT_DOMAIN}"

        self._set_busy(True)
        try:
            self.access = await asyncio.to_thread(AccessList.load)
        except Exception as ex:  # noqa: BLE001
            self._set_busy(False)
            self._set_error(f"No se pudo consultar la lista de usuarios. {ex}")
            return
        allowed, message = self.access.check_login(email)
        if not allowed:
            self._set_busy(False)
            self._set_error(message)
            return

        self._email = email
        self._verified = False
        try:
            self.mailer = GraphMailer(self.auth_config, self.access.sender_email)
            code = self.otp_manager.generate(email)
            await asyncio.to_thread(self.mailer.send_otp_email, email, code)
        except GraphMailerError as ex:
            self._set_busy(False)
            self._set_error(f"No se pudo enviar el código. Contacta al administrador. ({ex})")
            return
        except Exception as ex:  # noqa: BLE001
            self._set_busy(False)
            self._set_error(f"Error inesperado al enviar el código: {ex}")
            return

        self._set_busy(False)
        self.step2_hint.value = f"Enviamos un código a {email}. Vence en 3 minutos."
        self.code_field.value = ""
        self.step_1.visible = False
        self.step_2.visible = True
        self.page.update()
        self._start_countdown()

    # ------------------------------------------------------------ paso 2: verificar / reenviar

    def _on_verify_code(self, e):
        self.page.run_task(self._verify_code_async)

    async def _verify_code_async(self):
        self.error_text.value = ""
        if not self._verified:
            ok, message = self.otp_manager.verify(self._email, self.code_field.value or "")
            if not ok:
                self._set_error(message)
                return
            self._verified = True
            if self._countdown_task:
                self._countdown_task.cancel()

        self._set_busy(True)
        try:
            store = await asyncio.to_thread(ClientStore.load, self.access, self._email)
        except Exception as ex:  # noqa: BLE001
            self._set_busy(False)
            self._set_error(f"El código es correcto, pero no se pudieron cargar los clientes. Pulsa Verificar otra vez. {ex}")
            return
        self._active = False
        self._on_success(self._email, self.access, store)

    def _on_resend_code(self, e):
        self.page.run_task(self._resend_code_async)

    async def _resend_code_async(self):
        allowed, remaining = self.otp_manager.can_resend(self._email)
        if not allowed:
            self._set_error(f"Espera {remaining}s antes de reenviar el código.")
            return

        self.error_text.value = ""
        self._set_busy(True)
        try:
            code = self.otp_manager.generate(self._email)
            await asyncio.to_thread(self.mailer.send_otp_email, self._email, code)
        except GraphMailerError as ex:
            self._set_busy(False)
            self._set_error(f"No se pudo reenviar el código. Contacta al administrador. ({ex})")
            return
        except Exception as ex:  # noqa: BLE001
            self._set_busy(False)
            self._set_error(f"Error inesperado al reenviar el código: {ex}")
            return

        self._set_busy(False)
        self.step2_hint.value = f"Enviamos un nuevo código a {self._email}. Vence en 3 minutos."
        self.page.update()
        self._start_countdown()

    def _start_countdown(self):
        if self._countdown_task:
            self._countdown_task.cancel()
        self._countdown_task = self.page.run_task(self._countdown_async)

    async def _countdown_async(self):
        self.resend_button.disabled = True
        while self._active:
            remaining_otp = self.otp_manager.seconds_remaining(self._email)
            _, remaining_resend = self.otp_manager.can_resend(self._email)
            minutes, seconds = divmod(max(0, remaining_otp), 60)
            self.countdown_text.value = f"Código válido por {minutes:02d}:{seconds:02d}"
            self.resend_button.disabled = remaining_resend > 0
            if self._active:
                self.page.update()
            if remaining_otp <= 0:
                break
            await asyncio.sleep(1)
