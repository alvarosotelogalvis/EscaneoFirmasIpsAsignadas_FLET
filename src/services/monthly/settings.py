"""Preferencias del módulo Informe mensual (config/monthly_report.json).

No contiene secretos, solo rutas locales de cada usuario (por eso tampoco se versiona: la ruta al
checklist cambia de una máquina a otra)."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from src.utils.paths import monthly_settings_file

# Misma ubicación que usa el portal original (BD_CHECK_LIST_SWP en su config/.env): la biblioteca
# de SharePoint "Linea TrendMicro - Key_pass" sincronizada por OneDrive en el perfil del usuario.
# Se arma desde Path.home() para que sirva a cualquier compañero que tenga esa biblioteca
# sincronizada, no solo a quien escribió la ruta original.
DEFAULT_CHECKLIST_PATH = (
    Path.home()
    / "Interlan"
    / "Linea TrendMicro - Key_pass"
    / "AlvaroSotelo"
    / "PYTHON_AutInformeMensualWSPBancolombia"
    / "Checklist CWS Global.xlsx"
)

# Histórico de KPIs compartido por todo el equipo: en la misma biblioteca de SharePoint, junto al
# histórico del portal original (que tiene otro formato y no se modifica). Ver history.py.
_HISTORY_DIR = DEFAULT_CHECKLIST_PATH.parent / "data" / "historico"
DEFAULT_HISTORY_PATH = _HISTORY_DIR / "historial_kpis_app.json"
LEGACY_HISTORY_PATH = _HISTORY_DIR / "historial_kpis.json"


@dataclass
class MonthlyReportSettings:
    # Vacío = usar DEFAULT_CHECKLIST_PATH; solo se guarda si el usuario elige otro archivo.
    checklist_path: str = ""
    # Mostrar el diálogo "Revisar datos" antes de generar las vistas que lo soportan.
    review_before_generate: bool = True
    # Vacío = usar DEFAULT_HISTORY_PATH (compartido en SharePoint).
    history_path: str = ""

    @classmethod
    def load(cls) -> "MonthlyReportSettings":
        path = monthly_settings_file()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                checklist_path=data.get("checklist_path", ""),
                review_before_generate=bool(data.get("review_before_generate", True)),
                history_path=data.get("history_path", ""),
            )
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            return cls()

    def save(self) -> None:
        monthly_settings_file().write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def effective_checklist_path(self) -> str:
        return self.checklist_path or str(DEFAULT_CHECKLIST_PATH)

    def effective_history_path(self) -> str:
        return self.history_path or str(DEFAULT_HISTORY_PATH)
