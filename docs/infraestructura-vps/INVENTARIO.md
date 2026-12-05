# Inventario reconciliado del VPS

**Verificado:** 2026-11-30, America/New_York. Las unidades y endpoints se
consultaron en runtime; rutas de configuración se documentan sin copiar su
contenido sensible.

## Host

| Campo | Evidencia observada |
|---|---|
| Hostname | `MDK` |
| SO | Ubuntu 24.04.4 LTS, Noble |
| Kernel | Linux 6.8.0-147-lowlatency, x86_64 |
| CPU | 3 procesadores visibles |
| RAM | 3.8 GiB total; 2.0 GiB disponible al consultar |
| Swap | 3.0 GiB total; 2.1 GiB disponible |
| Raíz | 72 GiB, 53 GiB usados, 20 GiB disponibles (74%) |
| Verificación | `uname -a`, `cat /etc/os-release`, `nproc`, `free -h`, `df -h /` |

### Relojes y zonas horarias

- `/etc/localtime` resolvió a `America/New_York`; `date` devolvió `EST -0500`
  el 2026-11-30. La zona cambia con DST; no fijar ese offset para todo el año.
- `systemctl`/journald mostró timestamps locales con `EST`. Los generadores
  MDK revisados emiten timestamps de máquina UTC (`Z`); los reportes web pueden
  formatear datos para el navegador.
- `mdk-youtube --start-at` exige ISO-8601 con zona y normaliza a UTC; si se
  omite, la herramienta programa “ahora + 15 minutos”. No hay calendario
  editorial recurrente de México documentado.
- `jamulus-headless.service` contiene el texto “Sunday at 9:00 AM (UTC-6)”. Es
  un mensaje de bienvenida, no evidencia de horario editorial de YouTube ni de
  una regla de calendario asociada a `America/Mexico_City`.

## Servicios MDK y dependencias directas

`active` significa estado de systemd observado; en oneshot, `inactive` después
de una ejecución exitosa es esperado. No implica por sí solo salud funcional.

| ID / unidad | Propósito y estado observado | Código/configuración y contrato |
|---|---|---|
| Radio BLUE / `swr-radio.service` | Activo, habilitado; Liquidsoap PID observado. Servicio histórico/rollback según docs | `/opt/swr-radio/swr-radio.liq`; salida Icecast tradicional documentada históricamente. Mantener separado de GREEN. |
| Radio GREEN / `swr-radio-green.service` | Activo desde 2026-11-18, habilitado; corre Liquidsoap. La descripción de unidad dice “staging producer”, pero la fuente pública de Icecast observada es `/green-test.mp3` | `/opt/swr-radio/liquidsoap/swr-radio-green.liq`; control `/run/swr-radio-green/control.sock`; play history por spool. Ficha: `docs/GREEN-LIQUIDSOAP.md`. |
| Icecast / `icecast2.service` | Activo (unidad SysV generada) | Configuración privada `/etc/icecast2/icecast.xml`; puerto TCP 8000 observado. GET `http://127.0.0.1:8000/status-json.xsl` produjo fuente `/green-test.mp3`, 4 oyentes y título en ese instante. No leer secretos de configuración. |
| MediaMTX / `mediamtx.service` | Activo, habilitado | Binario `/usr/local/bin/mediamtx`, config `/opt/mediamtx/mediamtx.yml`; API local TCP 9997 y HLS/local TCP 8085 observados. GET a `/v3/paths/list` en `127.0.0.1:9997` mostró path `mdk-live` listo con tracks 0 y 1. |
| Relay YouTube / `mdk-youtube-relay.service` | Activo desde 2026-11-29 21:47 EST; `UnitFileState=disabled`; `Restart=always`, `RestartSec=5s` | Ejecuta `/usr/local/bin/mdk-youtube-relay` como `mediamtx`; depende de MediaMTX `mdk-live`. El estado activo no revela cómo se inició; no modificar su política. |
| Now playing / `mdk-now-playing.service` | Activo, habilitado | Ejecuta `/opt/swr-radio/bin/update-now-playing.py` en bucle cada ~10 s como `diego`; genera el contrato público now-playing documentado en el repo. |
| Analytics / `mdk-listener-analytics.timer` | Timer activo/habilitado; servicio oneshot inactivo tras salida 0 | Cada minuto, consulta Icecast local, monta `/green-test.mp3`, escribe `/opt/swr-radio/data/analytics.sqlite3` y exporta JSON público. Fuente `systemd/mdk-listener-analytics.*`. |
| Play history consumer / `.timer` | Timer activo/habilitado; servicio oneshot inactivo tras salida 0 | Lee spool y escribe SQLite; entrada `/opt/swr-radio/cache/play-history-spool/`; fuente `systemd/mdk-play-history-consumer.*`. |
| Play report / `.timer` | Timer activo/habilitado; servicio oneshot inactivo tras salida 0 | Intervalo observado de 5 min; genera `/stats/index.html` y `/stats/stats.json`. Fuente `systemd/mdk-play-report.*`. |
| Archive failover / `mdk-archive-failover.timer` | Timer inactivo y deshabilitado; servicio estático | No hay watchdog de failover activo. `bin/archive-failover.py` existe; no inferir que `watch` cambie correctamente el runtime. `docs/CATALOG-DEPLOY.md` documenta riesgo de reinicio. |

