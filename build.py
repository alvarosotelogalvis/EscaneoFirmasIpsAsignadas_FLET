"""Genera el ejecutable de escritorio (equivalente al antiguo setup.py con PyInstaller).

Uso: python build.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

# El paquete flet no se puede invocar con "python -m flet" (no tiene __main__.py);
# hay que llamar al script de consola "flet" que instala pip junto al intérprete.
flet_cli = shutil.which("flet") or str(Path(sys.executable).parent / "Scripts" / "flet.exe")

subprocess.run(
    [
        flet_cli, "pack", "main.py",
        "--name", "GestorFirmasIPS",
        "--icon", "assets/logo1.png",
        "--add-data", "assets;assets",
        # Onedir en vez de onefile: evita que el .exe se auto-extraiga a una
        # carpeta temporal distinta en cada arranque (y que el antivirus la
        # re-escanee cada vez). El resultado queda en dist/app/GestorFirmasIPS/
        # (carpeta), no en un único .exe.
        "-D",
        # Sin UPX: evita el costo de descomprimir DLLs al cargar y reduce
        # falsos positivos de antivirus con binarios comprimidos.
        # (con "=" porque argparse trata un valor que empieza con "--" como
        # una opción nueva si va separado por espacio)
        "--pyinstaller-build-args=--noupx",
        # Salida en dist/app/ (no en dist/): flet borra la carpeta de salida completa antes de
        # empaquetar, y así no se lleva otras cosas guardadas en dist/ (p. ej. versiones viejas).
        # -y: sin preguntar (para poder correrlo desde preparar_distribucion.py).
        "--distpath", "dist/app",
        "-y",
    ],
    check=True,
)

print(
    "\nListo. El ejecutable quedó en dist/app/GestorFirmasIPS/ (carpeta, no un solo .exe).\n"
    "Para distribuir: python preparar_distribucion.py (ver README,\n"
    "seccion 'Distribuir a un companero')."
)
