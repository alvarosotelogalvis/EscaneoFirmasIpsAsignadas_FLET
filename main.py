"""Punto de entrada de Gestor de Firmas IPS."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import flet as ft

from src.app import main

if __name__ == "__main__":
    ft.app(target=main)
