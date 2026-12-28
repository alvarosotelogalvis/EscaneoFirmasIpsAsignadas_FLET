"""Caché del día de lo que se consulta a Trend Micro, por cliente: equipos, reglas IPS y grupos.

Lo usan Vuln. Management, el informe mensual y "Datos de Trend Micro". Regla de la app
(src/services/data_freshness.py): **solo datos del día de ejecución**. Lo que no sea de hoy no se
usa y se consulta la API; si hay datos de hoy, la UI pregunta antes si usarlos o consultar de
nuevo (`src/ui/fresh_data_dialog.py::choose_trend_refresh`) y llama a `get(..., refresh=...)`.

En disco (cache/ de cada máquina, no es información compartida) y en memoria para no releer
archivos grandes:
- reglas: cache/rules_<cliente>.json, el mismo caché del paso 1 del Gestor de Firmas ({ID: regla});
- equipos: cache/trend/computers_<cliente>.json (lista, con computerStatus e intrusionPrevention);
- grupos: cache/trend/groups_<cliente>.json (lista completa), el mismo del Gestor de Firmas.
La hora de los datos es la de modificación del archivo.
"""

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

from src.config import Client
from src.services.data_freshness import is_today, today_file_time
from src.services.trendmicro_api import TrendMicroClient
from src.utils.paths import cache_dir, groups_cache_file, rules_cache_file

COMPUTERS = "computers"
RULES = "rules"
GROUPS = "groups"
LABELS = {COMPUTERS: "los equipos", RULES: "las reglas IPS", GROUPS: "los grupos/filiales"}

# Módulos que se piden de cada equipo: estado del agente e Intrusion Prevention.
COMPUTER_EXPAND = ("computerStatus", "intrusionPrevention")

_lock = threading.Lock()
_memory: dict[tuple[str, str], tuple[datetime, object]] = {}


def _safe(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name).strip("_") or "cliente"


def _path(client_name: str, kind: str) -> Path:
    if kind == RULES:
        return rules_cache_file(client_name)
    if kind == GROUPS:
        return groups_cache_file(client_name)
    folder = cache_dir() / "trend"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{kind}_{_safe(client_name)}.json"


def today_time(client_name: str, kind: str) -> datetime | None:
    """Hora de los datos de hoy de `kind`, o None si no hay de hoy (habrá que consultar la API).
    El archivo puede ser más nuevo que la memoria: el paso 1 del Gestor de Firmas también escribe
    el de reglas."""
    cached = _memory.get((client_name, kind))
    disk = today_file_time(_path(client_name, kind))
    memory = cached[0] if cached and is_today(cached[0]) else None
    return max((t for t in (memory, disk) if t), default=None)


def _download(client: Client, kind: str, on_progress=None, should_cancel=None):
    api = TrendMicroClient(client.api_key, client.region)
    if kind == COMPUTERS:
        return api.fetch_computers_ips(on_progress, should_cancel, expand=COMPUTER_EXPAND)
    if kind == RULES:
        rules = api.fetch_intrusion_prevention_rules(on_progress, should_cancel)
        return {str(k): v for k, v in rules.items()}
    return api.fetch_computer_groups()


def get(client: Client, kind: str, *, refresh: bool = False, on_progress=None, should_cancel=None):
    """(datos, hora) de `kind` para `client`: los de hoy (memoria o disco) salvo `refresh`; si no
    hay de hoy o se pide `refresh`, los consulta a la API y los guarda. Levanta los errores de la
    API (TrendMicroApiError, requests.RequestException, OperationCancelled)."""
    key = (client.name, kind)
    with _lock:
        if not refresh:
            cached = _memory.get(key)
            path = _path(client.name, kind)
            disk = today_file_time(path)
            if cached and is_today(cached[0]) and (disk is None or disk <= cached[0]):
                return cached[1], cached[0]
            if disk:
                data = json.loads(path.read_text(encoding="utf-8"))
                _memory[key] = (disk, data)
                return data, disk
    # La descarga va fuera del candado: puede tardar minutos y no debe bloquear otras consultas.
    data = _download(client, kind, on_progress, should_cancel)
    with _lock:
        _path(client.name, kind).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        moment = datetime.now()
        _memory[key] = (moment, data)
    return data, moment


def add_assigned_rules(client_name: str, assigned: dict[int, set[int]]) -> None:
    """Refleja en los equipos de hoy en caché las reglas que la app acaba de asignar
    ({computer_id: {rule_id, ...}}), para que una verificación con esos datos no las muestre como
    no asignadas. Conserva la hora de la consulta original."""
    if not assigned:
        return
    key = (client_name, COMPUTERS)
    path = _path(client_name, COMPUTERS)
    with _lock:
        disk = today_file_time(path)
        cached = _memory.get(key)
        if cached and is_today(cached[0]) and (disk is None or disk <= cached[0]):
            moment, computers = cached
        elif disk:
            moment, computers = disk, json.loads(path.read_text(encoding="utf-8"))
        else:
            return  # no hay equipos de hoy: la próxima consulta ya los traerá actualizados
        for computer in computers:
            new_rules = assigned.get(computer.get("ID"))
            if new_rules:
                module = computer.setdefault("intrusionPrevention", {})
                module["ruleIDs"] = sorted(set(module.get("ruleIDs") or []) | new_rules)
        path.write_text(json.dumps(computers, ensure_ascii=False), encoding="utf-8")
        stamp = moment.timestamp()
        os.utime(path, (stamp, stamp))
        _memory[key] = (moment, computers)
