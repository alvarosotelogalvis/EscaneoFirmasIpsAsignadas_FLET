"""Panel de actividad: lista de eventos con timestamp, ícono y color según severidad."""

import os
from datetime import datetime
from pathlib import Path

import flet as ft

from src import theme

_LEVEL_STYLE = {
    "info": (ft.Icons.INFO_OUTLINE, theme.INFO),
    "success": (ft.Icons.CHECK_CIRCLE_OUTLINE, theme.SUCCESS),
    "warning": (ft.Icons.WARNING_AMBER_OUTLINED, theme.WARNING),
    "error": (ft.Icons.ERROR_OUTLINE, theme.ERROR),
}


class LogPanel:
    def __init__(self):
        # Ocupa todo el alto que le dé su contenedor (la tarjeta de Actividad fija su alto en app.py).
        self.list_view = ft.ListView(spacing=2, auto_scroll=True, expand=True)
        self.mounted = False

    @property
    def control(self) -> ft.Control:
        return self.list_view

    def open_path(self, path: Path) -> None:
        """Abre un archivo o carpeta con su programa de Windows; si no se puede, lo dice en el panel."""
        try:
            os.startfile(path)
        except OSError as ex:
            self.log(f"No se pudo abrir {path}: {ex.strerror or ex}", "error")

    def _file_links(self, path: Path) -> ft.Control:
        style = ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=4), text_style=ft.TextStyle(size=12))
        return ft.Column(
            spacing=0,
            controls=[
                ft.Text(str(path), size=11, color=theme.MUTED_LIGHT, selectable=True),
                ft.Row(
                    spacing=4,
                    controls=[
                        ft.TextButton("Abrir archivo", height=26, style=style, on_click=lambda e: self.open_path(path)),
                        ft.TextButton("Abrir carpeta", height=26, style=style, on_click=lambda e: self.open_path(path.parent)),
                    ],
                ),
            ],
        )

    def log(self, message: str, level: str = "info", file: Path | None = None) -> None:
        """Agrega un evento. Con `file` (un archivo recién generado) muestra debajo su ruta completa
        y los enlaces para abrirlo o abrir su carpeta."""
        icon, color = _LEVEL_STYLE.get(level, _LEVEL_STYLE["info"])
        timestamp = datetime.now().strftime("%H:%M:%S")
        text = ft.Text(message, size=12, expand=file is None, selectable=True)
        if file is not None:
            text = ft.Column(spacing=0, expand=True, controls=[text, self._file_links(file)])
        self.list_view.controls.append(
            ft.Row(
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER if file is None else ft.CrossAxisAlignment.START,
                controls=[
                    ft.Text(timestamp, size=11, color=theme.MUTED_LIGHT, font_family="Consolas", selectable=True),
                    ft.Icon(icon, size=16, color=color),
                    text,
                ],
            )
        )
        if self.mounted:
            self.list_view.update()

    def clear(self) -> None:
        self.list_view.controls.clear()
        if self.mounted:
            self.list_view.update()
