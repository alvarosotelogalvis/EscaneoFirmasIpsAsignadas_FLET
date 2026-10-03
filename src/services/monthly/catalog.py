"""Catálogo de vistas del informe mensual, en el orden de las diapositivas del informe.

Cada vista se porta en su propia fase: mientras `builder` sea None, la UI la muestra como
"Pronto". Un builder recibe (checklist, fecha_inicio, fecha_fin, cliente) y devuelve el HTML ya
relleno. El cliente (src.config.Client) es el que el usuario eligió en el módulo: toda vista se
genera para un cliente objetivo, aunque solo use el checklist, porque su KPI se guarda en el
histórico de ese cliente.
"""

from dataclasses import dataclass
from typing import Callable

from src.config import Client
from src.services.monthly.review import ViewReview
from src.services.monthly.trend_data import RULES, SNAPSHOT
from src.services.monthly.views import (
    equipos,
    intentos_intrusion,
    licencias,
    os_obsoletos,
    reglas_ips,
    top5_eventos,
    top_cves,
    top_equipos,
    top5_reglas,
    versiones_agentes,
)


@dataclass(frozen=True)
class ReportView:
    key: str
    number: int
    title: str
    sources: str
    template: str
    builder: Callable | None = None
    # Vistas revisables (review.py): prepare(checklist, inicio, fin, cliente) -> ViewReview y
    # render(review, inicio, fin) -> html. Si están, la UI muestra el diálogo de revisión entre
    # los dos pasos; `builder` sigue sirviendo para generar sin revisar.
    prepare: Callable | None = None
    render: Callable | None = None
    # Datos de Trend Micro que usa la vista (trend_data.RULES o SNAPSHOT), o None si solo usa el
    # checklist. Si ya hay datos de hoy, la UI pregunta antes de generar si usarlos o consultar de nuevo.
    trend: str | None = None

    @property
    def reviewable(self) -> bool:
        return self.prepare is not None and self.render is not None


def _ported(module, key: str, number: int, title: str, sources: str, trend: str | None = None) -> ReportView:
    """Vista portada y revisable: el módulo expone TEMPLATE, prepare y render. Aquí se anota el
    cliente en la revisión (render lo usa para el histórico) y se arma el builder sin revisión."""

    def prepare(checklist, start, end, client: Client) -> ViewReview:
        review = module.prepare(checklist, start, end, client)
        review.client = client.name
        return review

    def build(checklist, start, end, client: Client) -> str:
        return module.render(prepare(checklist, start, end, client), start, end)

    return ReportView(
        key, number, title, sources, module.TEMPLATE,
        builder=build, prepare=prepare, render=module.render, trend=trend,
    )


VIEWS: list[ReportView] = [
    _ported(equipos, "estado_consola_equipos", 2, "Estado consola – Equipos", "Checklist · dbComputer + histórico"),
    _ported(
        reglas_ips, "estado_consola_reglas_ips", 3, "Estado consola – Reglas IPS",
        "Trend Micro (Bancolombia) · reglas + equipos + histórico", trend=SNAPSHOT,
    ),
    _ported(
        top5_reglas, "top5_reglas_asignadas", 4, "Top 5 reglas IPS más asignadas",
        "Trend Micro (Bancolombia) · reglas + equipos", trend=SNAPSHOT,
    ),
    _ported(
        os_obsoletos, "os_obsoletos", 5, "Sistemas operativos obsoletos",
        "Checklist · dbComputer + Politicas sin dueño y SO",
    ),
    _ported(versiones_agentes, "versiones_agentes", 6, "Versiones del agente", "Checklist · dbComputer"),
    _ported(licencias, "licencias", 7, "Licenciamiento y alcanzabilidad", "Checklist · 1. Informe mensual"),
    _ported(intentos_intrusion, "intentos_intrusion", 8, "Intentos de intrusión", "Checklist · dbIntrusion"),
    _ported(
        top5_eventos, "top5_eventos_ips", 9, "Top 5 reglas IPS con más eventos",
        "Checklist · dbIntrusion + catálogo de reglas", trend=RULES,
    ),
    _ported(
        top_equipos, "top_equipos_intentos", 10, "Top 5 equipos con más intentos",
        "Checklist · dbIntrusion + dbComputer",
    ),
    _ported(
        top_cves, "top_cves_intentos", 11, "Top 3 CVE con más intentos",
        "Checklist · dbIntrusion + catálogo de reglas", trend=RULES,
    ),
]

# Clave con que cada vista guarda su KPI en el histórico -> cómo se muestra en "Ver histórico".
HISTORY_TITLES = {
    "equipos": "2 · Estado consola – Equipos",
    "reglas_ips": "3 · Estado consola – Reglas IPS",
    "top5_reglas_asignadas": "4 · Top 5 reglas más asignadas",
    "os_obsoletos": "5 · SO obsoletos",
    "versiones_agentes": "6 · Versiones del agente",
    "licencias": "7 · Licenciamiento",
    "intentos_intrusion": "8 · Intentos de intrusión",
    "top5_eventos_ips": "9 · Top 5 reglas con más eventos",
    "top_equipos_intentos": "10 · Top 5 equipos con más intentos",
    "top_cves_intentos": "11 · Top 3 CVE",
}
