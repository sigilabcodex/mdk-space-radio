# Fichas de herramientas operativas

Clasificación de ejemplos: **lectura** no altera estado; **escritura** cambia
archivos/datos; **reinicio** afecta procesos; **destructivo** elimina o invalida
datos. Ejecutar un comando de escritura solo con autorización del procedimiento
correspondiente.

## Comprobaciones locales seguras

```sh
hostname
uname -a
cat /etc/os-release
nproc
free -h
df -h /
systemctl status swr-radio-green.service swr-radio.service icecast2.service --no-pager
systemctl status mediamtx.service mdk-youtube-relay.service nginx.service --no-pager
systemctl list-timers --all --no-pager
ss -lntup
tailscale status --peers=false
curl --fail --silent --show-error --max-time 3 \
  http://127.0.0.1:8000/status-json.xsl | jq -r \
  '[.icestats.source] | flatten | map({listenurl, listeners, title})'
curl --fail --silent --show-error --max-time 3 \
  http://127.0.0.1:9997/v3/paths/list | jq -c \
  '{items: [.items[] | {name, ready, tracks: (.tracks|keys)}]}'
```

Los dos últimos comandos son GET locales observados como funcionales. La API
MediaMTX está ligada a loopback. No enviar peticiones POST/PUT/DELETE ni llamar
endpoints de administración. `systemctl status` puede mostrar logs recientes;
no copiar salida que contenga secretos.

## CLI `/opt/swr-radio/bin/mdk-youtube.py`

- **Propósito:** planear y controlar operaciones de emisión YouTube asociadas a
  un broadcast registrado, con un estado local de operación y MediaMTX.
- **Python:** `/opt/mdk-youtube-venv/bin/python`; el doc existente usa
  `python3 bin/mdk-youtube.py`. Las librerías Google se esperan en el venv.
- **OAuth:** `/etc/mdk-youtube/token.json`; no ejecutar `cat`, `env`, `systemctl
  cat` ni imprimir valores. Status consulta YouTube y accede a OAuth; por ello
  no se considera inventario local libre de secretos.
- **Estado/lock:** `/var/lib/mdk-youtube`; el código exige directorio propio
  para usuario efectivo y privacidad 0700; archivos state/lock privados 0600.
  Runtime observado `root:root 0700`. Esto es compatible con ejecutar como
  root; el registro no documenta que esa elevación sea intencional. Los ejemplos
  canónicos no usan `sudo`; no existe unidad del CLI. La sesión sandbox bloqueó
  `sudo` y no permite inferir el sudoers del host. Confirmar el UID operativo
  con el responsable antes de usarlo; no cambiar permisos para que coincida.
- **Dependencias:** `mediamtx.service`, `mdk-youtube-relay.service`, API local
  `127.0.0.1:9997`, OAuth/YouTube Data API.
- **Entradas/salidas:** argumentos CLI y key de operación; imprime plan/estado;
  persistencia atómica en estado local para operaciones ejecutadas.
- **Consultas:** `python3 bin/mdk-youtube.py --help` (leer código local, sin API);
  `status` es remoto/credencial y no fue ejecutado. `prepare` sin `--execute`
  produce dry run según ficha dedicada.
- **Escritura:** prepare/start/metadata/publish/finish/adopt/rotate con sus
  flags de ejecución y confirmación cambian estado local y/o YouTube. La
  rotación puede finalizar una emisión y publicar otra. No utilizar sin
  revisión explícita del runbook y autorización del dueño de la emisión.
- **Fallo/recuperación:** incertidumbres se concilian por lectura remota y key
  idempotente; no reintentar ciegamente. Ver `docs/MDK-YOUTUBE-STATUS.md`.
- **Última verificación:** archivos, permisos (salvo stat del token), unidad y
  path MediaMTX consultados el 2026-11-30; API YouTube no verificada.

## Relay audiovisual YouTube

- **Flujo:** OBS envía RTMP al path `mdk-live` de MediaMTX;
  `mdk-youtube-relay.service` remite la señal audiovisual a YouTube. Es
  independiente de GREEN/BLUE → Icecast, que es el flujo de radio de audio.
- **Runtime:** unidad activa desde 2026-11-29 21:47 EST; `UnitFileState=disabled`,
  `Restart=always`, `RestartSec=5s`; usuario `mediamtx`; ejecutable
  `/usr/local/bin/mdk-youtube-relay`. MediaMTX `mdk-live` reportó listo con dos
  tracks al consultar.
- **Interpretación:** `disabled` significa que no está habilitado por el
  mecanismo normal de arranque al boot, pero no explica por qué está corriendo
  ahora. `Restart=always` gobierna el reintento cuando el proceso termina bajo
  ese servicio; no es política de boot. Inicio manual, dependencias externas y
  cambios de enablement no fueron investigados.
