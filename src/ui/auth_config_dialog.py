"""Diálogo "Gestionar autenticación" (solo administradores): usuarios de la lista central con su rol
y sus clientes, y la credencial de Microsoft Graph de este equipo.

Los usuarios se guardan en la configuración central (src/services/central_config.py), así que el
cambio vale para todo el equipo desde el siguiente inicio de sesión de cada persona."""

import asyncio

import flet as ft

from src import theme
from src.auth_config import AuthConfig
from src.services import sharepoint
from src.services.central_config import ALL_CLIENTS, FALLBACK_ADMIN_EMAILS, AccessList, User
from src.services.shared_store import client_key


def open_auth_config_dialog(
    page: ft.Page, auth_config: AuthConfig, access: AccessList, client_names: list[str], current_email: str,
) -> None:
    def show_message(title: str, message: str):
        page.show_dialog(ft.AlertDialog(
            title=ft.Text(title, selectable=True),
            content=ft.Text(message, selectable=True),
            actions=[ft.TextButton("Aceptar", on_click=lambda e: page.pop_dialog())],
        ))

    # ------------------------------------------------------------ usuarios

    # Sin scroll/altura propios a propósito: anidar un Column scrolleable dentro del Column
    # scrolleable del diálogo hace que Flet deje de renderizar todo lo que va después. El
    # diálogo entero ya es scrolleable, así que esta lista simplemente crece dentro de ese scroll.
    users_list = ft.Column(spacing=2)
    progress = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)
    error_text = ft.Text("", size=12, color=theme.ERROR, selectable=True)
    email_field = ft.TextField(
        label="Correo", hint_text="usuario", width=300, suffix=f"@{access.allowed_domain}",
    )
    client_checks = [ft.Checkbox(label=name, value=False) for name in client_names]
    clients_area = ft.Column(
        spacing=0,
        controls=[
            ft.Text("Clientes que puede usar", size=12, color=theme.MUTED_LIGHT, selectable=True),
            ft.Row(wrap=True, spacing=8, run_spacing=0, controls=client_checks),
        ],
    )

    def on_admin_change(e):
        clients_area.visible = not admin_check.value
        page.update()

    admin_check = ft.Checkbox(label="Administrador (todos los clientes)", value=False, on_change=on_admin_change)
    save_button = ft.FilledButton("Guardar usuario", icon=ft.Icons.PERSON_ADD_OUTLINED)

    def clients_label(user: User) -> str:
        if user.is_admin:
            return "Administrador · todos los clientes"
        if ALL_CLIENTS in user.clients:
            return "Usuario · todos los clientes"
        return f"Usuario · {', '.join(user.clients) or 'sin clientes'}"

    def fill_form(user: User | None):
        email_field.value = user.email.removesuffix(f"@{access.allowed_domain}") if user else ""
        admin_check.value = bool(user and user.is_admin)
        clients_area.visible = not admin_check.value
        assigned = {client_key(c) for c in user.clients} if user and not user.is_admin else set()
        for check in client_checks:
            check.value = ALL_CLIENTS in assigned or client_key(check.label) in assigned
        error_text.value = ""

    def edit_user(user: User):
        fill_form(user)
        page.update()

    def is_protected(email: str) -> bool:
        """Los de emergencia siempre son administradores, y nadie se quita el acceso a sí mismo."""
        return email in FALLBACK_ADMIN_EMAILS or email == current_email.lower()

    def refresh_users_list():
        users_list.controls = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Column(spacing=0, expand=True, controls=[
                        ft.Text(user.email, size=13, selectable=True),
                        ft.Text(clients_label(user), size=11, color=theme.MUTED_LIGHT, selectable=True),
                    ]),
                    ft.IconButton(
                        icon=ft.Icons.EDIT_OUTLINED, icon_size=16, tooltip="Cambiar rol o clientes",
                        disabled=is_protected(user.email), on_click=lambda e, u=user: edit_user(u),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE, icon_size=16, tooltip="Eliminar usuario",
                        icon_color=None if is_protected(user.email) else theme.ERROR,
                        disabled=is_protected(user.email), on_click=lambda e, u=user: confirm_delete(u.email),
                    ),
                ],
            )
            for user in sorted(access.users, key=lambda u: u.email)
        ]

    async def run(action, *args) -> bool:
        """Ejecuta un cambio en la lista central sin congelar la ventana."""
        error_text.value = ""
        progress.visible = True
        save_button.disabled = users_list.disabled = True
        page.update()
        try:
            await asyncio.to_thread(action, *args)
            return True
        except Exception as ex:  # noqa: BLE001
            error_text.value = f"No se guardó el cambio: {ex}"
            return False
        finally:
            progress.visible = False
            save_button.disabled = users_list.disabled = False
            refresh_users_list()
            page.update()

    def confirm_delete(email: str):
        async def do_delete(e):
            page.pop_dialog()
            await run(access.remove_user, email, current_email)

        page.show_dialog(ft.AlertDialog(
            title=ft.Text("Eliminar usuario", selectable=True),
            content=ft.Text(
                f"¿Seguro que quieres eliminar a '{email}'? No podrá iniciar sesión hasta que se vuelva a agregar.",
                selectable=True,
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                ft.FilledButton("Eliminar", icon=ft.Icons.DELETE_OUTLINE, on_click=do_delete),
            ],
        ))

    async def save_user(e):
        raw = (email_field.value or "").strip().lower()
        email = raw if "@" in raw else f"{raw}@{access.allowed_domain}"
        problem = ""
        if not raw:
            problem = "Ingresa un correo."
        elif not email.endswith(f"@{access.allowed_domain}"):
            problem = f"El correo debe pertenecer al dominio {access.allowed_domain}."
        elif is_protected(email):
            problem = "No se puede cambiar tu propio usuario ni el de un administrador de emergencia."
        if problem:
            error_text.value = problem
            page.update()
            return
        clients = [c.label for c in client_checks if c.value]
        if await run(access.save_user, email, bool(admin_check.value), clients, current_email):
            detail = clients_label(access.get(email))
            fill_form(None)
            page.update()
            show_message("Usuario guardado", f"{email}\n{detail}\n\nSe aplica la próxima vez que inicie sesión.")

    save_button.on_click = save_user

    # ------------------------------------------------------------ credencial de este equipo

    tenant_id_field = ft.TextField(label="Tenant ID", width=400, value=auth_config.tenant_id)
    client_id_field = ft.TextField(label="Client ID", width=400, value=auth_config.client_id)
    client_secret_field = ft.TextField(
        label="Client secret (dejar en blanco para no cambiarlo)",
        width=400, password=True, can_reveal_password=True,
    )

    def save_credentials(e):
        tenant_id, client_id = (tenant_id_field.value or "").strip(), (client_id_field.value or "").strip()
        if not tenant_id or not client_id:
            show_message("Aviso", "Tenant ID y Client ID son obligatorios.")
            return
        auth_config.tenant_id, auth_config.client_id = tenant_id, client_id
        if client_secret_field.value:
            auth_config.client_secret = client_secret_field.value.strip()
        auth_config.save()
        sharepoint.reset()
        client_secret_field.value = ""
        show_message("Guardado", "Credencial actualizada en este equipo. Los demás equipos conservan la suya.")

    def close_dialog(e):
        client_secret_field.value = ""
        page.pop_dialog()

    def heading(text: str) -> ft.Text:
        return ft.Text(text, size=12, weight=ft.FontWeight.W_600, selectable=True)

    refresh_users_list()
    page.show_dialog(ft.AlertDialog(
        modal=True,
        title=ft.Text("Gestionar autenticación", selectable=True),
        content=ft.Container(
            width=460,
            content=ft.Column(
                spacing=7,
                scroll=ft.ScrollMode.AUTO,
                height=560,
                controls=[
                    heading("Usuarios autorizados (para todo el equipo)"),
                    users_list,
                    ft.Divider(),
                    heading("Agregar o cambiar un usuario"),
                    email_field,
                    admin_check,
                    clients_area,
                    error_text,
                    ft.Row(spacing=8, controls=[save_button, progress]),
                    ft.Divider(),
                    heading("Credencial de Microsoft (solo este equipo)"),
                    tenant_id_field,
                    client_id_field,
                    client_secret_field,
                    ft.Text(f"Correo remitente: {access.sender_email}", size=12, color=theme.MUTED_LIGHT, selectable=True),
                    ft.OutlinedButton("Guardar credencial", icon=ft.Icons.SAVE_OUTLINED, on_click=save_credentials),
                ],
            ),
        ),
        actions=[ft.TextButton("Cerrar", on_click=close_dialog)],
    ))
