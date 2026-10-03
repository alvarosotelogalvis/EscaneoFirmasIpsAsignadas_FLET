"""Plantillas HTML del informe mensual: lectura desde assets/ y escritura de la vista ya rellena.

Las plantillas se copiaron sin cambios desde la carpeta Plantillas/ del portal original. Cada vista
las lee como texto, les inyecta sus datos y el resultado se guarda en output/informe_mensual/ para
abrirlo en el navegador predeterminado (algunas cargan Chart.js desde un CDN, así que necesitan
internet para dibujar la gráfica).
"""

import os
from datetime import date, datetime
from pathlib import Path

from src.utils.paths import monthly_output_dir, monthly_templates_dir


def read_template(name: str) -> str:
    path = monthly_templates_dir() / name
    if not path.exists():
        raise FileNotFoundError(
            f"No se encontró la plantilla '{name}' en {monthly_templates_dir()}. "
            "Verifica que la carpeta assets/ esté junto a la aplicación."
        )
    return path.read_text(encoding="utf-8")


def save_view(html: str, view_key: str, start: date, end: date, client: str) -> Path:
    """Guarda la vista generada como <cliente>_<vista>_<inicio>_a_<fin>_<HH-MM-SS>.html en output/informe_mensual/."""
    stamp = datetime.now().strftime("%H-%M-%S")
    safe_client = "".join(c if c.isalnum() else "_" for c in client)
    path = monthly_output_dir() / f"{safe_client}_{view_key}_{start.isoformat()}_a_{end.isoformat()}_{stamp}.html"
    path.write_text(html, encoding="utf-8")
    return path


def open_in_browser(path: Path) -> None:
    os.startfile(path)
