"""Datos compartidos entre las vistas del informe mensual."""

# Filiales del informe, en el orden de las tarjetas de las plantillas: (nombre, n° de tarjeta).
# El nombre es también la clave en el histórico de KPIs; en el Excel se comparan sin distinguir
# mayúsculas ("Baes" / "BAES").
FILIALES = [
    ("Bancolombia", 1),
    ("BAES", 2),
    ("BAM", 3),
]
