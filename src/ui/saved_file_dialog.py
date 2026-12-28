"""Aviso "se guardó el archivo": ruta completa y botones para abrirlo o abrir su carpeta."""

from pathlib import Path

import flet as ft

from src import theme
from src.ui.log_panel import LogPanel


def show_saved_file_dialog(page: ft.Page, log_panel: LogPanel, title: str, detail: str, path: Path) -> None:
    def open_and_close(target: Path):
        page.pop_dialog()
        log_panel.open_path(target)

    page.show_dialog(ft.AlertDialog(
        title=ft.Text(title, selectable=True),
        content=ft.Column(
            tight=True, spacing=6, width=560,
            controls=[
                ft.Text(detail, size=13, selectable=True),
                ft.Text("Se guardó en:", size=12, color=theme.MUTED_LIGHT, selectable=True),
                ft.Text(str(path), size=12, selectable=True),
            ],
        ),
        actions=[
            ft.TextButton("Cerrar", on_click=lambda e: page.pop_dialog()),
            ft.TextButton("Abrir carpeta", on_click=lambda e: open_and_close(path.parent)),
            ft.FilledButton("Abrir archivo", on_click=lambda e: open_and_close(path)),
        ],
    ))
