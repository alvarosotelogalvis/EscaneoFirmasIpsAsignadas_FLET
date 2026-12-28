"""Diálogo "Gestionar clientes" (solo administradores): nombre, API key y región de cada cliente.

Se guardan en la configuración central (src/services/central_config.py), para todo el equipo."""

import asyncio

import flet as ft

from src import theme
from src.config import Client, ClientStore


def open_clients_dialog(page: ft.Page, store: ClientStore, on_change) -> None:
    name_field = ft.TextField(label="Nombre del cliente", width=320)
    api_key_field = ft.TextField(label="API key", width=320, password=True, can_reveal_password=True)
    region_field = ft.TextField(label="Región", width=320, value="us-1")
    progress = ft.ProgressRing(width=16, height=16, stroke_width=2, visible=False)
    error_text = ft.Text("", size=12, color=theme.ERROR, selectable=True)
    save_button = ft.FilledButton("Guardar cliente", icon=ft.Icons.SAVE_OUTLINED)
    list_column = ft.Column(spacing=2, scroll=ft.ScrollMode.AUTO, height=180)

    def refresh_list():
        list_column.controls = [
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(f"{client.name}  ·  {client.region}", size=13, selectable=True),
                    ft.IconButton(
                        icon=ft.Icons.DELETE_OUTLINE, icon_size=18, tooltip="Eliminar",
                        on_click=lambda e, n=client.name: confirm_remove(n),
                    ),
                ],
            )
            for client in store.clients
        ]

    async def run(action, *args) -> bool:
        error_text.value = ""
        progress.visible = True
        save_button.disabled = list_column.disabled = True
        page.update()
        try:
            await asyncio.to_thread(action, *args)
        except Exception as ex:  # noqa: BLE001
            error_text.value = f"No se guardó el cambio: {ex}"
            return False
        finally:
            progress.visible = False
            save_button.disabled = list_column.disabled = False
            refresh_list()
            page.update()
        on_change()
        return True

    async def save_client(e):
        name, api_key = (name_field.value or "").strip(), (api_key_field.value or "").strip()
        if not name or not api_key:
            error_text.value = "Nombre y API key son obligatorios."
            page.update()
            return
        region = (region_field.value or "").strip() or "us-1"
        if await run(store.upsert, Client(name=name, api_key=api_key, region=region)):
            name_field.value = api_key_field.value = ""
            region_field.value = "us-1"
            page.update()

    save_button.on_click = save_client

    def confirm_remove(name: str):
        async def do_remove(e):
            page.pop_dialog()
            await run(store.remove, name)

        page.show_dialog(ft.AlertDialog(
            title=ft.Text("Eliminar cliente", selectable=True),
            content=ft.Text(
                f"¿Seguro que quieres eliminar '{name}'? Se borra su API key y dejará de estar disponible para "
                "todo el equipo, no solo para ti.", selectable=True,
            ),
            actions=[
                ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                ft.FilledButton("Eliminar", icon=ft.Icons.DELETE_OUTLINE, on_click=do_remove),
            ],
        ))

    def close_dialog(e):
        api_key_field.value = ""
        page.pop_dialog()

    refresh_list()
    page.show_dialog(ft.AlertDialog(
        modal=True,
        title=ft.Text("Gestionar clientes", selectable=True),
        content=ft.Container(
            width=380,
            content=ft.Column(
                spacing=7,
                tight=True,
                controls=[
                    ft.Text("Clientes (para todo el equipo)", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    list_column,
                    ft.Divider(),
                    ft.Text("Agregar / actualizar cliente", size=12, weight=ft.FontWeight.W_600, selectable=True),
                    name_field,
                    api_key_field,
                    region_field,
                    error_text,
                    ft.Row(spacing=8, controls=[save_button, progress]),
                ],
            ),
        ),
        actions=[ft.TextButton("Cerrar", on_click=close_dialog)],
    ))
