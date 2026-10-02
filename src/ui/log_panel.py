"""Panel de actividad: lista de eventos con timestamp, ícono y color según severidad."""

from datetime import datetime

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

    def log(self, message: str, level: str = "info") -> None:
        icon, color = _LEVEL_STYLE.get(level, _LEVEL_STYLE["info"])
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.list_view.controls.append(
            ft.Row(
                spacing=4,
                controls=[
                    ft.Text(timestamp, size=11, color=theme.MUTED_LIGHT, font_family="Consolas", selectable=True),
                    ft.Icon(icon, size=16, color=color),
                    ft.Text(message, size=12, expand=True, selectable=True),
                ],
            )
        )
        if self.mounted:
            self.list_view.update()

    def clear(self) -> None:
        self.list_view.controls.clear()
        if self.mounted:
            self.list_view.update()
