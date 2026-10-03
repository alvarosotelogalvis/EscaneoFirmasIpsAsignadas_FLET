"""Asignación y verificación de reglas IPS a partir del CSV del módulo Análisis Vuln. Management.

Flujo (lo orquesta src/ui/vuln_management_view.py):
1. `load_or_download_rules`: catálogo de reglas del cliente, desde cache/rules_<cliente>.json solo
   si es de hoy (ver src/services/data_freshness.py) y el usuario eligió usarlo; si no, se descarga.
   También se descarga si el CSV trae identifiers que el caché no conoce (suelen ser reglas
   publicadas después de la última actualización).
2. `resolve`: cruza cada fila con el catálogo (identifier -> ID interno) y con los equipos
   descargados en ese momento (hostname, sin distinguir mayúsculas), y marca qué ya está asignado.
   Es todo lo que necesita la verificación; no cambia nada en la consola.
3. `assign`: envía las reglas pendientes, un equipo a la vez y en lotes de ASSIGN_BATCH_SIZE.

No se guarda progreso: si una asignación se corta, se vuelve a procesar el mismo CSV y lo que ya
alcanzó a asignarse sale como "Ya asignada" (la API solo agrega reglas, repetir no duplica nada).
"""

import json
from dataclasses import dataclass, field

from src.services.data_freshness import file_time, today_file_time

from src.services.trendmicro_api import (
    ASSIGN_BATCH_SIZE,
    OperationCancelled,
    TrendMicroAuthError,
    TrendMicroClient,
    TrendMicroConnectionError,
    TrendMicroHttpError,
)
from src.services.vuln_csv_loader import VulnRow
from src.utils.paths import rules_cache_file

# Estados de cada fila del CSV.
PENDING = "Pendiente"  # interno: falta asignar (en la verificación se reporta como NOT_ASSIGNED)
ALREADY_ASSIGNED = "Ya asignada"
ASSIGNED = "Asignada"
NOT_ASSIGNED = "No asignada"
COMPUTER_NOT_FOUND = "Equipo no encontrado"
DUPLICATE_HOSTNAME = "Hostname duplicado en la consola"
RULE_NOT_FOUND = "Regla no encontrada"
ERROR = "Error"
NOT_PROCESSED = "No procesada"

# Estados que vale la pena reintentar con el mismo dato (van al CSV de pendientes).
RETRYABLE_STATUSES = {ERROR, NOT_PROCESSED, NOT_ASSIGNED}

# Tras cuántos equipos seguidos sin conexión (ya agotados sus reintentos) se detiene todo.
MAX_CONSECUTIVE_CONNECTION_FAILURES = 3


@dataclass
class RowResult:
    row: VulnRow
    status: str
    detail: str = ""
    computer_id: int | None = None
    rule_id: int | None = None  # ID interno de la regla
    rule_name: str = ""


@dataclass
class Plan:
    results: list[RowResult]
    # {computer_id: [rule_id, ...]} sin repetidos, en el orden del CSV.
    pending: dict[int, list[int]] = field(default_factory=dict)
    hostnames: dict[int, str] = field(default_factory=dict)
    # Lo que no existe en la consola, sin repetidos y con la grafía del CSV (para avisar al usuario).
    missing_hostnames: list[str] = field(default_factory=list)
    duplicated_hostnames: list[str] = field(default_factory=list)
    missing_rules: list[str] = field(default_factory=list)

    @property
    def has_missing(self) -> bool:
        return bool(self.missing_hostnames or self.duplicated_hostnames or self.missing_rules)

    @property
    def pending_rules_count(self) -> int:
        return sum(len(rules) for rules in self.pending.values())


@dataclass
class AssignOutcome:
    processed_computers: int = 0
    cancelled: bool = False
    aborted_reason: str = ""


# ---------------------------------------------------------------- catálogo de reglas

def _identifier_index(rules: dict) -> dict[str, dict]:
    return {str(rule.get("identifier", "")).strip(): rule for rule in rules.values() if rule.get("identifier")}


def download_rules(api: TrendMicroClient, client_name: str, on_progress=None, should_cancel=None) -> dict:
    """Descarga el catálogo de reglas IPS, lo guarda en cache/rules_<cliente>.json (el mismo caché
    del paso 1 del Gestor de Firmas) y lo devuelve como {rule_id (str): rule}."""
    rules = api.fetch_intrusion_prevention_rules(on_progress, should_cancel)
    rules_cache_file(client_name).write_text(json.dumps(rules, indent=2, ensure_ascii=False), encoding="utf-8")
    return {str(k): v for k, v in rules.items()}


