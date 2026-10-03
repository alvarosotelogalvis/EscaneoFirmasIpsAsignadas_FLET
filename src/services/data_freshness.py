"""Regla de la app para los datos de Trend Micro (reglas, equipos, grupos/filiales): **siempre del
día de ejecución, nunca de días anteriores**. Un caché que no sea de hoy no se usa y se consulta la
API; si es de hoy, la UI pregunta si usarlo o consultar de nuevo (src/ui/fresh_data_dialog.py).
"""

from datetime import date, datetime
from pathlib import Path


def is_today(moment: datetime | None) -> bool:
    return moment is not None and moment.date() == date.today()


def file_time(path: Path) -> datetime | None:
    """Fecha de última modificación de `path`, o None si no existe."""
    return datetime.fromtimestamp(path.stat().st_mtime) if path.exists() else None


def today_file_time(path: Path) -> datetime | None:
    """Hora de `path` si se escribió hoy; None si no existe o es de un día anterior."""
    moment = file_time(path)
    return moment if is_today(moment) else None
