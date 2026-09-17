"""Diálogo para administrar clientes (nombre, API key, región) sin tocar código fuente."""

import flet as ft

from src.config import Client, ClientStore


def open_clients_dialog(page: ft.Page, store: ClientStore, on_change) -> None:
    name_field = ft.TextField(label="Nombre del cliente", width=320)
    api_key_field = ft.TextField(label="API key", width=320, password=True, can_reveal_password=True)
    region_field = ft.TextField(label="Región", width=320, value="us-1")

    list_column = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO, height=180)

    def refresh_list(update: bool = True):
        list_column.controls.clear()
        for client in store.clients:
            list_column.controls.append(
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(f"{client.name}  ·  {client.region}", size=13, selectable=True),
                        ft.IconButton(
                            icon=ft.Icons.DELETE_OUTLINE,
                            icon_size=18,
                            tooltip="Eliminar",
                            on_click=lambda e, n=client.name: remove_client(n),
                        ),
                    ],
                )
            )
        if update:
            list_column.update()

    def add_client(e):
        if not name_field.value or not api_key_field.value:
            page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("Aviso", selectable=True),
                    content=ft.Text("Nombre y API key son obligatorios.", selectable=True),
                    actions=[ft.TextButton("Aceptar", on_click=lambda e: page.pop_dialog())],
                )
            )
            return
        store.upsert(Client(name=name_field.value.strip(), api_key=api_key_field.value.strip(), region=(region_field.value or "us-1").strip()))
        name_field.value = ""
        api_key_field.value = ""
        region_field.value = "us-1"
        refresh_list()
        on_change()
        page.update()

    def remove_client(name: str):
        store.remove(name)
        refresh_list()
        on_change()

    def close_dialog(e):
        page.pop_dialog()

    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Gestionar clientes", selectable=True),
        content=ft.Container(
            width=380,
            content=ft.Column(
                spacing=7,
                tight=True,
                controls=[
                    ft.Text("Clientes configurados", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    list_column,
                    ft.Divider(),
                    ft.Text("Agregar / actualizar cliente", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    name_field,
                    api_key_field,
                    region_field,
                    ft.FilledButton("Guardar cliente", icon=ft.Icons.SAVE_OUTLINED, on_click=add_client),
                ],
            ),
        ),
        actions=[ft.TextButton("Cerrar", on_click=close_dialog)],
    )

    refresh_list(update=False)
    page.show_dialog(dialog)
