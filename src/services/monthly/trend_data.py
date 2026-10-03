"""Datos de Trend Micro para las vistas del informe mensual que no salen del checklist (4 · Top 5
reglas IPS más asignadas y 3 · Estado consola – Reglas IPS).

El portal original los tomaba de unos JSON del día (reglas_<fecha>.json / computers_<fecha>.json)
que bajaba un proceso en segundo plano con una sola API key. Aquí se usa el cliente
`REPORT_CLIENT` configurado en "Gestionar clientes" (su consola incluye todas las filiales):
- reglas: el caché del paso 1 del Gestor de Firmas (cache/rules_<cliente>.json), descargándolo si
  no existe, si tiene más de un día o si le faltan reglas que los equipos tienen asignadas;
- equipos: `fetch_computers_ips` (paginado, solo Intrusion Prevention).

Es una foto del momento, no del periodo. Se guarda en memoria `SNAPSHOT_TTL_SECONDS` para que
generar las dos vistas seguidas no descargue los equipos dos veces.
"""

import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime

import requests

from src.config import ClientStore
from src.services.trendmicro_api import TrendMicroApiError, TrendMicroClient
from src.services.vuln_assigner import download_rules
from src.utils.paths import rules_cache_file

REPORT_CLIENT = "Bancolombia"
SNAPSHOT_TTL_SECONDS = 15 * 60
# La vista de Reglas IPS informa el total del catálogo, que crece cuando Trend Micro publica
# reglas: un caché de más de un día se vuelve a descargar.
RULES_CACHE_MAX_AGE_SECONDS = 24 * 60 * 60


@dataclass
class ConsoleSnapshot:
    client_name: str
    taken_at: datetime
    rules: dict  # {rule_id (str): rule}
    computers: list  # cada uno con hostName, ID e intrusionPrevention.ruleIDs

    def assigned_rule_ids(self, computer: dict) -> list[int]:
        return [int(r) for r in (computer.get("intrusionPrevention", {}) or {}).get("ruleIDs", []) or []]


_lock = threading.Lock()
_cached: tuple[float, ConsoleSnapshot] | None = None


def _load_rules(api: TrendMicroClient, client_name: str, needed_ids: set[int]) -> dict:
    path = rules_cache_file(client_name)
    if path.exists() and time.time() - path.stat().st_mtime < RULES_CACHE_MAX_AGE_SECONDS:
        rules = json.loads(path.read_text(encoding="utf-8"))
        if not needed_ids - {int(k) for k in rules}:
            return rules
    # Sin caché, caché viejo, o los equipos tienen reglas más nuevas que el caché: se actualiza.
    return download_rules(api, client_name)


def _report_client():
    client = ClientStore.load().get(REPORT_CLIENT)
    if client is None:
        raise ValueError(
            f"Esta vista consulta Trend Micro con el cliente '{REPORT_CLIENT}', que no está configurado. "
            "Agrégalo en Configuración → Gestionar clientes."
        )
    return client


def get_rules_catalog() -> dict:
    """Solo el catálogo de reglas {rule_id: rule} (para nombres y descripciones), sin descargar
    equipos: el caché si existe, aunque sea viejo (las descripciones no cambian), o se descarga."""
    with _lock:
        if _cached:
            return _cached[1].rules
        client = _report_client()
        path = rules_cache_file(client.name)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        try:
            return download_rules(TrendMicroClient(client.api_key, client.region), client.name)
        except (TrendMicroApiError, requests.RequestException) as ex:
            raise ValueError(f"No se pudo descargar el catálogo de reglas de '{client.name}': {ex}") from ex


def get_snapshot() -> ConsoleSnapshot:
    """Reglas + equipos de `REPORT_CLIENT`. Levanta ValueError con un mensaje para el usuario si
    el cliente no está configurado o Trend Micro no responde."""
    global _cached
    with _lock:
        if _cached and time.monotonic() - _cached[0] < SNAPSHOT_TTL_SECONDS:
            return _cached[1]

        client = _report_client()
        api = TrendMicroClient(client.api_key, client.region)
        try:
            computers = api.fetch_computers_ips()
            snapshot = ConsoleSnapshot(client.name, datetime.now(), {}, computers)
            needed = {rid for c in computers for rid in snapshot.assigned_rule_ids(c)}
            snapshot.rules = _load_rules(api, client.name, needed)
        except (TrendMicroApiError, requests.RequestException) as ex:
            raise ValueError(f"No se pudieron consultar los datos de Trend Micro de '{client.name}': {ex}") from ex

        _cached = (time.monotonic(), snapshot)
        return snapshot