### Contrato Radio observado

- Icecast escucha TCP `0.0.0.0:8000`; el mount seleccionado actualmente por
  now-playing/analytics es `/green-test.mp3`.
- GET de Icecast al momento de consulta: 4 oyentes, un título de pista.
- Liquidsoap GREEN y BLUE estaban ambos `active`; los documentos describen
  GREEN como productor público y BLUE como rollback, pero debe confirmarse
  operacionalmente qué unidad aporta cada mount antes de cualquier cambio.
- GREEN produce audio para Icecast. El handover consultado describe el camino
  audiovisual independiente OBS → MediaMTX → relay → YouTube; no muestra una
  dependencia de Liquidsoap/Icecast.
- Los reinicios de Liquidsoap interrumpieron históricamente el mount; no son un
  paso rutinario de failover. Ver `docs/CATALOG-DEPLOY.md` y `docs/STATUS-v3.6.md`.

## Herramienta YouTube

| Campo | Resultado |
|---|---|
| CLI | `/opt/swr-radio/bin/mdk-youtube.py`, archivo `diego:diego`, modo 664; invocación Python explícita |
| Entorno | `/opt/mdk-youtube-venv/bin/python` existe como enlace ejecutable; entorno raíz `root:root`, modo 755 |
| Estado | `/var/lib/mdk-youtube` existe `root:root`, modo 700 |
| Credencial | Ruta referida por el código: `/etc/mdk-youtube/token.json`; directorio `/etc/mdk-youtube` `root:root`, modo 700. El archivo no se pudo inspeccionar como usuario actual; contenido no accedido |
| Unidades que el código consulta | `mediamtx.service`, `mdk-youtube-relay.service`; no existe `mdk-youtube.service` ni `mdk-youtube-watchdog.service` |
| Runtime MediaMTX | API local `http://127.0.0.1:9997`; `mdk-live` listo y 2 tracks al consultar |
| Estado API YouTube | **No comprobado** en esta reconciliación para evitar leer OAuth y hacer consulta externa |

Contexto de ejecución privilegiada: `docs/MDK-YOUTUBE-STATUS.md` da ejemplos
`python3 bin/mdk-youtube.py ...`, sin `sudo`; el código exige que el estado
pertenezca al UID efectivo. Runtime muestra `/var/lib/mdk-youtube` como
`root:root 0700`, compatible con una invocación efectiva como root, pero eso no
prueba que sea intencional. No existe unidad systemd del CLI ni se encontró
instrucción de sudo en los handovers consultados. Esta sesión bloquea `sudo`
por restricciones del contenedor (`no new privileges` y metadatos de
`sudo.conf` del sandbox), lo cual no describe el sudoers del VPS. No se pudo
verificar la política sudoers completa. No se probó el CLI, no se accedió al
token ni se modificaron propietarios. Antes de operar, confirmar con el responsable
si la invocación prevista es root (compatible con el estado actual) o `diego`
(incompatible con el owner/mode observado). No clasificar esto como fallo de
permisos ni configuración intencional hasta confirmarlo.

## Web, administración y servicios relacionados

