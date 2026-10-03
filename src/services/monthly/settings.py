"""Ubicaciones del informe mensual en SharePoint y preferencias locales del módulo
(config/monthly_report.json).

El checklist y el histórico se leen y escriben siempre en SharePoint vía Microsoft Graph
(src/services/sharepoint.py), nunca en una copia local: la información debe estar centralizada.
Las rutas son relativas a la biblioteca "Documentos" del sitio Linea TrendMicro.
"""

import json
from dataclasses import asdict, dataclass

from src.services.sharepoint import TEAM_FOLDER
from src.utils.paths import monthly_settings_file

# Misma ubicación que usa el portal original (BD_CHECK_LIST_SWP en su config/.env).
CHECKLIST_PATH = f"{TEAM_FOLDER}/Checklist CWS Global.xlsx"

# Histórico de KPIs compartido por todo el equipo, junto al histórico del portal original (que
# tiene otro formato y no se modifica). Ver history.py. Vuln. Management guarda el suyo en
# HISTORY_DIR/vuln_management (src/services/vuln_history.py).
HISTORY_DIR = f"{TEAM_FOLDER}/data/historico"
HISTORY_PATH = f"{HISTORY_DIR}/historial_kpis_app.json"
LEGACY_HISTORY_PATH = f"{HISTORY_DIR}/historial_kpis.json"


@dataclass
class MonthlyReportSettings:
    # Mostrar el diálogo "Revisar datos" antes de generar las vistas que lo soportan.
    review_before_generate: bool = True

    @classmethod
    def load(cls) -> "MonthlyReportSettings":
        path = monthly_settings_file()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Las claves antiguas (checklist_path, history_path: rutas locales) se ignoran.
            return cls(review_before_generate=bool(data.get("review_before_generate", True)))
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
            return cls()

    def save(self) -> None:
        monthly_settings_file().write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
        )
