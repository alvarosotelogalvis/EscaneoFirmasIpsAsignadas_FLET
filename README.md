# Gestor de Firmas IPS

Aplicación de escritorio (Flet) para auditar las reglas de **Intrusion Prevention (IPS)** de
**Trend Micro Cloud One – Workload Security** asignadas a los equipos de cada cliente, y exportar
el resultado a Excel.

Reescritura de la app original en Tkinter (`EscaneoFirmasIPSAsignadas`), con:

- Interfaz nueva en [Flet](https://flet.dev) (Material 3, modo claro/oscuro).
- Gestión de clientes desde la propia interfaz (sin editar código ni recompilar).
- API keys, usuarios y roles centralizados en OneDrive; en cada equipo solo queda la credencial de la app.
- Caché de reglas/grupos por cliente en `cache/`.
- Reportes con fecha y hora en `output/`.
- Los equipos sin reglas asignadas ahora también aparecen en el reporte (antes se omitían).
- Acceso protegido por login con código OTP enviado al correo corporativo (`@interlan.com.co`).

## Estructura del proyecto

```
EscaneoFirmasIpsAsignadas_FLET/
├── main.py                     # Punto de entrada (ft.app)
├── build.py                    # Empaquetado a .exe (flet pack)
├── CHANGELOG.md                # Cambios de cada versión de la app
├── requirements.txt
├── config/
│   ├── auth_config.example.json # Plantilla de ejemplo (sí se versiona)
│   ├── auth_config.json        # Credencial de Microsoft Graph (NO se versiona, texto plano)
│   └── monthly_report.json     # Preferencias locales del informe mensual (NO se versiona)
├── assets/                     # Logos del encabezado + informe_mensual/plantillas/ (HTML de las vistas)
├── cache/                      # rules_<cliente>.json / groups_<cliente>.json / informe_mensual/ (generado)
├── output/                     # Reportes .xlsx generados + informe_mensual/*.html (generado)
└── src/
    ├── app.py                  # Controlador principal: arma la UI y conecta acciones
    ├── version.py              # Versión de la app (único lugar donde se cambia)
    ├── config.py                # Clientes de la sesión (Client, ClientStore)
    ├── auth_config.py            # Carga config/auth_config.json (AuthConfig)
    ├── theme.py                 # Paleta y tema visual
    ├── services/
    │   ├── trendmicro_api.py    # Cliente HTTP de la API de Trend Micro
    │   ├── central_config.py    # Usuarios, roles y API keys centralizados en OneDrive
    │   ├── report_builder.py    # Construcción de los Excel de salida
    │   ├── graph_mailer.py      # Envío del OTP por correo vía Microsoft Graph
    │   ├── otp_service.py       # Generación/verificación de códigos OTP (en memoria)
    │   ├── vuln_csv_loader.py   # Formato y validación del CSV de Vuln. Management
    │   ├── vuln_assigner.py     # Cruce CSV ↔ consola, asignación y verificación de reglas IPS
    │   └── monthly/             # Informe mensual: checklist, histórico de KPIs, plantillas, vistas
    ├── ui/
    │   ├── components.py        # Tarjetas, chips y widgets reutilizables
    │   ├── log_panel.py         # Panel de actividad con historial de eventos
    │   ├── clients_dialog.py    # Diálogo para alta/baja de clientes
    │   ├── monthly_report_view.py # Pantalla del módulo Informe mensual
    │   ├── vuln_management_view.py # Pantalla del módulo Análisis Vuln. Management
    │   └── login_view.py        # Pantalla de login (correo + OTP)
    └── utils/
        └── paths.py             # Resolución de rutas (dev vs. .exe empaquetado)
```

## Requisitos

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Ejecutar en desarrollo

```
python main.py
```

## Uso

1. Abre **Gestionar clientes** y agrega el nombre, la API key y la región (`us-1` por defecto)
   de cada cliente de Trend Micro Cloud One. Esto reemplaza el diccionario `clientes` que antes
   vivía hardcodeado en el código fuente.
2. Selecciona el cliente en el desplegable.
3. **1. Actualizar reglas IPS**: descarga y cachea todas las reglas de Intrusion Prevention
   (paginado automático). Los reportes siempre usan datos de Trend Micro **del día**: si las
   reglas o los grupos en caché son de otro día, los pasos 3 y 4 los descargan solos; si son de
   hoy, preguntan si usarlos o consultarlos de nuevo. Esto aplica en toda la app.
4. **2. Actualizar grupos / filiales** (opcional): exporta los grupos de cómputo a Excel. Los
   pasos 3 y 4 los descargan solos si no hay de hoy. En el reporte de firmas, la columna `groupID`
   muestra la filial (BANCOLOMBIA, BAM o BAES; en otros clientes, el nombre del grupo raíz; "Sin
   grupo" si el equipo no está en ninguno) y "Grupo (Filial)" el grupo del equipo.
5. **3. Generar reporte de firmas**: descarga los equipos y cruza cada uno con sus reglas
   asignadas, generando `output/ReporteFirmasIPs_<fecha>_<hora>.xlsx`.

El panel **Actividad** muestra el detalle de cada paso (éxito, advertencias o errores) y, para cada
archivo generado, su ruta completa con enlaces para abrirlo o abrir su carpeta.

### Informe mensual

Módulo del menú lateral que reemplaza, vista por vista, al antiguo portal Flask del informe
mensual SWP (`ProyNuevoInformeMensualSWP`). Cada vista se genera por separado a partir de su
plantilla HTML (`assets/informe_mensual/plantillas/`) y se abre en el navegador; el HTML queda en
`output/informe_mensual/`.

1. **Datos de origen**: el checklist es un **Excel en tu equipo** que eliges para cada cliente
   (cada ingeniero usa el suyo; no hay que subirlo a SharePoint). Al elegir el cliente, la app
   ofrece el último checklist usado para ese cliente (con su fecha de modificación) o **Elegir
   otro…**; también está el botón **Seleccionar checklist…**, y **Recargar** vuelve a leer el mismo
   archivo si lo modificaste. La primera lectura tarda alrededor de medio minuto; mientras el
   archivo no cambie, las siguientes salen del caché (`cache/informe_mensual/checklist_*.pkl`) en
   un segundo. Ninguna vista se genera sin el checklist del cliente elegido.
2. **Histórico de KPIs compartido**: está en la carpeta de datos compartidos
   (`informe_mensual/historial_kpis.json`, ver [Datos compartidos](#datos-compartidos)) y se lee y
   escribe directo allí, así que todos los compañeros que generan el informe usan los mismos datos
   (si dos guardan a la vez, ninguno pisa al otro). Va separado por
   cliente: generar el informe de un cliente nunca cambia los meses de otro. Se crea solo la
   primera vez, con los meses del portal anterior. **Importar histórico anterior** queda para traer
   a mano otro `historial_kpis.json` del portal anterior. Las vistas se comparan contra los meses
   previos de este histórico (delta de Equipos, donas de Reglas IPS).
3. Elige el **cliente** del informe (obligatorio: las vistas con datos de Trend Micro consultan su
   consola y cada KPI se guarda en el histórico de ese cliente), ajusta el **periodo** (por
   defecto, el mes actual completo; los contadores y las vistas solo usan las filas de ese rango)
   y pulsa **Generar** en la vista que necesites. Las vistas marcadas como "Pronto" aún no se han portado.
4. **Revisar datos**: en todas las vistas (ícono ✎), antes de generar se abre un diálogo con los datos
   calculados para corregir valores o quitar filas. Lo corregido se resalta y se puede restaurar.
   La vista y el histórico de KPIs quedan con los datos corregidos, y el cálculo original se
   guarda aparte para auditoría. Se desactiva con la casilla "Revisar y corregir los datos antes de
   generar cada vista".

### Análisis Vuln. Management

Módulo del menú lateral para **asignar reglas IPS de forma masiva** a partir de un CSV
(vulnerabilidad → equipo → regla) y **verificar** después si quedaron asignadas.

1. Elige el **cliente** (desplegable propio del módulo).
2. **Seleccionar** el CSV. Debe cumplir exactamente este formato, si no se rechaza completo y se
   indica qué corregir (en la app: **Ver formato del CSV**; **Descargar plantilla** genera un
   archivo de ejemplo válido):
   - "CSV UTF-8 (delimitado por comas)" — en Excel: *Guardar como → CSV UTF-8 (delimitado por
     comas) (\*.csv)*. El "CSV (delimitado por comas)" a secas suele salir con punto y coma.
   - Fila de encabezado con estas 5 columnas, en este orden:

     | Columna | Contenido | Ejemplo |
     |---|---|---|
     | `Vulnerabilidad` | Código de la vulnerabilidad | `CVE-2024-49112` |
     | `Hostname` | Nombre del equipo en la consola (sin distinguir mayúsculas) | `SRVEJEMPLO01.dominio.local` |
     | `IP` | IP del equipo; varias, separadas por coma en la misma celda | `10.0.0.10, 10.0.0.11` |
     | `Filial` | Filial o grupo (informativo) | `Filial Ejemplo` |
     | `Regla IPS` | **Identifier** de la regla (no su ID interno), solo dígitos | `1012276` |

   - Ninguna celda vacía; una fila por cada regla a asignar.

   ```
   Vulnerabilidad,Hostname,IP,Filial,Regla IPS
   CVE-2024-49112,SRVEJEMPLO01.dominio.local,"10.0.0.10, 10.0.0.11",Filial Ejemplo,1012276
   ```
3. Al cargarlo, la app **comprueba que existan** los equipos y las reglas en la consola (si las
   reglas en caché no son de hoy, o el CSV trae reglas nuevas, las descarga antes; si son de hoy,
   pregunta si usarlas) y avisa de lo que no exista;
   esas filas se omiten.
4. **Asignar reglas IPS**: pide confirmar el nombre del cliente y agrega las reglas que falten,
   equipo por equipo en lotes, con reintentos automáticos. Se puede cancelar. La API key del cliente
   (en "Gestionar clientes") debe tener **permisos para hacer cambios en la consola de Trend Vision
   One**; el diálogo de confirmación lo recuerda. Con una de solo lectura, Trend Micro rechaza la
   asignación en el primer equipo y no se cambia nada.
5. **Verificar reglas asignadas en equipos**: no cambia nada; revisa si cada equipo del CSV ya
   tiene su regla. Para verificar más tarde, se vuelve a cargar el mismo archivo.

Resultados en `output/vuln_management/`: un Excel con el estado de cada fila y, si algo falló o
quedó sin procesar, un `Pendientes_<cliente>_<fecha>.csv` en el mismo formato para volver a
cargarlo. Si una asignación se corta, basta con procesar de nuevo el mismo archivo: lo ya
asignado sale como "Ya asignada" y no se reenvía.

**Histórico de asignaciones y verificaciones** (compartido por el equipo, por cliente): cada vez
que se confirma "Asignar", se guarda una copia del CSV con la fecha, la hora y el usuario en
`...\vuln_management\csv\<cliente>\<AAAA-MM>\`, y la ejecución queda en
`historial_vuln_management.json`. Al terminar se guardan sus resultados y se sube el Excel con el
estado de cada fila (Asignada, Ya asignada, Error, No procesada, no encontrada) a
`...\vuln_management\resultados\<cliente>\<AAAA-MM>\`. "Verificar" también queda registrado
(usuario, fecha, conteos y su Excel fila por fila). Por mes se acumulan las reglas asignadas, los
equipos impactados, las reglas distintas, las vulnerabilidades cubiertas, el desglose por filial y
los fallos. Todo se guarda en la carpeta de [datos compartidos](#datos-compartidos); si no se puede registrar el inicio (p. ej. sin
conexión), la asignación no empieza. Las ejecuciones se conservan 180 días: después se borran con
su CSV y su Excel, y quedan solo los totales del mes. Una asignación que sigue "En curso" tras
24 h (la app se cerró a mitad) pasa a "Interrumpida". **Ver histórico** muestra todo esto para el
cliente elegido, con enlaces que descargan y abren el CSV y el Excel
(quedan en `output/vuln_management/historico/`).

## Autenticación

Antes de llegar a la pantalla principal, la app pide iniciar sesión:

1. El usuario ingresa su correo corporativo (`@interlan.com.co`).
2. Si el correo termina en ese dominio **y** está en la lista central de usuarios (ver
   [Configuración central](#configuración-central)), se genera un código OTP de 6 dígitos y se envía
   por correo mediante Microsoft Graph. El código vence en 3 minutos; hay un botón para
   reenviarlo con un cooldown de 30 segundos y un máximo de 5 intentos de verificación por
   código.
3. El login no se recuerda entre aperturas: cada vez que se inicia la app hay que volver a
   autenticarse. El código no se guarda en disco, solo en memoria mientras la app está abierta.

### Datos de Trend Micro

Módulo del menú lateral (lo ven todos los usuarios, solo lectura) para consultar lo que la app trae
de la API de un cliente: **equipos**, **reglas IPS** y **grupos / filiales**.

1. Elige el cliente y pulsa **Consultar datos**. Si ya hay datos de hoy, pregunta si usarlos o
   consultar de nuevo (los de días anteriores nunca se usan).
2. Cambia entre las pestañas Equipos / Reglas IPS / Grupos. Cada una tiene filtros (p. ej. filial,
   estado del agente o modo IPS en equipos; severidad, tipo, con CVE o asignada en reglas) y una
   **búsqueda en todos los campos** (hostname, IP, CVE, identifier, nombre…). La tabla se pagina de
   100 en 100.
3. Haz clic en una fila para ver **todos** sus campos y sus relaciones (el grupo y las reglas de un
   equipo, los equipos que tienen una regla, los equipos y subgrupos de un grupo).
4. **Exportar a Excel** exporta lo filtrado: la app pregunta qué campos incluir (los de la API y
   los calculados, marcados con ★). El archivo queda en `output/datos_trend/`.

Los mismos datos del día los usan Vuln. Management y el informe mensual, así que consultarlos aquí
evita descargarlos de nuevo en esos módulos (y viceversa).

### Configuración central

Los usuarios, los roles y las API keys están en el OneDrive de administración, no en cada equipo:

```
Apps/ManagerApps/
├── Keys/TrendMicro.json                 clientes: nombre, región y API key
└── PermisosRoles/GestorFirmasIPS.json   usuarios: correo, rol y clientes; correo remitente y dominio
```

La app los lee con Microsoft Graph en cada inicio de sesión y los mantiene solo en memoria. **Sin
conexión con esa carpeta no se puede entrar.** Un cambio vale para todo el equipo desde el siguiente
inicio de sesión de cada persona. Cada archivo guarda en `cambios` quién hizo qué (sin las keys), y
el historial de versiones de OneDrive permite volver a una versión anterior.

### Datos compartidos

Los históricos están en el mismo OneDrive, en `Apps/BD_Apps`, donde cada app tiene su carpeta:

```
Apps/BD_Apps/AppGestorFirmasIPS/
├── informe_mensual/historial_kpis.json
└── vuln_management/
    ├── historial_vuln_management.json
    ├── csv/<cliente>/<AAAA-MM>/          copia del CSV de cada asignación
    └── resultados/<cliente>/<AAAA-MM>/   Excel de cada asignación y verificación
```

No hace falta compartir la carpeta con nadie: la app lee, escribe y descarga con su credencial. El
caché (`cache/`), los reportes (`output/`) y el checklist mensual siguen en cada equipo.

### Roles y clientes por usuario

- **Administrador:** ve todos los clientes y puede usar **Gestionar autenticación** y **Gestionar
  clientes**.
- **Usuario:** ve solo los clientes que tenga asignados (uno, varios o ninguno).

Desde **Gestionar autenticación** se agregan usuarios, se cambia su rol y sus clientes (lápiz) o se
eliminan (papelera). Nadie puede cambiarse ni eliminarse a sí mismo.

`alvarosg@interlan.com.co` y `diegosa@interlan.com.co` están en `FALLBACK_ADMIN_EMAILS`
(`src/services/central_config.py`): siempre entran como administradores, aunque alguien los quite de
la lista.

### Configurar `config/auth_config.json`

Es lo único secreto que queda en cada equipo. Parte de `config/auth_config.example.json`:

```json
{
  "tenant_id": "TENANT-ID-AZURE",
  "client_id": "CLIENT-ID-APP-REGISTRATION",
  "client_secret": "CLIENT-SECRET"
}
```

Si las carpetas cambian de lugar, se agregan `central_owner` (correo del dueño del OneDrive),
`central_folder` (configuración) y `data_folder` (datos compartidos); no hace falta una versión nueva.

El `client_secret` vence periódicamente en Azure AD. Al rotarlo hay que cambiarlo **en cada equipo**,
reemplazando el archivo o desde **Gestionar autenticación** (administradores).

### App Registration en Azure AD (tenant de Interlan)

El envío del OTP usa el flujo de credenciales de cliente (client credentials) de Microsoft
Graph, por lo que se necesita una aplicación registrada en el tenant:

1. En [Azure Portal](https://portal.azure.com) → **Azure Active Directory / Entra ID** →
   **App registrations** → **New registration**, crea la app (nombre libre, ej.
   "Gestor Firmas IPS - OTP").
2. En **API permissions**, agrega **Microsoft Graph** → **Application permissions** →
   `Mail.Send` (código OTP) y `Sites.ReadWrite.All` (configuración central e
   históricos), y pide/otorga el **consentimiento de administrador** (Grant admin consent).
3. En **Certificates & secrets**, crea un **client secret** y copia su valor (solo se muestra una
   vez) en `client_secret`.
4. Copia el **Application (client) ID** en `client_id` y el **Directory (tenant) ID** en
   `tenant_id` (ambos visibles en la página **Overview** de la app).
5. (Recomendado) Como el permiso de aplicación `Mail.Send` por defecto permite enviar como
   cualquier buzón del tenant, restringe el alcance de la app a el correo remitente únicamente con una
   [Application Access Policy](https://learn.microsoft.com/graph/auth-limit-mailbox-access) en
   Exchange Online (`New-ApplicationAccessPolicy` con el `client_id` de la app y un grupo/buzón
   que solo incluya el correo remitente).

## Empaquetar a ejecutable

`flet pack` necesita `pyinstaller` y `pillow` (para convertir el ícono `.png`) además de lo que
ya trae `requirements.txt`; no son dependencias de la app en sí, solo del empaquetado, así que se
instalan aparte:

```
.venv\Scripts\activate
pip install flet-cli==0.85.3 pyinstaller pillow
python build.py
```

`build.py` empaqueta siempre con el `.venv` del proyecto, aunque se ejecute con otro Python: así el
`.exe` no incluye paquetes ajenos a la app.

Genera `dist/app/GestorFirmasIPS/` (carpeta, modo "onedir" — usa `flet pack` / PyInstaller
internamente; empaqueta también `msal` y `pywin32`, necesarios para el login y la migración
legada de configs cifradas con DPAPI de versiones anteriores, ver [Seguridad](#seguridad)), con
`GestorFirmasIPS.exe` adentro. Se usa onedir en vez de onefile a propósito: un `.exe` de un solo
archivo se auto-extrae a una carpeta temporal distinta en cada arranque (varios segundos de
demora y un re-escaneo de antivirus cada vez); onedir arranca casi al instante porque los
archivos ya quedan descomprimidos en disco tras la primera instalación. La salida va a
`dist/app/` (no a `dist/`) porque `flet pack` borra la carpeta de salida completa antes de
empaquetar; así no se lleva otras cosas guardadas en `dist/`. Para distribuirlo, usa
`python preparar_distribucion.py` (ver la sección siguiente): arma una carpeta con la
`dist/app/GestorFirmasIPS/` completa (no solo el `.exe`), la carpeta `assets/` junto al `.exe`
(la app la busca ahí en tiempo de ejecución, no dentro del propio bundle) y `config/`.

Nota: un `.exe` de PyInstaller sin firmar a veces dispara falsos positivos de antivirus/EDR
corporativo. Pruébalo primero en la máquina de un compañero antes de repartirlo a todos.

### Versión de la app

El número está solo en `src/version.py` (`MAYOR.MENOR.PARCHE`) y se ve en **Ayuda > Acerca de**, en
las propiedades del `.exe` y en el `LEEME.txt`. En cada entrega:

1. Cambia `APP_VERSION`: mayor si obliga a todos a actualizar, menor si hay funciones nuevas,
   parche si solo son correcciones.
2. Agrega la entrada en `CHANGELOG.md`.
3. Corre `python preparar_distribucion.py --build`. Sin `--build`, el script se detiene si el
   `.exe` es de otra versión.
4. Tras el commit, etiqueta la entrega: `git tag -a v2.1.0 -m "Versión 2.1.0"`.

Al iniciar sesión, la app revisa la carpeta de OneDrive `AppGestorFirmasIPS` y, si hay una carpeta
`AppV<versión>` más nueva que la instalada, muestra una franja con las novedades y un botón para
abrir la carpeta. Es azul y se puede cerrar; si cambia el número mayor es roja y no se cierra. No
aparece hasta que OneDrive termine de subir la versión. Las versiones anteriores a la 2.1.0 no
tienen este aviso.

### Distribuir a un compañero (primer arranque por máquina)

La carpeta de la app no lleva secretos; la credencial se entrega aparte:

1. Entrégale la carpeta que arma `python preparar_distribucion.py` (por defecto en
   `<OneDrive>\Apps\AppGestorFirmasIPS\AppV<versión>`; `--build` recompila antes): `GestorFirmasIPS.exe` + las
   DLLs de `_internal/` + `assets/` + `config/` (sin la credencial) + un `LEEME.txt`. Si la compartes en OneDrive,
   hazlo solo con personas específicas y permiso "Puede ver"; comparte la raíz
   `AppGestorFirmasIPS` (la que abre "Acerca de"). Cada versión queda en su subcarpeta y el script
   no toca las de otras versiones. Cada persona la copia a su disco (fuera de OneDrive) y
   la ejecuta desde ahí.
2. Agrégala en **Gestionar autenticación** con sus clientes.
3. Entrégale `config/auth_config.json` por un canal seguro (gestor de contraseñas de la empresa o un
   zip cifrado con la contraseña por otro canal), no por correo o chat. Va en la carpeta `config` de
   su copia. Quien actualiza desde la 2.x conserva el que ya tiene.

Al iniciar sesión por primera vez con la 3.0.0, la app borra del equipo el `config/clients.json` y las
listas de usuarios que dejaba la 2.x. Si ese archivo tiene algún cliente que no está en la lista
central, lo conserva y avisa en Actividad.

## Seguridad

- **`config/auth_config.json` da acceso a todo.** Está en texto plano, y quien lo copie puede leer con
  él la carpeta central (y los demás archivos que permita el App Registration), aunque OneDrive la
  muestre como privada. No debe subirse a git ni compartirse por canales inseguros.
- **La asignación de clientes la aplica la app**: ordena quién usa qué, pero no es una barrera frente a
  alguien que use la credencial por fuera de ella. Para eso haría falta que cada persona entrara con
  su cuenta Microsoft, lo que requiere cambiar el App Registration.
- **La carpeta central está en un OneDrive personal.** Si esa cuenta se desactiva, nadie puede entrar
  a la app hasta mover la carpeta y cambiar `central_owner` en cada equipo.
- Si alguien deja el equipo o se pierde un equipo, rota el `client_secret` y las API keys.