def load_or_download_rules(
    api: TrendMicroClient, client_name: str, identifiers: set[str], on_status, on_progress=None, should_cancel=None,
    force: bool = False,
) -> dict:
    """Devuelve el catálogo {rule_id: rule}. `on_status(msg)` informa por qué se está descargando.
    Solo usa el caché si es de hoy y no se pidió `force` (datos frescos)."""
    path = rules_cache_file(client_name)
    if force:
        on_status(f"Descargando las reglas IPS de {client_name}, espera por favor...")
        return download_rules(api, client_name, on_progress, should_cancel)
    if not path.exists():
        on_status(f"No hay reglas IPS en caché para {client_name}. Descargándolas, espera por favor...")
        return download_rules(api, client_name, on_progress, should_cancel)
    if not today_file_time(path):
        on_status(
            f"Las reglas IPS en caché de {client_name} son del {file_time(path):%d/%m/%Y}, no de hoy. "
            "Descargándolas, espera por favor..."
        )
        return download_rules(api, client_name, on_progress, should_cancel)

    rules = json.loads(path.read_text(encoding="utf-8"))
    missing = identifiers - set(_identifier_index(rules))
    if missing:
        on_status(
            f"{len(missing)} regla(s) del archivo no están en el caché de {client_name} (pueden ser reglas "
            "nuevas). Actualizando reglas IPS, espera por favor..."
        )
        return download_rules(api, client_name, on_progress, should_cancel)
    return rules


# ---------------------------------------------------------------- cruce

def _cve_warning(row: VulnRow, rule: dict) -> str:
    cves = {str(c).strip().upper() for c in rule.get("CVE", []) or []}
    vuln = row.vulnerability.strip().upper()
    if vuln.startswith("CVE-") and cves and vuln not in cves:
        return f"Advertencia: la regla no menciona {row.vulnerability} (cubre {', '.join(sorted(cves))})."
    return ""


def resolve(rows: list[VulnRow], rules: dict, computers: list) -> Plan:
    by_identifier = _identifier_index(rules)
    by_hostname: dict[str, list[dict]] = {}
    for computer in computers:
        by_hostname.setdefault(str(computer.get("hostName", "")).strip().casefold(), []).append(computer)

    plan = Plan(results=[])
    # Existencia de equipos y reglas por separado: una fila con la regla inexistente igual debe
    # avisar si su equipo tampoco existe.
    seen_hosts: set[str] = set()
    seen_rules: set[str] = set()
    for row in rows:
        host_key = row.hostname.casefold()
        if host_key not in seen_hosts:
            seen_hosts.add(host_key)
            host_matches = len(by_hostname.get(host_key, []))
            if host_matches == 0:
                plan.missing_hostnames.append(row.hostname)
            elif host_matches > 1:
                plan.duplicated_hostnames.append(row.hostname)
        if row.rule_identifier not in seen_rules:
            seen_rules.add(row.rule_identifier)
            if row.rule_identifier not in by_identifier:
                plan.missing_rules.append(row.rule_identifier)

    for row in rows:
        rule = by_identifier.get(row.rule_identifier)
        if rule is None:
            detail = f"No existe una regla con identifier {row.rule_identifier}."
            if not by_hostname.get(row.hostname.casefold()):
                detail += " El equipo tampoco existe en la consola."
            plan.results.append(RowResult(row, RULE_NOT_FOUND, detail))
            continue
        rule_id = int(rule["ID"])
        rule_name = rule.get("name", "")
        warning = _cve_warning(row, rule)

        matches = by_hostname.get(row.hostname.casefold(), [])
        if not matches:
            plan.results.append(RowResult(row, COMPUTER_NOT_FOUND, warning, rule_id=rule_id, rule_name=rule_name))
            continue
        if len(matches) > 1:
            ids = ", ".join(str(c.get("ID")) for c in matches)
            plan.results.append(RowResult(
                row, DUPLICATE_HOSTNAME, f"Hay {len(matches)} equipos con ese hostname (IDs {ids}); no se asigna.",
                rule_id=rule_id, rule_name=rule_name,
            ))
            continue

        computer = matches[0]
        computer_id = int(computer["ID"])
        assigned = {int(r) for r in (computer.get("intrusionPrevention", {}) or {}).get("ruleIDs", []) or []}
        status = ALREADY_ASSIGNED if rule_id in assigned else PENDING
        plan.results.append(RowResult(row, status, warning, computer_id, rule_id, rule_name))
        if status == PENDING:
            pending = plan.pending.setdefault(computer_id, [])
            if rule_id not in pending:
                pending.append(rule_id)
            plan.hostnames[computer_id] = computer.get("hostName", row.hostname)
    return plan