| Componente | Estado/huella observada | Límite de evidencia |
|---|---|---|
| nginx | Activo, habilitado; TCP 80/443 escuchan en IPv4 `45.42.40.1`; también 8080/8443 en esa IP | No se inspeccionó configuración ni virtual hosts. |
| Hestia | `hestia.service` activo; TCP 8443 y 2083 en escucha | No se inspeccionó configuración, certificados o dominios. |
| Apache/PHP/MariaDB | apache2, PHP 8.1–8.4 y MariaDB 11.4 activos; MariaDB solo en localhost:3306 | Son parte del host administrado; no se atribuye una aplicación concreta sin revisar vhosts. |
| Nextcloud | No se encontró unidad `nextcloud.service` | Puede ejecutarse bajo web/PHP; instalación y estado de aplicación no verificados. |
| Atlas | Alpha 1 y otras variantes son paquetes/candidatos; handovers de preparación dicen que no se desplegaron y que proveedor/docroot quedaron pendientes | **Sin evidencia de publicación** en VPS ni en otro destino; no registrarlo como producción. El handover E1.5 prepara una integración en la Radio publicada, no acredita una publicación del sitio Atlas. |
| Stats 2.0 | Prototype/candidato en `web/stats/preview-stats-2.0/`; `candidate/PREDEPLOY-CONTROLLED.md` afirma que no publicó ni cambió HTML/plantilla públicos | **Interfaz candidata/no desplegada según el acta.** Los timers legacy/analytics generan archivos en el docroot público configurado, pero no se consultó ahora la URL pública ni se identificó la versión servida. |
| Jamulus | `jamulus-headless.service` activo/habilitado; unidad usa `--norecord`; TCP 9983 y UDP 22124 observados | Servicio y contrato de audio en unidad runtime; no se cambió grabación. `jamulus-toggle-recording.service` estático/inactivo. Su banner anuncia sesiones dominicales a 09:00 UTC-6; no establece horario editorial. |

## Red y administración

- `tailscaled` activo; `tailscale status --peers=false` mostró el nodo `mdk`
  conectado con dirección Tailscale `100.109.72.97`. No se modificó ACL, DNS,
  rutas, interfaz o firewall.
- SSH escucha TCP 22. La ruta de administración permitida, ACL y exposición
  externa no se verificaron.
- DNS local escucha TCP/UDP 53. BIND `named.service` activo.
- Puertos Icecast/MediaMTX/Jamulus se recogen arriba. Inventario de sockets
  observado con `ss -lntup`; esta lista es instantánea, no contrato firewall.

## Backups, recuperación y utilidades

- Existen snapshots bajo `/opt/swr-radio/snapshots/`: `catalog-deploy`,
  `static-assets`, `frontend-v36`, `web-deploy`, `runtime`, entre otros. Esto
  confirma presencia de snapshots locales, no backup remoto ni restaurabilidad.
- Runbook de catálogo y rollback: `docs/CATALOG-DEPLOY.md`; helper
  `bin/deploy-catalog.py`. `rollback` es **escritura** y restaura archivos.
- `bin/mdk-radio-rescue-collect.sh` es un recolector privilegiado. No se
  recomienda como inventario estándar: crea y borra temporales, lee configs
  privadas y contiene una comprobación booleana que compara credenciales. No
  se ejecutó durante esta misión.
- `bin/audit-sync-timeline.py` es herramienta de diagnóstico de código; su
  contrato y efectos sobre fuentes deben revisarse antes de ejecutar.
- No se verificó un sistema de backup de bases de datos/Nextcloud ni una
  recuperación fuera del VPS.

## Discrepancias y pendientes de comprobación

1. La descripción de GREEN dice “staging”; `/green-test.mp3` estaba activo y
   con listeners. El rol productivo está documentado, pero el rótulo de unidad
   quedó desalineado.
2. GREEN y BLUE activos simultáneamente. Confirmar rol de producción y rollback
   de cada unidad/mount usando evidencia de salida por unidad antes de cambios.
3. Relay YouTube está activo aunque `disabled` para arranque al boot; tiene
   `Restart=always`, 5 s. Se desconoce el mecanismo de inicio actual y si el
   estado disabled es intencional.
4. El contexto efectivo de ejecución del CLI YouTube no está documentado: el
   estado es `root:root 0700`, mientras el código valida el UID efectivo. La
   ruta del token está protegida y no fue leída.
5. No se comprobó estado remoto de YouTube, contenido del token, emisión en
   vivo, ni estadísticas de canal.
6. No se consultaron bases de datos, históricos/journal, reglas de firewall,
   ACLs completas, contenido de configuraciones privadas o backup remoto.
7. Nextcloud, publicación Atlas (sin evidencia afirmativa), contenido/versiones
   de artefactos públicos Stats 2.0 y versiones concretas de Liquidsoap/nginx/
   MediaMTX no se verificaron más allá de proceso/unidad/ruta observados.
8. Certbot aparece en estado `failed`; no se inspeccionó causa ni validez TLS.
9. El árbol de trabajo Git tiene cambios previos extensos; los archivos locales
   y remotos pueden diferir. No se intentó reconciliar deployments desde Git.
10. No se encontró calendario editorial recurrente de México. El horario UTC-6
    de Jamulus es solo texto de bienvenida; YouTube requiere zona explícita por
    operación.
