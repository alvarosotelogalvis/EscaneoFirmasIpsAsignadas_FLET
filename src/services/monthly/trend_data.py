"""Datos de Trend Micro para las vistas del informe mensual que no salen solo del checklist
(3 · Estado consola – Reglas IPS, 4 · Top 5 reglas IPS más asignadas, 9 · Top 5 reglas con más
eventos y 11 · Top 3 CVE).

El portal original los tomaba de unos JSON del día (reglas_<fecha>.json / computers_<fecha>.json)
que bajaba un proceso en segundo plano con una sola API key. Aquí se usa el cliente que el usuario
elige en el módulo (con su API key y región de "Gestionar clientes"), y los datos salen del caché
del día compartido por toda la app (src/services/trend_cache.py): **solo datos del día de
ejecución**. Si hay datos de hoy, la UI pregunta antes de generar si usarlos (`KINDS[view.trend]`)
y, si el usuario pide datos frescos, llama a `refresh`.
"""

from dataclasses import dataclass
from datetime import datetime

import requests

from src.config import Client
from src.services import trend_cache
from src.services.trendmicro_api import TrendMicroApiError

# Qué datos de Trend Micro necesita una vista (ver catalog.ReportView.trend).
RULES = "rules"  # solo el catálogo de reglas
SNAPSHOT = "snapshot"  # equipos + catálogo de reglas
KINDS = {RULES: (trend_cache.RULES,), SNAPSHOT: (trend_cache.COMPUTERS, trend_cache.RULES)}


@dataclass
class ConsoleSnapshot:
    client_name: str
    taken_at: datetime
    rules: dict  # {rule_id (str): rule}
    computers: list  # cada uno con hostName, ID e intrusionPrevention.ruleIDs

    def assigned_rule_ids(self, computer: dict) -> list[int]:
        return [int(r) for r in (computer.get("intrusionPrevention", {}) or {}).get("ruleIDs", []) or []]


def _get(client: Client, kind: str, refresh: bool = False):
    try:
        return trend_cache.get(client, kind, refresh=refresh)
    except (TrendMicroApiError, requests.RequestException) as ex:
        raise ValueError(f"No se pudieron consultar los datos de Trend Micro de '{client.name}': {ex}") from ex


def refresh(need: str, client: Client) -> None:
    """Consulta de nuevo la API para `need`, aunque haya datos de hoy (el usuario pidió datos frescos)."""
    for kind in KINDS[need]:
        _get(client, kind, refresh=True)


def get_rules_catalog(client: Client) -> dict:
    """Catálogo de reglas {rule_id: rule} de hoy de `client` (nombres, descripciones, CVE,
    severidad). Si no hay uno de hoy, lo descarga."""
    return _get(client, trend_cache.RULES)[0]


def get_snapshot(client: Client) -> ConsoleSnapshot:
    """Reglas + equipos de `client`, de hoy. Si los equipos tienen asignadas reglas que el catálogo
    no conoce (reglas publicadas después de descargarlo), lo vuelve a descargar. Levanta ValueError
    con un mensaje para el usuario si Trend Micro no responde."""
    computers, taken_at = _get(client, trend_cache.COMPUTERS)
    snapshot = ConsoleSnapshot(client.name, taken_at, {}, computers)
    rules = _get(client, trend_cache.RULES)[0]
    needed = {rid for c in computers for rid in snapshot.assigned_rule_ids(c)}
    if needed - {int(k) for k in rules}:
        rules = _get(client, trend_cache.RULES, refresh=True)[0]
    snapshot.rules = rules
    return snapshot