def mark_for_verification(plan: Plan) -> None:
    """En la verificación lo que falta asignar se reporta como "No asignada"."""
    for result in plan.results:
        if result.status == PENDING:
            result.status = NOT_ASSIGNED
        elif result.status == ALREADY_ASSIGNED:
            result.status = ASSIGNED


# ---------------------------------------------------------------- asignación

def _send_batch(api, computer_id, batch, outcomes, should_cancel) -> None:
    """Envía un lote; si la API lo rechaza por tamaño, lo parte a la mitad hasta lotes de 1."""
    try:
        response_ids = api.add_ips_rules_to_computer(computer_id, batch, should_cancel)
    except TrendMicroHttpError as ex:
        if isinstance(ex, TrendMicroAuthError):
            raise
        if ex.status_code in (400, 413) and len(batch) > 1:
            middle = len(batch) // 2
            _send_batch(api, computer_id, batch[:middle], outcomes, should_cancel)
            _send_batch(api, computer_id, batch[middle:], outcomes, should_cancel)
            return
        for rule_id in batch:
            outcomes[rule_id] = (ERROR, str(ex))
        return
    if response_ids is None:
        # HTTP 200 sin lista de reglas en la respuesta: se da por asignada; la verificación lo confirma.
        for rule_id in batch:
            outcomes[rule_id] = (ASSIGNED, "La API aceptó la petición sin devolver la lista de reglas; confírmalo con Verificar.")
        return
    confirmed = {int(r) for r in response_ids}
    for rule_id in batch:
        if rule_id in confirmed:
            outcomes[rule_id] = (ASSIGNED, "")
        else:
            outcomes[rule_id] = (ERROR, "La API respondió bien pero no confirmó la regla en el equipo.")


def assign(api: TrendMicroClient, plan: Plan, on_progress=None, should_cancel=None) -> AssignOutcome:
    """Asigna lo pendiente del plan y deja el estado final en cada fila de `plan.results`.

    `on_progress(done, total, assigned_rules, error_rules)` se llama tras cada equipo.
    """
    outcome = AssignOutcome()
    outcomes: dict[tuple[int, int], tuple[str, str]] = {}
    total = len(plan.pending)
    assigned_rules = error_rules = 0
    consecutive_connection_failures = 0

    for computer_id, rule_ids in plan.pending.items():
        if should_cancel and should_cancel():
            outcome.cancelled = True
            break
        per_rule: dict[int, tuple[str, str]] = {}
        connection_failed = False
        try:
            for start in range(0, len(rule_ids), ASSIGN_BATCH_SIZE):
                batch = rule_ids[start:start + ASSIGN_BATCH_SIZE]
                try:
                    _send_batch(api, computer_id, batch, per_rule, should_cancel)
                except TrendMicroConnectionError as ex:
                    connection_failed = True
                    for rule_id in rule_ids[start:]:
                        # Si el lote se había partido, la primera mitad pudo quedar asignada.
                        per_rule.setdefault(rule_id, (ERROR, str(ex)))
                    break
        except OperationCancelled:
            outcome.cancelled = True
        except TrendMicroAuthError as ex:
            outcome.aborted_reason = (
                f"La API key de este cliente no es válida o no tiene permiso para asignar reglas ({ex})."
            )

        for rule_id, value in per_rule.items():
            outcomes[(computer_id, rule_id)] = value
        if outcome.cancelled or outcome.aborted_reason:
            break  # las reglas de este equipo que no alcanzaron a enviarse quedan "No procesada"

        outcome.processed_computers += 1
        assigned_rules += sum(1 for status, _ in per_rule.values() if status == ASSIGNED)
        error_rules += sum(1 for status, _ in per_rule.values() if status == ERROR)
        if on_progress:
            on_progress(outcome.processed_computers, total, assigned_rules, error_rules)

        consecutive_connection_failures = consecutive_connection_failures + 1 if connection_failed else 0
        if consecutive_connection_failures >= MAX_CONSECUTIVE_CONNECTION_FAILURES:
            outcome.aborted_reason = (
                f"Se perdió la conexión con Trend Micro ({consecutive_connection_failures} equipos seguidos "
                "fallaron tras agotar los reintentos)."
            )
            break

    for result in plan.results:
        if result.status != PENDING:
            continue
        status, detail = outcomes.get((result.computer_id, result.rule_id), (NOT_PROCESSED, ""))
        result.status = status
        result.detail = "; ".join(d for d in (result.detail, detail) if d)
    return outcome


def count_by_status(results: list[RowResult]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    return counts
