"""Arma la carpeta de distribución de la app para compartir con el equipo (p. ej. en OneDrive).

Uso:
    python preparar_distribucion.py                 # usa el build actual de dist/app/
    python preparar_distribucion.py --build         # recompila antes (python build.py)
    python preparar_distribucion.py --destino "D:\\otra\\ruta\\GestorFirmasIPS"

Resultado (destino por defecto: <OneDrive>\\Apps\\GestorFirmasIPS):
    GestorFirmasIPS.exe, _internal\\   <- de dist\\app\\GestorFirmasIPS\\
    assets\\                           <- la app la busca junto al .exe
    config\\auth_config.json, config\\clients.json
    LEEME.txt                          <- instrucciones para los compañeros

No copia cache\\, output\\ ni config\\monthly_report.json (son de cada máquina).
El contenido de la carpeta de destino se reemplaza en cada ejecución (la carpeta se conserva, con sus permisos de OneDrive).

Los permisos de "solo lectura" del recurso compartido se ponen en OneDrive (Compartir ->
"Puede ver"), no aquí: un atributo de solo lectura en los archivos viajaría con la copia de
cada compañero y la app no podría guardar su config.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "app" / "GestorFirmasIPS"
EXE = DIST / "GestorFirmasIPS.exe"
CONFIG_FILES = ("auth_config.json", "clients.json")

LEEME = """\
GESTOR DE FIRMAS IPS - INSTALACIÓN
==================================

Versión preparada el {fecha}.

1. NO ejecutes la app desde esta carpeta de OneDrive. Copia la carpeta completa
   "GestorFirmasIPS" a tu disco, por ejemplo a C:\\GestorFirmasIPS\\
   (fuera de OneDrive). La app guarda cachés y reportes junto al .exe.

2. Abre GestorFirmasIPS.exe desde tu copia local. Si Windows SmartScreen lo
   bloquea: "Más información" -> "Ejecutar de todas formas".

3. Inicia sesión con tu correo corporativo; te llegará un código de 6 dígitos.
   Si no te deja entrar, pide al administrador que te agregue.

ACTUALIZAR A UNA VERSIÓN NUEVA
  Reemplaza en tu copia local: GestorFirmasIPS.exe, la carpeta _internal y la
  carpeta assets. Copia también config\\ solo si te lo indican (por ejemplo,
  cuando se agregan usuarios o clientes).

SEGURIDAD
  config\\ contiene credenciales y API keys. No reenvíes estos archivos por
  correo o chat ni los copies a carpetas compartidas con otras personas.
"""


def fail(msg: str) -> None:
    print(f"ERROR: {msg}")
    sys.exit(1)


def default_destination() -> Path:
    onedrive = os.environ.get("OneDriveCommercial") or os.environ.get("OneDrive")
    if not onedrive:
        fail("No encontré la carpeta de OneDrive; indica --destino.")
    return Path(onedrive) / "Apps" / "GestorFirmasIPS"


def newest_source_mtime() -> float:
    files = [ROOT / "main.py", *(ROOT / "src").rglob("*.py"), *(ROOT / "assets").rglob("*")]
    return max(f.stat().st_mtime for f in files if f.is_file())


def check_auth_config() -> None:
    """Valida que los hashes de integridad coincidan, sin cargar AuthConfig (que reescribe el archivo)."""
    sys.path.insert(0, str(ROOT))
    from src.auth_config import _compute_list_hash  # noqa: E402

    data = json.loads((ROOT / "config" / "auth_config.json").read_text(encoding="utf-8"))
    users, admins = data.get("authorized_users", []), data.get("admin_users", [])
    for name, items, stored in (
        ("authorized_users", users, data.get("users_hash", "")),
        ("admin_users", admins, data.get("admin_hash", "")),
    ):
        if stored and stored != _compute_list_hash(items):
            fail(f"El hash de {name} no coincide (¿editado a mano?). Corrígelo desde "
                 "'Gestionar autenticación' en la app antes de distribuir.")
    print(f"  auth_config.json: {len(users)} usuarios + {len(admins)} admins autorizados")


def check_clients() -> None:
    data = json.loads((ROOT / "config" / "clients.json").read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        fail("config/clients.json no tiene clientes (o no es plano: ábrelo una vez con la app).")
    names = [c.get("name", "?") for c in data]
    print(f"  clients.json: {len(names)} clientes ({', '.join(names)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--build", action="store_true", help="recompilar con build.py antes de copiar")
    parser.add_argument("--destino", type=Path, help="carpeta de salida (se reemplaza su contenido)")
    args = parser.parse_args()

    if args.build:
        subprocess.run([sys.executable, str(ROOT / "build.py")], cwd=ROOT, check=True)

    if not EXE.exists() or not (DIST / "_internal").is_dir():
        fail(f"No hay build en {DIST}. Ejecuta: python preparar_distribucion.py --build")
    for name in CONFIG_FILES:
        if not (ROOT / "config" / name).exists():
            fail(f"Falta config/{name}.")

    if newest_source_mtime() > EXE.stat().st_mtime:
        print("AVISO: hay cambios en src/ o assets/ posteriores al build. "
              "Usa --build si quieres incluirlos.")

    print("Validando configuración:")
    check_auth_config()
    check_clients()

    dest = (args.destino or default_destination()).resolve()
    # Su contenido se borra: nunca dentro del proyecto ni una carpeta que lo contenga.
    if dest == ROOT or dest in ROOT.parents or ROOT in dest.parents:
        fail(f"Destino no válido (debe estar fuera del proyecto): {dest}")

    print(f"Preparando {dest} ...")
    # Se vacía el contenido pero se conserva la carpeta: si ya está compartida en OneDrive,
    # borrarla y recrearla haría perder los permisos de compartir.
    dest.mkdir(parents=True, exist_ok=True)
    for item in dest.iterdir():
        shutil.rmtree(item) if item.is_dir() else item.unlink()
    shutil.copytree(DIST, dest, dirs_exist_ok=True)
    shutil.copytree(ROOT / "assets", dest / "assets")
    (dest / "config").mkdir()
    for name in CONFIG_FILES:
        shutil.copy2(ROOT / "config" / name, dest / "config" / name)
    (dest / "LEEME.txt").write_text(
        LEEME.format(fecha=datetime.now().strftime("%Y-%m-%d %H:%M")), encoding="utf-8")

    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 1024 / 1024
    print(f"Listo: {dest} ({size:.0f} MB)")
    print("Ahora compártela en OneDrive solo con las personas del equipo, con permiso 'Puede ver'.")


if __name__ == "__main__":
    main()
