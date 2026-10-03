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
    top5_eventos,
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
    # Vistas revisables (review.py): prepare(checklist, inicio, fin) -> ViewReview y
    # render(review, inicio, fin) -> html. Si están, la UI muestra el diálogo de revisión entre
    # los dos pasos; `builder` sigue sirviendo para generar sin revisar.
    prepare: Callable | None = None
    render: Callable | None = None

    @property
    def reviewable(self) -> bool:
        return self.prepare is not None and self.render is not None


def _ported(module, key: str, number: int, title: str, sources: str) -> ReportView:
    """Vista portada y revisable: el módulo expone TEMPLATE, build, prepare y render."""
    return ReportView(
        key, number, title, sources, module.TEMPLATE,
        builder=module.build, prepare=module.prepare, render=module.render,
    )


VIEWS: list[ReportView] = [
    _ported(equipos, "estado_consola_equipos", 2, "Estado consola – Equipos", "Checklist · dbComputer + histórico"),
    _ported(
        reglas_ips, "estado_consola_reglas_ips", 3, "Estado consola – Reglas IPS",
        "Trend Micro (Bancolombia) · reglas + equipos + histórico",
    ),
    _ported(
        top5_reglas, "top5_reglas_asignadas", 4, "Top 5 reglas IPS más asignadas",
        "Trend Micro (Bancolombia) · reglas + equipos",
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
        "Checklist · dbIntrusion + catálogo de reglas",
    ),
    _ported(
        top_equipos, "top_equipos_intentos", 10, "Top 5 equipos con más intentos",
        "Checklist · dbIntrusion + dbComputer",
    ),
]
