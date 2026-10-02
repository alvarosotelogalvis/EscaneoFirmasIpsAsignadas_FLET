"""Lectura y validación del CSV del módulo "Análisis Vuln. Management" (p. ej. asignar_ips.csv).

El archivo debe ser "CSV UTF-8 (delimitado por comas)" con exactamente estas columnas, en este
orden: Vulnerabilidad, Hostname, IP, Filial, Regla IPS. Si no cumple, se rechaza completo (no se
procesa ninguna fila) y se devuelven los problemas encontrados para mostrárselos al usuario.
"""

import csv
import io
from dataclasses import dataclass

EXPECTED_HEADERS = ["Vulnerabilidad", "Hostname", "IP", "Filial", "Regla IPS"]

# Documentación de cada columna para la ayuda de la interfaz: (columna, qué debe contener, ejemplo).
# Mantener en el mismo orden que EXPECTED_HEADERS.
COLUMN_SPECS = [
    ("Vulnerabilidad", "Código de la vulnerabilidad. Se usa para avisar si la regla no menciona ese CVE.", "CVE-2024-49112"),
    ("Hostname", "Nombre del equipo tal como aparece en la consola de Trend Micro (no distingue mayúsculas).",
     "SRVEJEMPLO01.dominio.local"),
    ("IP", "IP del equipo. Si tiene varias, van en la misma celda separadas por coma.", "10.0.0.10, 10.0.0.11"),
    ("Filial", "Filial o grupo al que pertenece el equipo (informativo).", "Filial Ejemplo"),
    ("Regla IPS", "Número identifier de la regla IPS (el que se ve en la consola), no su ID interno. Solo dígitos.",
     "1012276"),
]

# Filas ficticias de la plantilla descargable (ver `write_template`).
TEMPLATE_ROWS = [
    ["CVE-2024-49112", "SRVEJEMPLO01.dominio.local", "10.0.0.10, 10.0.0.11", "Filial Ejemplo", "1012276"],
    ["CVE-2024-49113", "SRVEJEMPLO01.dominio.local", "10.0.0.10, 10.0.0.11", "Filial Ejemplo", "1012240"],
]
# Errores de filas que se listan al usuario; con más, se resume el resto en una línea.
MAX_ROW_ERRORS = 10


class VulnCsvError(Exception):
    """El archivo no cumple el formato esperado. `problems` trae cada problema en una línea."""

    def __init__(self, summary: str, problems: list[str] | None = None):
        super().__init__(summary)
        self.summary = summary
        self.problems = problems or []


@dataclass
class VulnRow:
    line: int  # línea del archivo (la 1 es el encabezado), para mensajes al usuario
    vulnerability: str
    hostname: str
    ips: list[str]  # la celda puede traer varias IP separadas por coma
    filial: str
    rule_identifier: str  # identificador público de la regla IPS (p. ej. 1012276)


def _normalize(header: str) -> str:
    return " ".join(header.split()).casefold()


def load_vuln_csv(path: str) -> list[VulnRow]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            records = list(csv.reader(fh, delimiter=","))
    except UnicodeDecodeError as ex:
        raise VulnCsvError(
            "El archivo no está en UTF-8. En Excel, guárdalo como 'CSV UTF-8 (delimitado por comas)'."
        ) from ex
    except csv.Error as ex:
        raise VulnCsvError(f"El archivo no es un CSV válido: {ex}") from ex

    if not records or not any(cell.strip() for cell in records[0]):
        raise VulnCsvError("El archivo está vacío o no tiene fila de encabezados.")

    headers = [h.strip() for h in records[0]]
    if len(headers) == 1 and ";" in headers[0]:
        raise VulnCsvError(
            "El archivo parece estar delimitado por punto y coma. Guárdalo como 'CSV UTF-8 (delimitado por comas)'."
        )
    if [_normalize(h) for h in headers] != [_normalize(h) for h in EXPECTED_HEADERS]:
        raise VulnCsvError(
            "Las columnas del archivo no tienen el formato esperado.",
            [
                "Esperadas (en este orden): " + ", ".join(EXPECTED_HEADERS),
                "Encontradas: " + (", ".join(h or "(vacía)" for h in headers)),
            ],
        )

    rows: list[VulnRow] = []
    problems: list[str] = []
    for line, record in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in record):
            continue  # filas en blanco al final, típicas de Excel
        if len(record) != len(EXPECTED_HEADERS):
            problems.append(f"Línea {line}: tiene {len(record)} columnas y deben ser {len(EXPECTED_HEADERS)}.")
            continue
        cells = [cell.strip() for cell in record]
        empty = [EXPECTED_HEADERS[i] for i, cell in enumerate(cells) if not cell]
        if empty:
            problems.append(f"Línea {line}: faltan datos en {', '.join(empty)}.")
            continue
        vulnerability, hostname, ip_cell, filial, rule = cells
        if not rule.isdigit():
            problems.append(f"Línea {line}: 'Regla IPS' debe ser numérica (se encontró '{rule}').")
            continue
        ips = [ip.strip() for ip in ip_cell.split(",") if ip.strip()]
        rows.append(VulnRow(line, vulnerability, hostname, ips, filial, rule))

    if problems:
        shown = problems[:MAX_ROW_ERRORS]
        if len(problems) > MAX_ROW_ERRORS:
            shown.append(f"... y {len(problems) - MAX_ROW_ERRORS} problema(s) más.")
        raise VulnCsvError(f"Se encontraron {len(problems)} fila(s) con problemas.", shown)
    if not rows:
        raise VulnCsvError("El archivo tiene encabezados pero ninguna fila de datos.")
    return rows


def write_vuln_csv(rows: list[VulnRow], path) -> None:
    """Escribe filas con el mismo formato que exige `load_vuln_csv` (para volver a cargarlas).
    UTF-8 con BOM, igual que "CSV UTF-8 (delimitado por comas)" de Excel."""
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=",")
        writer.writerow(EXPECTED_HEADERS)
        for row in rows:
            writer.writerow([row.vulnerability, row.hostname, ", ".join(row.ips), row.filial, row.rule_identifier])


def write_template(path) -> None:
    """Plantilla con el encabezado exacto y filas de ejemplo ficticias (cumple `load_vuln_csv`)."""
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=",")
        writer.writerow(EXPECTED_HEADERS)
        writer.writerows(TEMPLATE_ROWS)


def template_preview() -> str:
    """El contenido de la plantilla como texto, tal como se ve al abrir el CSV en un editor."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=",", lineterminator="\n")
    writer.writerow(EXPECTED_HEADERS)
    writer.writerows(TEMPLATE_ROWS)
    return buffer.getvalue().rstrip("\n")
