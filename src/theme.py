"""Tema visual corporativo neutro (no ligado a una marca de cliente específica)."""

import flet as ft

PRIMARY = "#2F54EB"
PRIMARY_DARK = "#1A3AAD"
ACCENT = "#0EA5A4"
SUCCESS = "#16A34A"
WARNING = "#D97706"
ERROR = "#DC2626"
INFO = "#2563EB"

SURFACE_LIGHT = "#F4F6FB"
CARD_LIGHT = "#FFFFFF"
BORDER_LIGHT = "#E4E8F1"
TEXT_LIGHT = "#1E293B"
MUTED_LIGHT = "#64748B"

SURFACE_DARK = "#0F172A"
CARD_DARK = "#1A2438"
BORDER_DARK = "#2A3552"
TEXT_DARK = "#E7ECF7"
MUTED_DARK = "#93A0B8"


def build_theme() -> ft.Theme:
    return ft.Theme(
        color_scheme_seed=PRIMARY,
        color_scheme=ft.ColorScheme(primary=PRIMARY, secondary=ACCENT),
        font_family="Segoe UI",
        use_material3=True,
    )


def build_dark_theme() -> ft.Theme:
    return ft.Theme(
        color_scheme_seed=PRIMARY,
        color_scheme=ft.ColorScheme(primary=PRIMARY, secondary=ACCENT),
        font_family="Segoe UI",
        use_material3=True,
    )


def surface(page: ft.Page) -> str:
    return SURFACE_DARK if page.theme_mode == ft.ThemeMode.DARK else SURFACE_LIGHT


def card_bg(page: ft.Page) -> str:
    return CARD_DARK if page.theme_mode == ft.ThemeMode.DARK else CARD_LIGHT


def border(page: ft.Page) -> str:
    return BORDER_DARK if page.theme_mode == ft.ThemeMode.DARK else BORDER_LIGHT


def text_color(page: ft.Page) -> str:
    return TEXT_DARK if page.theme_mode == ft.ThemeMode.DARK else TEXT_LIGHT


def muted_color(page: ft.Page) -> str:
    return MUTED_DARK if page.theme_mode == ft.ThemeMode.DARK else MUTED_LIGHT
