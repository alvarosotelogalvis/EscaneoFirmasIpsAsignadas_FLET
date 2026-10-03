"""Pregunta si usar los datos de Trend Micro de hoy o consultarlos de nuevo (ver
src/services/data_freshness.py). Solo se muestra cuando ya hay datos de hoy: si no los hay, se
consulta la API sin preguntar."""

import asyncio
from datetime import datetime

import flet as ft


async def ask_use_today_data(page: ft.Page, what: str, taken_at: datetime, duration: str) -> bool | None:
    """`what`: qué datos son ("las reglas IPS de Bancolombia"). Devuelve True = consultar de nuevo,
    False = usar los de hoy, None = cancelar."""
    loop = asyncio.get_running_loop()
    choice: asyncio.Future = loop.create_future()

    def choose(value: bool | None):
        page.pop_dialog()
        loop.call_soon_threadsafe(lambda: choice.done() or choice.set_result(value))

    hour = taken_at.strftime("%H:%M")
    dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text("Datos de Trend Micro", selectable=True),
        content=ft.Text(
            f"Ya hay datos de hoy de {what}, consultados a las {hour}.\n\n"
            f"¿Quieres usarlos o consultar Trend Micro de nuevo? Consultar de nuevo puede tardar {duration}.",
            selectable=True,
        ),
        actions=[
            ft.TextButton("Cancelar", on_click=lambda e: choose(None)),
            ft.OutlinedButton(f"Usar los de las {hour}", on_click=lambda e: choose(False)),
            ft.FilledButton("Consultar de nuevo", icon=ft.Icons.REFRESH, on_click=lambda e: choose(True)),
        ],
    )
    page.show_dialog(dialog)
    return await choice
