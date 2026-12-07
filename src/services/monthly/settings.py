"""Ubicaciones del informe mensual en SharePoint y preferencias locales del módulo
(config/monthly_report.json).

El histórico se lee y escribe siempre en SharePoint vía Microsoft Graph (src/services/sharepoint.py),
nunca en una copia local: la información compartida debe estar centralizada. Las rutas son relativas
a la biblioteca "Documentos" del sitio Linea TrendMicro.

El checklist, en cambio, es un Excel local que cada usuario elige por cliente (decisión del usuario);
aquí solo se recuerda el último archivo elegido para cada cliente.
"""

import json
from dataclasses import asdict, dataclass, field

from src.services.sharepoint import TEAM_FOLDER
from src.utils.paths import monthly_settings_file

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
    # Último checklist elegido por cliente: {nombre del cliente en minúsculas: ruta del Excel}.
    checklist_files: dict = field(default_factory=dict)

    def checklist_for(self, client: str) -> str | None:
        return self.checklist_files.get(client.casefold())

    def remember_checklist(self, client: str, path: str) -> None:
        self.checklist_files[client.casefold()] = path
        self.save()

    @classmethod
    def load(cls) -> "MonthlyReportSettings":
        path = monthly_settings_file()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Las claves antiguas (checklist_path, history_path: rutas locales) se ignoran.
            files = data.get("checklist_files")
            return cls(
                review_before_generate=bool(data.get("review_before_generate", True)),
                checklist_files={str(k): str(v) for k, v in files.items()} if isinstance(files, dict) else {},
            )
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, OSError):
            return cls()

    def save(self) -> None:
        monthly_settings_file().write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8"
        )