- **Política:** no habilitar/deshabilitar ni reiniciar por esta ficha. Confirmar
  con el responsable si debe iniciar en boot y registrar el mecanismo deseado.
- **Límite:** el handover de noviembre dice que flags efectivos del relay y
  protocolo de salida no se corroboraron desde el ejecutable protegido. No
  inferir transcodificación, reconexión ni continuidad audiovisual por estado
  `active`; consulta YouTube requiere OAuth.

## Publicación web: Stats 2.0 y Atlas

- Stats 2.0 está en `web/stats/preview-stats-2.0/` como prototipo/candidato.
  `candidate/PREDEPLOY-CONTROLLED.md` afirma que no cambió archivos públicos ni
  ejecutó deploy. Los timers productivos que generan el reporte legacy y
  analytics son distintos de la interfaz candidata. No se verificó cuál HTML
  o versión se sirve hoy por la URL pública.
- Atlas tiene paquetes Alpha y handovers de staging; el documento
  `docs/ATLAS-ALPHA1-PREPARATION.md` dice “not published”, y
  `docs/ATLAS-GITHUB-CICD-ALPHA1.md` deja pendiente el destino/provider. Los
  artefactos no prueban publicación. No registrar Atlas como producción sin
  evidencia de host, docroot y HTTP.

## Radio, catálogo y failover

| Herramienta | Contrato y riesgo |
|---|---|
| `bin/deploy-catalog.py` | Valida manifest, genera mapas/listas, snapshots y publica. `deploy` y `rollback` son **escritura**. Readme operativo en `docs/CATALOG-DEPLOY.md`; no ejecutar como consulta. |
| `bin/archive-failover.py` | Control de playlist y transición; timer instalado pero disabled. La documentación advierte que el reload `watch` no garantizó cambio en runtime y el restart interrumpe Icecast. No habilitar ni ejecutar por inferencia. |
| `bin/update-now-playing.py` | Producción activa cada ~10 s. Leer salida JSON pública y status de Icecast; invocarlo directamente puede escribir JSON, no es lectura pura. |
| `bin/record-play-history.py` | Consume spool y escribe SQLite; `--consume-spool`/`--retry-failed` son **escritura**; no editar SQLite manualmente. Contrato `docs/PLAY-HISTORY.md`. |
| `bin/sample-listener-analytics.py` | Inserta snapshot SQLite; ejecutar es **escritura**, aunque no cambie configuración; purge days/older-than es **destructivo**. Timer activo; ver `docs/LISTENER-ANALYTICS.md`. |
| `bin/generate-play-report.py`, `bin/generate-listener-analytics.py` | Reemplazan atómicamente artefactos; son **escritura**. Usar rutas temporales en desarrollo. |
| GREEN socket | Socket privado `/run/swr-radio-green/control.sock`, mode 0600 según ficha fuente. `failover.status` es consulta; `failover.remote/local` cambia fuente en proceso. No invocar sin permiso operativo separado. |

## Rescate, respaldo y auditoría

- `bin/mdk-radio-rescue-collect.sh`: no usar como consulta rutinaria. Requiere
  root, crea/elimina temp en `/tmp`, inspecciona XML y Liquidsoap privados y
  contiene comparación de contraseña que no imprime el valor pero sí lo lee.
- `/opt/swr-radio/snapshots/`: snapshots locales existentes. Su presencia no
  prueba backups externos ni éxito de restore.
- Rollback de catálogo existe en `docs/CATALOG-DEPLOY.md`; es escritura sobre
  producción y debe identificar el snapshot exacto.
- Recuperación de bases, Hestia, Nextcloud, MariaDB, nginx, DNS, firewall y
  sistema operativo: no hay en el repo un runbook confirmado por prueba de
  restore. No improvisar pasos ni llamar un backup “verificado”.

## Inventario automatizado de diferencias

No se encontró una herramienta dedicada que compare un snapshot de runtime con
este registro. El recolector de rescate no es adecuado como base directa por sus
efectos temporales y acceso a configuración privada.

Propuesta: un script puntual, ejecutable manualmente como lectura, que emita un
reporte JSON/Markdown fechado con SO, recursos, estados de unidades allowlist,
timers, listeners/puertos, existencia y permisos de rutas allowlist y dos GET
locales. Compararía solo campos no secretos del inventario versionado y
marcaría `coincide`, `difiere` o `no comprobado`; jamás modificaría runtime,
documentación ni archivos del host. No instalar daemon/cron ni leer config
completa, entorno, argumentos sensibles o bases. Implementarlo como cambio
separado de documentación/control operativo, tras acordar allowlist de servicios
y campos públicos.
