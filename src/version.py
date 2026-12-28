"""Versión de la app: el único lugar donde se cambia.

La usan "Ayuda > Acerca de", las propiedades del .exe (build.py) y el LEEME.txt de distribución
(preparar_distribucion.py). Formato MAYOR.MENOR.PARCHE:
- MAYOR: cambios que obligan a todos a actualizar.
- MENOR: módulos o funciones nuevas.
- PARCHE: correcciones.
Al cambiarla, agregar la entrada correspondiente en CHANGELOG.md.
"""

APP_VERSION = "3.0.0"
