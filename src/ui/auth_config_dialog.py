"""Diálogo para rotar tenant_id / client_id / client_secret (config/auth_config.json), y para
agregar usuarios autorizados, ascenderlos/degradarlos entre admin y usuario normal (son listas
mutuamente excluyentes: cambiar de rol los mueve de lista, nunca los deja en ambas), o eliminarlos
definitivamente. El correo remitente y el dominio permitido se muestran como referencia, pero por
el momento son fijos y no se editan desde aquí."""

import flet as ft

from src import theme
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

    # Sin scroll/altura propios a propósito: anidar un Column scrolleable dentro del Column
    # scrolleable del diálogo hace que Flet deje de renderizar todo lo que va después. El
    # diálogo entero ya es scrolleable, así que esta lista simplemente crece dentro de ese scroll.
    users_list = ft.Column(spacing=2)

    def confirm_delete_user(email: str):
        def do_delete(e):
            page.pop_dialog()
            auth_config.remove_user(email)
            refresh_users_list()

        page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Eliminar usuario", selectable=True),
                content=ft.Text(
                    f"¿Seguro que quieres eliminar definitivamente a '{email}'? "
                    "Ya no podrá iniciar sesión hasta que se vuelva a agregar.",
                    selectable=True,
                ),
                actions=[
                    ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                    ft.FilledButton("Eliminar", icon=ft.Icons.DELETE_OUTLINE, on_click=do_delete),
                ],
            )
        )

    def refresh_users_list(update: bool = True):
        admins = {u.strip().lower() for u in auth_config.admin_users}
        # authorized_users y admin_users son mutuamente excluyentes: se muestra la unión de
        # ambas para no perder de vista a los admins.
        all_emails = sorted(
            set(auth_config.authorized_users) | set(auth_config.admin_users),
            key=lambda e: e.strip().lower(),
        )
        rows = []
        for email in all_emails:
            is_admin_now = email.strip().lower() in admins
            label = f"{email}  (admin)" if is_admin_now else email

            def toggle_role(e, email=email, is_admin_now=is_admin_now):
                auth_config.add_or_update_user(email, not is_admin_now)
                refresh_users_list()

            def delete_user(e, email=email):
                confirm_delete_user(email)

            rows.append(
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(label, size=13, selectable=True, expand=True),
                        ft.IconButton(
                            icon=ft.Icons.ARROW_DOWNWARD if is_admin_now else ft.Icons.ARROW_UPWARD,
                            icon_size=16,
                            tooltip="Quitar rol de administrador" if is_admin_now else "Ascender a administrador",
                            on_click=toggle_role,
                        ),
                        ft.IconButton(
                            icon=ft.Icons.DELETE_OUTLINE,
                            icon_size=16,
                            icon_color=theme.ERROR,
                            tooltip="Eliminar usuario definitivamente",
                            on_click=delete_user,
                        ),
                    ],
                )
            )
        users_list.controls = rows
        if update:
            users_list.update()

    new_user_field = ft.TextField(
        label="Nuevo usuario o correo existente", hint_text="usuario", width=250,
        suffix=f"@{auth_config.allowed_domain}",
    )
    new_user_admin_checkbox = ft.Checkbox(label="Administrador", value=False)
    new_user_error = ft.Text("", size=12, color=theme.ERROR, selectable=True)

    def add_or_update_user(e):
        new_user_error.value = ""
        raw = (new_user_field.value or "").strip().lower()
        if not raw:
            new_user_error.value = "Ingresa un correo."
            page.update()
            return
        email = raw if "@" in raw else f"{raw}@{auth_config.allowed_domain.lower()}"
        if not email.endswith(f"@{auth_config.allowed_domain.lower()}"):
            new_user_error.value = f"El correo debe pertenecer al dominio {auth_config.allowed_domain}."
            page.update()
            return

        existing_lower = {u.strip().lower() for u in auth_config.authorized_users} | {
            u.strip().lower() for u in auth_config.admin_users
        }
        was_already_authorized = email in existing_lower
        make_admin = new_user_admin_checkbox.value
        auth_config.add_or_update_user(email, make_admin)

        new_user_field.value = ""
        new_user_admin_checkbox.value = False
        refresh_users_list()
        page.update()

        role = "administrador" if make_admin else "usuario normal"
        action = "actualizado" if was_already_authorized else "agregado"
        page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Listo", selectable=True),
                content=ft.Text(f"'{email}' fue {action} correctamente como {role}.", selectable=True),
                actions=[ft.TextButton("Aceptar", on_click=lambda e: page.pop_dialog())],
            )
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
                scroll=ft.ScrollMode.AUTO,
                height=560,
                controls=[
                    ft.Text("Credenciales del tenant (Azure AD)", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    tenant_id_field,
                    client_id_field,
                    client_secret_field,
                    sender_email_field,
                    domain_field,
                    ft.FilledButton("Guardar credenciales", icon=ft.Icons.SAVE_OUTLINED, on_click=save_credentials),
                    ft.Divider(),
                    ft.Text("Usuarios autorizados", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    users_list,
                    ft.Text(
                        "Agregar usuario o cambiar rol", size=12, weight=ft.FontWeight.W_600, selectable=True,
                    ),
                    ft.Row(spacing=8, controls=[new_user_field, new_user_admin_checkbox]),
                    new_user_error,
                    ft.FilledButton(
                        "Agregar / actualizar usuario", icon=ft.Icons.PERSON_ADD_OUTLINED,
                        on_click=add_or_update_user,
                    ),
                ],
            ),
        ),
        actions=[ft.TextButton("Cerrar", on_click=close_dialog)],
    )

    refresh_users_list(update=False)
    page.show_dialog(dialog)
