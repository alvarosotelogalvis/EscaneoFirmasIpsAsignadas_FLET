"""Widgets reutilizables para construir la interfaz de forma consistente."""

import flet as ft

from src import theme


def section_card(page: ft.Page, title: str, icon: str, content: ft.Control, subtitle: str | None = None) -> ft.Container:
    header_items = [
        ft.Icon(icon, color=theme.PRIMARY, size=20),
        ft.Text(title, size=16, weight=ft.FontWeight.W_600, selectable=True),
    ]
    header = ft.Row(header_items, spacing=4)

    children = [header]
    if subtitle:
        children.append(ft.Text(subtitle, size=12, color=theme.muted_color(page), selectable=True))
    children.append(content)

    return ft.Container(
        content=ft.Column(children, spacing=6),
        bgcolor=theme.card_bg(page),
        border=ft.Border.all(1, theme.border(page)),
        border_radius=14,
        padding=10,
    )


def stat_tile(label: str, value: str, icon: str, color: str) -> ft.Container:
    return ft.Container(
        content=ft.Row(
            spacing=6,
            controls=[
                ft.Container(
                    content=ft.Icon(icon, color=color, size=20),
                    bgcolor=ft.Colors.with_opacity(0.12, color),
                    border_radius=10,
                    padding=5,
                ),
                ft.Column(
                    spacing=0,
                    controls=[
                        ft.Text(value, size=18, weight=ft.FontWeight.BOLD, selectable=True),
                        ft.Text(label, size=11, color=theme.MUTED_LIGHT, selectable=True),
                    ],
                ),
            ],
        ),
        padding=6,
        border_radius=12,
        expand=True,
    )


def role_chip(is_admin: bool) -> ft.Container:
    label = "Admin" if is_admin else "Usuario"
    color = theme.PRIMARY if is_admin else theme.MUTED_LIGHT
    icon = ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED if is_admin else ft.Icons.PERSON_OUTLINE
    return ft.Container(
        content=ft.Row(
            spacing=3,
            controls=[
                ft.Icon(icon, size=14, color=color),
                ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=color, selectable=True),
            ],
        ),
        bgcolor=ft.Colors.with_opacity(0.12, color),
        border_radius=20,
        padding=ft.Padding.symmetric(horizontal=5, vertical=3),
    )


def menu_item(
    icon: str,
    label: str,
    *,
    active: bool = False,
    enabled: bool = True,
    badge: str | None = None,
    trailing_icon: str | None = None,
    on_click=None,
    indent: bool = False,
    disabled_tooltip: str = "Próximamente disponible",
) -> ft.Container:
    """Ítem de menú lateral reutilizable, tanto para el nivel superior como para submenús
    (`indent=True`). `badge` muestra una etiqueta tipo pill (p. ej. "Pronto"); `trailing_icon`
    muestra un ícono al final (p. ej. una flecha de expandir/colapsar) en su lugar."""
    color = ft.Colors.WHITE if enabled else ft.Colors.with_opacity(0.45, ft.Colors.WHITE)
    row_controls = [
        ft.Icon(icon, size=18, color=color),
        ft.Text(
            label,
            size=13,
            weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_400,
            color=color,
            selectable=True,
            expand=True,
        ),
    ]
    if badge:
        row_controls.append(
            ft.Container(
                content=ft.Text(badge, size=10, weight=ft.FontWeight.W_600, color=ft.Colors.WHITE, selectable=True),
                bgcolor=ft.Colors.with_opacity(0.25, ft.Colors.WHITE),
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
            )
        )
    if trailing_icon:
        row_controls.append(ft.Icon(trailing_icon, size=16, color=color))
    return ft.Container(
        content=ft.Row(spacing=5, controls=row_controls),
        padding=ft.Padding.only(left=22 if indent else 7, right=7, top=6, bottom=6),
        border_radius=10,
        bgcolor=ft.Colors.with_opacity(0.20, ft.Colors.WHITE) if active else None,
        tooltip=None if enabled else disabled_tooltip,
        on_click=on_click if (enabled and on_click) else None,
        ink=bool(enabled and on_click),
    )


def side_menu(items: list[ft.Control]) -> ft.Container:
    """Contenedor lateral (azul corporativo) que envuelve los ítems de menú ya construidos
    (ver `menu_item`), armados por quien conoce el estado de la app (rol, vista activa, etc.)."""
    return ft.Container(
        bgcolor=theme.PRIMARY,
        border_radius=14,
        padding=7,
        content=ft.Column(spacing=3, controls=items),
    )


def step_badge(number: int, active: bool) -> ft.Container:
    return ft.Container(
        content=ft.Text(str(number), size=13, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE, selectable=True),
        width=26,
        height=26,
        border_radius=13,
        bgcolor=theme.PRIMARY if active else theme.MUTED_LIGHT,
        alignment=ft.alignment.Alignment.CENTER,
    )
