# Gestor de Firmas IPS

Aplicación de escritorio (Flet) para auditar las reglas de **Intrusion Prevention (IPS)** de
**Trend Micro Cloud One – Workload Security** asignadas a los equipos de cada cliente, y exportar
el resultado a Excel.

Reescritura de la app original en Tkinter (`EscaneoFirmasIPSAsignadas`), con:

- Interfaz nueva en [Flet](https://flet.dev) (Material 3, modo claro/oscuro).
- Gestión de clientes desde la propia interfaz (sin editar código ni recompilar).
- API keys fuera del código fuente, en `config/clients.json` (excluido de git).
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
│   ├── clients.example.json    # Plantilla de ejemplo (sí se versiona)
│   ├── clients.json            # Clientes reales (NO se versiona, texto plano)
│   ├── auth_config.example.json # Plantilla de ejemplo (sí se versiona)
│   ├── auth_config.json        # Credenciales del tenant + lista blanca (NO se versiona, texto plano)
│   └── monthly_report.json     # Preferencias locales del informe mensual (NO se versiona)
├── assets/                     # Logos del encabezado + informe_mensual/plantillas/ (HTML de las vistas)
├── cache/                      # rules_<cliente>.json / groups_<cliente>.json / informe_mensual/ (generado)
├── output/                     # Reportes .xlsx generados + informe_mensual/*.html (generado)
└── src/
    ├── app.py                  # Controlador principal: arma la UI y conecta acciones
    ├── version.py              # Versión de la app (único lugar donde se cambia)
    ├── config.py                # Carga/guarda clientes (Client, ClientStore)
    ├── auth_config.py            # Carga config/auth_config.json (AuthConfig)
    ├── theme.py                 # Paleta y tema visual
    ├── services/
    │   ├── trendmicro_api.py    # Cliente HTTP de la API de Trend Micro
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
2. **Histórico de KPIs compartido**: está en la misma carpeta de SharePoint
   (`...\PYTHON_AutInformeMensualWSPBancolombia\data\historico\historial_kpis_app.json`) y se lee y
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

**Histórico de asignaciones y verificaciones** (compartido en SharePoint, por cliente): cada vez
que se confirma "Asignar", se guarda una copia del CSV con la fecha, la hora y el usuario en
`...\data\historico\vuln_management\csv\<cliente>\<AAAA-MM>\`, y la ejecución queda en
`historial_vuln_management.json`. Al terminar se guardan sus resultados y se sube el Excel con el
estado de cada fila (Asignada, Ya asignada, Error, No procesada, no encontrada) a
`...\vuln_management\resultados\<cliente>\<AAAA-MM>\`. "Verificar" también queda registrado
(usuario, fecha, conteos y su Excel fila por fila). Por mes se acumulan las reglas asignadas, los
equipos impactados, las reglas distintas, las vulnerabilidades cubiertas, el desglose por filial y
los fallos. Todo se guarda directo en SharePoint; si no se puede registrar el inicio (p. ej. sin
conexión), la asignación no empieza. Las ejecuciones se conservan 180 días: después se borran con
su CSV y su Excel, y quedan solo los totales del mes. Una asignación que sigue "En curso" tras
24 h (la app se cerró a mitad) pasa a "Interrumpida". **Ver histórico** muestra todo esto para el
cliente elegido, con enlaces al CSV y al Excel en SharePoint.

## Autenticación

Antes de llegar a la pantalla principal, la app pide iniciar sesión:

1. El usuario ingresa su correo corporativo (`@interlan.com.co`).
2. Si el correo termina en ese dominio **y** está en la lista blanca de `config/auth_config.json`
   (texto plano, ver [Seguridad](#seguridad)), se genera un código OTP de 6 dígitos y se envía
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

### Roles: admin vs. usuario normal

`authorized_users` (usuarios normales) y `admin_users` (administradores) son **mutuamente
excluyentes**: un correo vive en una sola de las dos listas a la vez, nunca en ambas. Estar en
`admin_users` ya implica poder loguearse (no hace falta repetir el correo en `authorized_users`).
Cambiar el rol de alguien lo *mueve* de una lista a la otra; eliminarlo lo saca de ambas de forma
definitiva. Desde la app, todo esto se hace con el botón **Gestionar autenticación** (ver más
abajo) — no hace falta editar el JSON a mano para esto.

Los botones **Gestionar autenticación** y **Gestionar clientes** (con las API keys de Trend
Micro) solo están habilitados para quien tiene rol admin; a un usuario normal le aparecen
deshabilitados con un tooltip indicándolo. El resto de la app (actualizar reglas, grupos,
reportes de firmas y recomendaciones) está disponible para cualquier usuario autorizado, sea
admin o no.

Como red de seguridad, dos correos (`alvarosg@interlan.com.co` y `diegosa@interlan.com.co`) están
hardcodeados en `FALLBACK_ADMIN_EMAILS` (`src/auth_config.py`) y **siempre** pueden loguearse
como admin, pase lo que pase en el JSON o con los hashes de abajo. Sin esto, un `admin_users`
corrupto podría dejar a la app sin ningún admin capaz de arreglarlo.

### Gestionar usuarios y roles desde la app

Dentro de **Gestionar autenticación** (solo admins), además de rotar las credenciales del
tenant:

- **Agregar usuario o cambiar rol**: escribe un correo (nuevo o existente) y marca si debe ser
  administrador; un solo botón sirve tanto para dar de alta a alguien nuevo como para
  ascender/degradar a quien ya estaba.
- Cada usuario de la lista tiene una flecha para ascender/quitarle el rol admin, y un ícono de
  papelera para **eliminarlo definitivamente** (ya no podrá loguearse hasta que se vuelva a
  agregar).

### Integridad de `authorized_users` y `admin_users`

Como ambas listas viven en texto plano junto al `.exe` de cada usuario, cualquiera con acceso a
su propia instalación podría editarlas a mano (por ejemplo, para auto-asignarse el rol de admin).
Para detectarlo, `config/auth_config.json` guarda `users_hash` y `admin_hash`: un hash de cada
lista combinada con una clave fija en el código (`INTEGRITY_KEY` en `src/auth_config.py`, **no**
en el JSON). En cada intento de login, la app recalcula el hash **de la lista a la que pertenece
ese correo** y lo compara contra el guardado:

- Si el correo está en `admin_users` y `admin_hash` no coincide, se le niega el login (aunque
  `users_hash` esté perfecto) — salvo que sea uno de los `FALLBACK_ADMIN_EMAILS` de arriba.
- Si está en `authorized_users` y `users_hash` no coincide, se le niega el login igual, sin
  afectar a los admins.

Es decir, un hash corrupto solo bloquea a quienes pertenecen a esa lista, no a todo el mundo.

Si agregaste, ascendiste, degradaste o eliminaste usuarios **desde la app**, esto nunca pasa: el
propio botón recalcula y guarda el hash correcto en el mismo paso. Este mecanismo solo se activa
si alguien edita `config/auth_config.json` a mano por fuera de la app. Para hacerlo de todas
formas:

1. Edita la lista correspondiente en `config/auth_config.json`.
2. Borra el valor de `users_hash` y/o `admin_hash` (déjalo en `""`) según qué lista cambiaste.
3. Abre la app: al no encontrar un hash guardado para esa lista, adopta el estado actual como
   línea base y lo vuelve a calcular automáticamente.

Si el login se bloquea por este motivo sin que hayas hecho un cambio intencional, alguien editó
esa lista a mano sin pasar por este procedimiento — revisa el archivo antes de repetir el paso 2.

### Configurar `config/auth_config.json`

La primera vez, parte de `config/auth_config.example.json` y complétalo con los valores reales;
tanto la plantilla como el archivo real se guardan en texto plano, sin cifrar (ver sección
[Seguridad](#seguridad)):

```json
{
  "tenant_id": "TENANT-ID-AZURE",
  "client_id": "CLIENT-ID-APP-REGISTRATION",
  "client_secret": "CLIENT-SECRET",
  "sender_email": "notificaciones@interlan.com.co",
  "allowed_domain": "interlan.com.co",
  "authorized_users": ["usuario1@interlan.com.co", "usuario2@interlan.com.co"],
  "admin_users": ["usuario1@interlan.com.co"]
}
```

- `authorized_users` es la lista blanca de correos que pueden entrar (además de pertenecer al
  dominio `allowed_domain`).
- `admin_users` es el subconjunto de `authorized_users` con rol de administrador (ver
  [Roles: admin vs. usuario normal](#roles-admin-vs-usuario-normal)).
- `sender_email` es el buzón desde el que se enviarán los correos con el OTP.
- No hace falta incluir `users_hash`/`admin_hash` al crear el archivo por primera vez: la app los
  calcula solos en el primer arranque (ver
  [Integridad de authorized_users y admin_users](#integridad-de-authorized_users-y-admin_users)).

Para rotar el `client_secret` (expira periódicamente en Azure AD), el `tenant_id` o el
`client_id` después de ese primer arranque, no hace falta editar el JSON a mano: usa el botón
**Gestionar autenticación** en la pantalla principal. `sender_email`, `allowed_domain` y las
listas `authorized_users`/`admin_users` se muestran ahí como referencia, pero por el momento son
fijas y no se editan desde la app (se siguen editando a mano en `config/auth_config.json`, como
se explica arriba).

### App Registration en Azure AD (tenant de Interlan)

El envío del OTP usa el flujo de credenciales de cliente (client credentials) de Microsoft
Graph, por lo que se necesita una aplicación registrada en el tenant:

1. En [Azure Portal](https://portal.azure.com) → **Azure Active Directory / Entra ID** →
   **App registrations** → **New registration**, crea la app (nombre libre, ej.
   "Gestor Firmas IPS - OTP").
2. En **API permissions**, agrega **Microsoft Graph** → **Application permissions** →
   `Mail.Send` (código OTP) y `Sites.ReadWrite.All` (históricos compartidos en
   SharePoint), y pide/otorga el **consentimiento de administrador** (Grant admin consent).
3. En **Certificates & secrets**, crea un **client secret** y copia su valor (solo se muestra una
   vez) en `client_secret`.
4. Copia el **Application (client) ID** en `client_id` y el **Directory (tenant) ID** en
   `tenant_id` (ambos visibles en la página **Overview** de la app).
5. (Recomendado) Como el permiso de aplicación `Mail.Send` por defecto permite enviar como
   cualquier buzón del tenant, restringe el alcance de la app a `sender_email` únicamente con una
   [Application Access Policy](https://learn.microsoft.com/graph/auth-limit-mailbox-access) en
   Exchange Online (`New-ApplicationAccessPolicy` con el `client_id` de la app y un grupo/buzón
   que solo incluya `sender_email`).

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

`config/clients.json` y `config/auth_config.json` se guardan en texto plano (ver
[Seguridad](#seguridad)), así que distribuirlos es simple — no hay ningún cifrado atado a tu
cuenta de Windows que le impida a otra persona abrirlos en la suya:

1. Entrégale la carpeta que arma `python preparar_distribucion.py` (por defecto en
   `<OneDrive>\Apps\AppGestorFirmasIPS\AppV<versión>`; `--build` recompila antes): `GestorFirmasIPS.exe` + las
   DLLs de `_internal/` + `assets/` + `config/` + un `LEEME.txt`. Si la compartes en OneDrive,
   hazlo solo con personas específicas y permiso "Puede ver"; comparte la raíz
   `AppGestorFirmasIPS` (la que abre "Acerca de"). Cada versión queda en su subcarpeta y el script
   no toca las de otras versiones. Cada persona la copia a su disco (fuera de OneDrive) y
   la ejecuta desde ahí.
2. Antes de correr el script, agrega el correo de esa persona en **Gestionar autenticación**: el
   `config/auth_config.json` y el `config/clients.json` que viajan en la carpeta son copias de los
   tuyos (con las API keys y las credenciales reales del tenant). Si la carpeta no va por OneDrive
   con permisos restringidos, usa un canal seguro (gestor de contraseñas de la empresa, o un zip
   cifrado con contraseña compartida por otro canal) — no por correo o chat tal cual, porque
   quedaría en el historial en texto plano.
3. Esa persona copia la carpeta a su disco y abre `GestorFirmasIPS.exe`.

Después de este primer arranque, para rotar el `client_secret` del tenant o agregar/editar
clientes, cada persona usa **Gestionar autenticación** / **Gestionar clientes** directamente
desde la app — ya no hace falta tocar los archivos a mano en su máquina.

## Seguridad

`config/clients.json` y `config/auth_config.json` contienen secretos reales (API keys y el
client secret del App Registration, respectivamente) y **no deben subirse a git ni compartirse
fuera del equipo**. Ambos ya están excluidos en `.gitignore`. Si vas a versionar este proyecto en
un repositorio compartido, verifica antes de tu primer `git add` que ninguno de los dos quede
incluido.

Ambos se guardan **en texto plano**, a propósito: así cualquiera de los dos se puede editar o
copiar a mano entre máquinas sin quedar atado a ninguna cuenta de Windows en particular (a
diferencia de un cifrado con DPAPI, que solo lo puede leer la cuenta que lo generó, en esa misma
máquina). No hay cifrado en disco que los respalde, así que toda la protección depende de
mantenerlos fuera de git y de compartirlos solo por canales seguros, como se indica arriba.

Si alguno de los dos archivos quedó cifrado con DPAPI por una versión anterior de la app (antes
de este cambio), la primera vez que se lea se descifra automáticamente y se reescribe en texto
plano en el mismo lugar — no hace falta ninguna acción manual para migrarlo.
