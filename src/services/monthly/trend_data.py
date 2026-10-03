"""Datos de Trend Micro para las vistas del informe mensual que no salen solo del checklist
(3 · Estado consola – Reglas IPS, 4 · Top 5 reglas IPS más asignadas, 9 · Top 5 reglas con más
eventos y 11 · Top 3 CVE).

El portal original los tomaba de unos JSON del día (reglas_<fecha>.json / computers_<fecha>.json)
que bajaba un proceso en segundo plano con una sola API key. Aquí se usa el cliente que el usuario
elige en el módulo (con su API key y región de "Gestionar clientes"):
- reglas: el caché del paso 1 del Gestor de Firmas (cache/rules_<cliente>.json);
- equipos: `fetch_computers_ips` (paginado, solo Intrusion Prevention), solo en memoria.

**Siempre datos del día de ejecución, nunca de días anteriores** (src/services/data_freshness.py).
Un caché (en disco o en memoria) que no sea de hoy no se usa: se consulta la API. Si hay datos de
hoy, la UI pregunta antes de generar si usarlos o consultar de nuevo (`today_data_time` +
`refresh`); los getters, por su cuenta, solo garantizan que lo que devuelven es de hoy.
"""

import json
import threading
from dataclasses import dataclass
from datetime import datetime

import requests

from src.config import Client
from src.services.data_freshness import is_today, today_file_time
from src.services.trendmicro_api import TrendMicroApiError, TrendMicroClient
from src.services.vuln_assigner import download_rules
from src.utils.paths import rules_cache_file

# Qué datos de Trend Micro necesita una vista (ver catalog.ReportView.trend).
RULES = "rules"  # solo el catálogo de reglas
SNAPSHOT = "snapshot"  # equipos + catálogo de reglas


@dataclass
class ConsoleSnapshot:
    client_name: str
    taken_at: datetime
    rules: dict  # {rule_id (str): rule}
    computers: list  # cada uno con hostName, ID e intrusionPrevention.ruleIDs

    def assigned_rule_ids(self, computer: dict) -> list[int]:
        return [int(r) for r in (computer.get("intrusionPrevention", {}) or {}).get("ruleIDs", []) or []]


_lock = threading.Lock()
# En memoria, por nombre de cliente.
_rules: dict[str, tuple[datetime, dict]] = {}  # catálogo y cuándo se obtuvo
_snapshots: dict[str, ConsoleSnapshot] = {}


def _api(client: Client) -> TrendMicroClient:
    return TrendMicroClient(client.api_key, client.region)


def _api_error(client: Client, ex: Exception) -> ValueError:
    return ValueError(f"No se pudieron consultar los datos de Trend Micro de '{client.name}': {ex}")


def _today_rules(client: Client) -> tuple[datetime, dict] | None:
    """El catálogo de hoy si lo hay: el de memoria o, si no, el caché en disco."""
    cached = _rules.get(client.name)
    if cached and is_today(cached[0]):
        return cached
    disk_time = today_file_time(rules_cache_file(client.name))
    if disk_time:
        _rules[client.name] = (disk_time, json.loads(rules_cache_file(client.name).read_text(encoding="utf-8")))
        return _rules[client.name]
    return None


def _download_rules(api: TrendMicroClient, client: Client) -> dict:
    rules = download_rules(api, client.name)
    _rules[client.name] = (datetime.now(), rules)
    return rules


def _fetch_snapshot(client: Client, fresh_rules: bool) -> ConsoleSnapshot:
    """Equipos desde la API y reglas de hoy (o descargadas, si `fresh_rules`, si no hay de hoy o si
    los equipos tienen asignadas reglas que el catálogo no conoce)."""
    api = _api(client)
    try:
        computers = api.fetch_computers_ips()
        snapshot = ConsoleSnapshot(client.name, datetime.now(), {}, computers)
        needed = {rid for c in computers for rid in snapshot.assigned_rule_ids(c)}
        today = None if fresh_rules else _today_rules(client)
        if today and not needed - {int(k) for k in today[1]}:
            snapshot.rules = today[1]
        else:
            snapshot.rules = _download_rules(api, client)
    except (TrendMicroApiError, requests.RequestException) as ex:
        raise _api_error(client, ex) from ex
    _snapshots[client.name] = snapshot
    return snapshot


def today_data_time(need: str, client: Client) -> datetime | None:
    """Hora de los datos de hoy de `client` que ya hay para `need` (RULES o SNAPSHOT), o None si no
    hay y habrá que consultar la API de todas formas. La UI la usa para preguntar si reutilizarlos."""
    with _lock:
        if need == SNAPSHOT:
            snapshot = _snapshots.get(client.name)
            return snapshot.taken_at if snapshot and is_today(snapshot.taken_at) else None
        today = _today_rules(client)
        return today[0] if today else None


def refresh(need: str, client: Client) -> None:
    """Consulta de nuevo la API para `need`, aunque haya datos de hoy (el usuario pidió datos frescos)."""
    with _lock:
        if need == SNAPSHOT:
            _fetch_snapshot(client, fresh_rules=True)
            return
        try:
            _download_rules(_api(client), client)
        except (TrendMicroApiError, requests.RequestException) as ex:
            raise _api_error(client, ex) from ex


def get_rules_catalog(client: Client) -> dict:
    """Catálogo de reglas {rule_id: rule} de hoy de `client` (nombres, descripciones, CVE,
    severidad), sin descargar equipos. Si no hay uno de hoy, lo descarga."""
    with _lock:
        today = _today_rules(client)
        if today:
            return today[1]
        try:
            return _download_rules(_api(client), client)
        except (TrendMicroApiError, requests.RequestException) as ex:
            raise ValueError(f"No se pudo descargar el catálogo de reglas de '{client.name}': {ex}") from ex


def get_snapshot(client: Client) -> ConsoleSnapshot:
    """Reglas + equipos de `client`, de hoy. Levanta ValueError con un mensaje para el usuario si
    Trend Micro no responde."""
    with _lock:
        snapshot = _snapshots.get(client.name)
        if snapshot and is_today(snapshot.taken_at):
            return snapshot
        return _fetch_snapshot(client, fresh_rules=False)
