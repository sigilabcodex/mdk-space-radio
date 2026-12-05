# Runbooks operativos

Este documento ofrece una puerta de entrada a procedimientos ya existentes y
consultas seguras. No autoriza por sí mismo una operación productiva.

## 1. Comprobación breve previa a una tarea

**Lectura:**

```sh
date --iso-8601=seconds
hostname
systemctl status swr-radio-green.service swr-radio.service icecast2.service --no-pager
systemctl status mediamtx.service mdk-youtube-relay.service nginx.service --no-pager
systemctl list-timers --all --no-pager
curl --fail --silent --show-error --max-time 3 http://127.0.0.1:8000/status-json.xsl \
  | jq -r '[.icestats.source] | flatten | map({listenurl, listeners, title})'
curl --fail --silent --show-error --max-time 3 http://127.0.0.1:9997/v3/paths/list \
  | jq -c '{items: [.items[] | {name, ready, tracks: (.tracks|keys)}]}'
```

Registrar timestamp, unidad, estado y resultado mínimo. No incluir credenciales,
tokens, cadenas de entorno ni URLs firmadas. Una discrepancia de mount, timer,
rol o propietario detiene la tarea dependiente.

## 2. Triage de Radio (solo lectura)

1. Confirmar ICECAST status local y mount real.
2. Confirmar `swr-radio-green`, `swr-radio`, `icecast2` con `systemctl status`.
3. Confirmar timer failover (`systemctl status mdk-archive-failover.timer`) y
   el rol esperado: no asumir que BLUE o GREEN son el productor actual solo por
   nombre/estado activo.
4. Comparar mount servido con el mount documentado en ficha de analytics y
   now-playing.
5. Si el proceso está activo sin mount, detener diagnóstico automático y usar
   revisión humana de logs/config con redacción.

**No hacer en triage:** `restart`, `stop`, `start`, `reload`, `kill`, invocar
comandos de cambio GREEN, alterar playlists o activar timer. El restart de
Liquidsoap interrumpe el source público según `docs/CATALOG-DEPLOY.md`.

## 3. Consultar MediaMTX local

```sh
curl --fail --silent --show-error --max-time 3 \
  http://127.0.0.1:9997/v3/paths/list | jq
```

La comprobación de referencia es `mdk-live` listo con tracks 0 y 1. Este dato
confirma publicación al path local, no emisión en YouTube. API remota requiere
OAuth y su propio procedimiento. No llamar operaciones HTTP de escritura.

## 4. Herramienta YouTube

Leer `docs/MDK-YOUTUBE-STATUS.md` y la ficha en `HERRAMIENTAS.md`. Antes de uso,
resolver propietario de `/var/lib/mdk-youtube` versus usuario efectivo. No
ejecutar status si la tarea no autoriza consulta a YouTube con OAuth. Para
operaciones de emisión, dry-run primero, validar la key de operación y estado
remoto, y respetar todas las confirmaciones exactas del documento. Nunca
reciclar claves o reintentar un resultado incierto sin reconciliar.

## 5. Publicar/rollback catálogo

Seguir íntegramente `docs/CATALOG-DEPLOY.md`. La publicación y rollback son
**escritura**; conservar backup timestamped. Verificar manifest y comportamiento
runtime, no solo archivos. No reiniciar Liquidsoap para arreglar un playlist
stale sin autorización separada y análisis del impacto en el mount.

## 6. Play history y analytics

- Los timers activos gestionan las ejecuciones periódicas. Primero inspeccionar
  `systemctl status` del timer/oneshot y freshness del artefacto.
- Mantener eventos inválidos en `failed/` para análisis; no borrar spool/SQLite.
- `--purge-days` y `--purge-older-than` en analytics son **destructivos** y no
  están programados. No usar en producción como reparación.
- `NULL` y freshness stale/unknown son estados legítimos; no falsificar cero.
- Ver `docs/PLAY-HISTORY.md` y `docs/LISTENER-ANALYTICS.md` para esquemas,
  diagnóstico, salidas y rollback de reportes.

## 7. Backups y recuperación

- Para catálogo, usar únicamente snapshots timestamped identificados y el
  comando del runbook canónico. Rollback reemplaza archivos activos.
- Las rutas `/opt/swr-radio/snapshots/` son evidencia de copias locales; no hay
  evidencia de restore probado ni copia fuera de host.
- No ejecutar `bin/mdk-radio-rescue-collect.sh` rutinariamente. Puede leer
  archivos secretos y manipula temporales; revisar/reemplazar su contrato en
  tarea propia antes de considerarlo herramienta segura general.
- No existe en este registro un procedimiento verificado de restore de
  Nextcloud/MariaDB, Hestia, nginx, DNS, firewall o VPS completo.

## Clasificación de cambios

| Clase | Ejemplo | Requisito |
|---|---|---|
| Lectura | `systemctl status`, GET Icecast/MediaMTX, `stat` de ruta | Registrar fecha y alcance; evitar filtrar logs/config con secretos |
| Escritura | deploy, generar JSON, consumer DB, comando Liquidsoap de cambio | Autorización de la tarea; backup/estado previo; validación y rollback |
| Reinicio | `systemctl restart` | Riesgo de corte: aprobación explícita y plan de continuidad/rollback |
| Migración | esquema SQLite/catálogo o datos | Backup verificable, ventana, preflight, validación y procedimiento de vuelta |
| Destructivo | purge, borrar spool/snapshots, finish broadcast | Confirmación precisa del objeto/alcance; preservar evidencia antes |
