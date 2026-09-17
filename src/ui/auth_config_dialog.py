"""Diálogo para rotar tenant_id / client_id / client_secret (config/auth_config.json) sin
editar el archivo a mano. El correo remitente, el dominio permitido y la lista de
correos autorizados se muestran como referencia, pero por el momento son fijos y no se
editan desde aquí."""

import flet as ft

from src.auth_config import AuthConfig


def open_auth_config_dialog(page: ft.Page, auth_config: AuthConfig) -> None:
    tenant_id_field = ft.TextField(label="Tenant ID", width=340, value=auth_config.tenant_id)
    client_id_field = ft.TextField(label="Client ID", width=340, value=auth_config.client_id)
    client_secret_field = ft.TextField(
        label="Client secret (dejar en blanco para no cambiarlo)",
        width=340, password=True, can_reveal_password=True,
    )
    sender_email_field = ft.TextField(
        label="Correo remitente", width=340, value=auth_config.sender_email, disabled=True,
        tooltip="Fijo por el momento, no editable desde la app.",
    )
    domain_field = ft.TextField(
        label="Dominio permitido", width=340, value=auth_config.allowed_domain, disabled=True,
        tooltip="Fijo por el momento, no editable desde la app.",
    )
    admins = {u.strip().lower() for u in auth_config.admin_users}
    users_list = ft.Column(
        spacing=2, scroll=ft.ScrollMode.AUTO, height=140,
        controls=[
            ft.Text(f"{email}  (admin)" if email.strip().lower() in admins else email, size=13, selectable=True)
            for email in auth_config.authorized_users
        ],
    )

    def save_credentials(e):
        auth_config.tenant_id = (tenant_id_field.value or "").strip()
        auth_config.client_id = (client_id_field.value or "").strip()
        if client_secret_field.value:
            auth_config.client_secret = client_secret_field.value.strip()
        # sender_email y allowed_domain quedan fijos, no se editan desde este diálogo.
        auth_config.save()

        # El secreto ya quedó guardado en disco: se limpia del campo para no dejarlo
        # visible en memoria de la UI más tiempo del necesario.
        client_secret_field.value = ""
        page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Guardado", selectable=True),
                content=ft.Text("Credenciales del tenant actualizadas.", selectable=True),
                actions=[ft.TextButton("Aceptar", on_click=lambda e: page.pop_dialog())],
            )
        )

    def close_dialog(e):
        client_secret_field.value = ""
        page.pop_dialog()

    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Gestionar autenticación", selectable=True),
        content=ft.Container(
            width=400,
            content=ft.Column(
                spacing=7,
                tight=True,
                scroll=ft.ScrollMode.AUTO,
                height=520,
                controls=[
                    ft.Text("Credenciales del tenant (Azure AD)", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    tenant_id_field,
                    client_id_field,
                    client_secret_field,
                    sender_email_field,
                    domain_field,
                    ft.FilledButton("Guardar credenciales", icon=ft.Icons.SAVE_OUTLINED, on_click=save_credentials),
                    ft.Divider(),
                    ft.Text(
                        "Correos autorizados (fijo por el momento, no editable desde la app)",
                        size=12, weight=ft.FontWeight.W_600, selectable=True,
                    ),
                    users_list,
                ],
            ),
        ),
        actions=[ft.TextButton("Cerrar", on_click=close_dialog)],
    )

    page.show_dialog(dialog)
