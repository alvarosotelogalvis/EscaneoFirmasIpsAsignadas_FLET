"""Catálogo de vistas del informe mensual, en el orden de las diapositivas del informe.

Cada vista se porta en su propia fase: mientras `builder` sea None, la UI la muestra como
"Pronto". Un builder recibe (checklist, fecha_inicio, fecha_fin) y devuelve el HTML ya relleno.
"""

from dataclasses import dataclass
from typing import Callable

from src.services.monthly.views import (
    equipos,
    intentos_intrusion,
    licencias,
    os_obsoletos,
    reglas_ips,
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
    # Vistas revisables (review.py): prepare(checklist, inicio, fin) -> ViewReview y
    # render(review, inicio, fin) -> html. Si están, la UI muestra el diálogo de revisión entre
    # los dos pasos; `builder` sigue sirviendo para generar sin revisar.
    prepare: Callable | None = None
    render: Callable | None = None

    @property
    def reviewable(self) -> bool:
        return self.prepare is not None and self.render is not None


VIEWS: list[ReportView] = [
    ReportView(
        "estado_consola_equipos", 2, "Estado consola – Equipos",
        "Checklist · dbComputer + histórico", equipos.TEMPLATE, builder=equipos.build,
    ),
    ReportView(
        "estado_consola_reglas_ips", 3, "Estado consola – Reglas IPS",
        "Trend Micro (Bancolombia) · reglas + equipos + histórico", reglas_ips.TEMPLATE, builder=reglas_ips.build,
    ),
    ReportView(
        "top5_reglas_asignadas", 4, "Top 5 reglas IPS más asignadas",
        "Trend Micro (Bancolombia) · reglas + equipos", top5_reglas.TEMPLATE, builder=top5_reglas.build,
    ),
    ReportView(
        "os_obsoletos", 5, "Sistemas operativos obsoletos",
        "Checklist · dbComputer + Politicas sin dueño y SO", os_obsoletos.TEMPLATE, builder=os_obsoletos.build,
        prepare=os_obsoletos.prepare, render=os_obsoletos.render,
    ),
    ReportView(
        "versiones_agentes", 6, "Versiones del agente",
        "Checklist · dbComputer", versiones_agentes.TEMPLATE, builder=versiones_agentes.build,
    ),
    ReportView(
        "licencias", 7, "Licenciamiento y alcanzabilidad",
        "Checklist · 1. Informe mensual", licencias.TEMPLATE, builder=licencias.build,
    ),
    ReportView(
        "intentos_intrusion", 8, "Intentos de intrusión",
        "Checklist · dbIntrusion", intentos_intrusion.TEMPLATE, builder=intentos_intrusion.build,
    ),
]
