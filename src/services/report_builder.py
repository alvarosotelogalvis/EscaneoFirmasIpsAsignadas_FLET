"""Generación de reportes Excel a partir de los datos descargados de Trend Micro."""

from datetime import datetime

import openpyxl

COMPUTERS_REPORT_HEADERS = [
    "ID", "Host Name", "Last IP Used", "Platform", "groupID", "Grupo (Filial)",
    "Agent Version", "Agent Status", "Agent Status Messages",
    "Rule ID", "Identifier", "Name", "Description", "Priority",
    "Severity", "Rule Mode", "Type", "CVSSScore", "CVE",
]

# Nombre corto de la filial según su grupo raíz en la consola (sin distinguir mayúsculas). Una raíz
# que no esté aquí (otros clientes) se muestra con su propio nombre.
FILIAL_BY_ROOT_GROUP = {
    "bancolombia": "BANCOLOMBIA",
    "filial agromercantil": "BAM",
    "filial bancoagricola": "BAES",
}
NO_GROUP = "Sin grupo"

GROUPS_REPORT_HEADERS = ["ID", "name", "description", "type", "parentGroupID"]

RECOMMENDATIONS_REPORT_HEADERS = [
    "ID", "Host Name", "Last IP Used", "Platform", "groupID", "Grupo (Filial)",
    "Agent Version", "Agent Status", "Agent Status Messages",
    "Recommended_RuleIDs", "Recommended_RuleIdent",
    "Unassigned_RuleIDs", "Unassigned_RuleIdent",
]


def _group_name(groups: dict, group_id) -> str:
    return (groups.get(group_id) or {}).get("name", "")


def filial_name(groups: dict, group_id):
    """Filial de un grupo: sube por parentGroupID hasta el grupo raíz. `groups` es {ID: grupo}.
    Los equipos en la raíz de la consola (groupID 0) no tienen filial; si el grupo no está en
    `groups`, devuelve el ID tal cual."""
    if not group_id:
        return NO_GROUP
    root, current, seen = None, group_id, set()
    while current in groups and current not in seen:
        seen.add(current)
        root = groups[current]
        current = root.get("parentGroupID")
    if root is None:
        return group_id
    name = root.get("name", "")
    return FILIAL_BY_ROOT_GROUP.get(name.strip().casefold(), name)


def _rule_row(rule: dict) -> list:
    detect_only = rule.get("detectOnly", False)
    rule_mode = "Detect" if detect_only else "Prevent"
    return [
        rule.get("ID", ""),
        rule.get("identifier", ""),
        rule.get("name", ""),
        rule.get("description", ""),
        rule.get("priority", ""),
        rule.get("severity", ""),
        rule_mode,
        rule.get("type", ""),
        rule.get("CVSSScore", ""),
        ", ".join(rule.get("CVE", [])),
    ]


def build_signatures_report(computers: list, rules: dict, output_path, groups: dict | None = None) -> dict:
    """Cruza computers con sus reglas IPS asignadas y genera el Excel final.

    `groups` es {group_id: grupo}: la columna "groupID" muestra la filial (grupo raíz) y
    "Grupo (Filial)" el nombre del grupo del equipo.
    Devuelve estadísticas del reporte generado (equipos, filas, equipos sin reglas).
    """
    groups = groups or {}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Computers and Rules"
    ws.append(COMPUTERS_REPORT_HEADERS)

    computers_without_rules = 0
    total_rows = 0

    for computer in computers:
        group_id = computer.get("groupID", "")
        base = [
            computer.get("ID", ""),
            computer.get("hostName", ""),
            computer.get("lastIPUsed", ""),
            computer.get("platform", ""),
            filial_name(groups, group_id),
            _group_name(groups, group_id),
            computer.get("agentVersion", ""),
            computer.get("computerStatus", {}).get("agentStatus", ""),
            ", ".join(computer.get("computerStatus", {}).get("agentStatusMessages", [])),
        ]

        rule_ids = computer.get("intrusionPrevention", {}).get("ruleIDs", [])

        if not rule_ids:
            computers_without_rules += 1
            ws.append(base + ["", "", "", "", "", "", "", "", "", ""])
            total_rows += 1
            continue

        for rule_id in rule_ids:
            rule = rules.get(str(rule_id), rules.get(rule_id, {}))
            ws.append(base + [rule_id] + _rule_row(rule))
            total_rows += 1

    wb.save(output_path)

    return {
        "total_computers": len(computers),
        "computers_without_rules": computers_without_rules,
        "total_rows": total_rows,
    }


