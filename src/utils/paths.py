"""Rutas de la aplicación, válidas tanto en desarrollo como empaquetada (PyInstaller/flet pack)."""

import sys
from pathlib import Path


def app_root() -> Path:
    """Carpeta base de la app: junto al .exe si está empaquetada, o raíz del proyecto en desarrollo."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent.parent


def is_dev_environment() -> bool:
    """True cuando se corre con `python main.py`; False en el .exe empaquetado (PyInstaller/flet pack)."""
    return not getattr(sys, "frozen", False)


def assets_dir() -> Path:
    return app_root() / "assets"


def config_dir() -> Path:
    path = app_root() / "config"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    path = app_root() / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def output_dir() -> Path:
    path = app_root() / "output"
    path.mkdir(parents=True, exist_ok=True)
    return path


def clients_file() -> Path:
    return config_dir() / "clients.json"


def auth_config_file() -> Path:
    return config_dir() / "auth_config.json"


def rules_cache_file(client_name: str) -> Path:
    safe_name = "".join(c if c.isalnum() else "_" for c in client_name)
    return cache_dir() / f"rules_{safe_name}.json"


def groups_cache_file(client_name: str) -> Path:
    safe_name = "".join(c if c.isalnum() else "_" for c in client_name)
    folder = cache_dir() / "trend"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"groups_{safe_name}.json"


def recommendations_cache_file(client_name: str) -> Path:
    safe_name = "".join(c if c.isalnum() else "_" for c in client_name)
    return cache_dir() / f"recommendations_{safe_name}.json"


def vuln_output_dir() -> Path:
    """Resultados del módulo Análisis Vuln. Management (Excel de resultado y CSV de pendientes)."""
    path = output_dir() / "vuln_management"
    path.mkdir(parents=True, exist_ok=True)
    return path


def trend_output_dir() -> Path:
    """Exportaciones del módulo Datos de Trend Micro."""
    path = output_dir() / "datos_trend"
    path.mkdir(parents=True, exist_ok=True)
    return path


# ---------------------------------------------------------------- Informe mensual

def monthly_templates_dir() -> Path:
    """Plantillas HTML de las vistas del informe mensual (viajan en assets/, junto al .exe)."""
    return assets_dir() / "informe_mensual" / "plantillas"


def monthly_cache_dir() -> Path:
    path = cache_dir() / "informe_mensual"
    path.mkdir(parents=True, exist_ok=True)
    return path


def monthly_output_dir() -> Path:
    path = output_dir() / "informe_mensual"
    path.mkdir(parents=True, exist_ok=True)
    return path


def monthly_settings_file() -> Path:
    return config_dir() / "monthly_report.json"


def kpi_history_file() -> Path:
    """Histórico local que usaba la app antes de compartirlo en SharePoint. Hoy solo se lee una
    vez, para fusionarlo al crear el compartido (ver monthly/history.py::ensure)."""
    return monthly_cache_dir() / "historial_kpis.json"
