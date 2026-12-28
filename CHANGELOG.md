# Registro de cambios

Cambios de cada versión de Gestor de Firmas IPS, de la más reciente a la más antigua. El número
se define en `src/version.py` con el formato `MAYOR.MENOR.PARCHE`: mayor = obliga a todos a
actualizar, menor = funciones nuevas, parche = correcciones.

## 3.0.0 (pendiente de distribuir)

**Importante:** todos deben actualizar. Reemplaza la app y conserva tu carpeta `config`.

### Nuevo
- Las API keys, los usuarios y los roles están centralizados: los cambios de un administrador valen
  para todo el equipo desde el siguiente inicio de sesión.
- Cada usuario ve solo los clientes que tenga asignados. Los administradores ven todos.
- Queda registro de quién cambió cada usuario o cliente.

### Cambios
- Los históricos de KPIs y de Vuln. Management pasan a la carpeta central `BD_Apps`.
- "Ver histórico" descarga y abre el CSV o el Excel, sin pasar por el navegador.
- La app ya no guarda API keys en el equipo y borra las que dejó la versión anterior.
- Para iniciar sesión hace falta conexión con la configuración central.
- La carpeta de la app ya no incluye credenciales; en una instalación nueva las entrega el
  administrador.

## 2.1.0

**Importante:** todo el equipo debe actualizar a la vez. El histórico de KPIs compartido cambia de
formato la primera vez que esta versión lo guarda, y las versiones anteriores ya no podrán generar
las vistas del informe mensual.

### Nuevo
- Módulo **Informe mensual**: vistas del informe SWP generadas por cliente, con revisión de datos
  antes de generar e histórico de KPIs compartido en SharePoint.
- Módulo **Análisis Vuln. Management**: asigna y verifica reglas IPS a partir de un CSV, con
  histórico compartido.
- Módulo **Datos de Trend Micro**: consulta de equipos, reglas y grupos con filtros, búsqueda y
  exportación a Excel.
- Cierre de sesión desde la app.
- "Acerca de" incluye el enlace a la carpeta de OneDrive donde está la app.
- Aviso en la parte superior cuando hay una versión más nueva en la carpeta de la app.
- La versión aparece en las propiedades del `.exe` y en el `LEEME.txt`.

### Cambios
- Reporte de firmas: la columna `groupID` muestra la filial (BANCOLOMBIA, BAM o BAES) en lugar del
  número. En otros clientes muestra el nombre del grupo raíz.
- Al generar un archivo, Actividad muestra la ruta completa con enlaces para abrir el archivo o su
  carpeta. El Gestor de Firmas también lo avisa en una ventana.
- Los datos de Trend Micro siempre son del día. Si ya hay datos de hoy, la app pregunta si usarlos.
- Los reportes de firmas y de recomendaciones descargan los grupos automáticamente.

### Correcciones
- La columna "Grupo (Filial)" salía vacía cuando los grupos se leían del caché.

## 2.0.0 (2026-09-17)

- Primera versión en Flet, que reemplaza la app original en Tkinter: reportes de firmas y de
  recomendaciones IPS, gestión de clientes e inicio de sesión con código enviado al correo.