def build_groups_report(groups: list, output_path) -> int:
    """Exporta los grupos/filiales a Excel. Devuelve la cantidad exportada."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Grupos-Filiales"
    ws.append(GROUPS_REPORT_HEADERS)

    for group in groups:
        ws.append([
            group.get("ID", ""),
            group.get("name", ""),
            group.get("description", ""),
            group.get("type", ""),
            group.get("parentGroupID", ""),
        ])

    wb.save(output_path)
    return len(groups)


def build_recommendations_report(rows: list, output_path, groups: dict | None = None) -> dict:
    """Exporta a Excel las reglas IPS recomendadas para asignar/desasignar por equipo.

    `rows` viene de `scan_recommendations` (una fila por equipo ya resuelta contra el
    catálogo de reglas). `groups` es {group_id: grupo}, para el nombre del grupo.
    """
    groups = groups or {}
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Recomendaciones IPS"
    ws.append(RECOMMENDATIONS_REPORT_HEADERS)

    for row in rows:
        group_id = row.get("groupID", "")
        ws.append([
            row.get("ID", ""),
            row.get("Host Name", ""),
            row.get("Last IP Used", ""),
            row.get("Platform", ""),
            group_id,
            _group_name(groups, group_id),
            row.get("Agent Version", ""),
            row.get("Agent Status", ""),
            row.get("Agent Status Messages", ""),
            ", ".join(map(str, row.get("Recommended_RuleIDs", []))),
            ", ".join(row.get("Recommended_RuleIdent", [])),
            ", ".join(map(str, row.get("Unassigned_RuleIDs", []))),
            ", ".join(row.get("Unassigned_RuleIdent", [])),
        ])

    wb.save(output_path)
    return {"total_rows": len(rows)}


VULN_RESULTS_HEADERS = [
    "Línea CSV", "Vulnerabilidad", "Hostname", "IP", "Filial", "Regla IPS",
    "ID regla", "Nombre regla", "ID equipo", "Estado", "Detalle",
]


def build_vuln_results_report(results: list, output_path, title: str, client_name: str, summary: list) -> None:
    """Excel del módulo Análisis Vuln. Management (asignación o verificación): una hoja "Resumen"
    con `summary` [(etiqueta, valor), ...] y una hoja "Detalle" con una fila por fila del CSV.
    `results` son `vuln_assigner.RowResult`."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append([title])
    ws.append(["Cliente", client_name])
    ws.append(["Fecha", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
    ws.append([])
    for label, value in summary:
        ws.append([label, value])

    detail = wb.create_sheet("Detalle")
    detail.append(VULN_RESULTS_HEADERS)
    for result in results:
        row = result.row
        detail.append([
            row.line,
            row.vulnerability,
            row.hostname,
            ", ".join(row.ips),
            row.filial,
            row.rule_identifier,
            result.rule_id if result.rule_id is not None else "",
            result.rule_name,
            result.computer_id if result.computer_id is not None else "",
            result.status,
            result.detail,
        ])
    detail.auto_filter.ref = detail.dimensions
    detail.freeze_panes = "A2"
    wb.save(output_path)


def timestamped_filename(prefix: str, extension: str = "xlsx") -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H-%M-%S")
    return f"{prefix}_{timestamp}.{extension}"
