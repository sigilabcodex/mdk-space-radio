# Arquitectura y dependencias

Diagrama basado en documentación versionada y comprobaciones locales del
2026-11-30. Flechas indican datos/señal; no representan garantía de salud.

```mermaid
flowchart LR
  Catalog[Catálogo Git: radio-manifest.json] --> Deploy[deploy-catalog.py]
  Deploy --> Runtime[Manifest, playlist y mapas en /opt/swr-radio]
  Runtime -. rollback/rol de salida no revalidado .-> LSBlue[Liquidsoap BLUE: swr-radio.service]
  Runtime --> LSGreen[Liquidsoap GREEN: swr-radio-green.service]
  LSGreen -->|audio mount /green-test.mp3| Icecast[Icecast :8000]
  LSBlue -. output not revalidated .-> Icecast
  Icecast --> PublicRadio[nginx / Radio pública]
  Icecast --> NowPlaying[update-now-playing cada ~10 s]
  NowPlaying --> PublicJSON[now-playing.json]
  LSGreen --> Spool[play-history-spool]
  Spool --> Consumer[play-history-consumer.timer]
  Consumer --> PlayDB[(play-history.sqlite3)]
  PlayDB --> Report[play-report.timer]
  Report --> PublicStats[/stats/index.html + stats.json/]
  Icecast --> Sampler[listener-analytics.timer]
  Sampler --> AnalyticsDB[(analytics.sqlite3)]
  AnalyticsDB --> Export[listener-analytics.json]
  OBS[OBS, proceso audiovisual externo] -->|RTMP| MediaMTX[MediaMTX :19350; API :9997]
  MediaMTX --> LivePath[mdk-live listo, 2 tracks observados]
  LivePath --> Relay[mdk-youtube-relay.service]
  Relay --> YouTube[YouTube Live, estado remoto no consultado]
  Hestia[Administración Hestia, servicio independiente]
  Jamulus[Jamulus headless, servicio independiente]
```

## Límites de servicio

- Radio e Icecast son servicios distintos. Un Liquidsoap conectado publica un
  source mount a Icecast; la presencia del proceso no prueba mount activo.
- BLUE y GREEN son procesos Liquidsoap independientes. GREEN selecciona
  playlists remotas/locales dentro del proceso, publica audio por su salida
  Icecast `/green-test.mp3`, expone control Unix privado y emite eventos de
  historial. No controla BLUE/Icecast y no tiene watchdog archive activo.
  BLUE (`swr-radio.service`) ejecuta otra configuración y queda como servicio
  de rollback según el registro; no se le atribuye el mount actual ni play
  history. Ambos estaban activos, pero el estado activo por sí solo no acredita
  qué unidad originó cada mount.
- Icecast sirve audio/mounts y contadores agregados de oyentes. No es el relay
  de YouTube ni recibe la señal audiovisual de OBS según el handover revisado.
- El timer `mdk-archive-failover.timer` estaba deshabilitado. No hay watchdog de
  failover confirmado activo; no confundir el relay de YouTube con ese watchdog.
- OBS → MediaMTX → relay → YouTube es el camino audiovisual separado de
  Liquidsoap/Icecast. MediaMTX entrega el path `mdk-live`; el servicio relay está
  activo, pero el handover dice que sus argumentos efectivos no pudieron
  corroborarse. La API local dio `mdk-live ready=true`, tracks 0 y 1; esta
  captura no registró sus tipos. El handover refiere una observación previa de
  audio y video, que no establece el runtime actual. El estado del stream y
  broadcasts remotos no se consultó.
- Play History cuenta inicios de pista observados por callback GREEN; no es un
  contador de oyentes. Analytics consulta contadores agregados por mount y no
  representa personas únicas. Contratos en `docs/PLAY-HISTORY.md` y
  `docs/LISTENER-ANALYTICS.md`.
- Stats 2.0 y Atlas releases/candidatos son desarrollo/preview según los
  handovers; no hay publicación confirmada. El reporte legacy y listener
  analytics tienen productores/timers separados que apuntan al docroot público.
- Jamulus, Hestia, Nextcloud y servicios generales del host tienen límites de
  seguridad/propiedad separados; no se deben reiniciar como efecto lateral de
  una tarea de radio.

## Dependencias y fallos visibles

| Camino | Dependencias | Fallo que puede observarse | Respuesta documentada |
|---|---|---|---|
| Radio pública | Liquidsoap seleccionado → Icecast → nginx/red pública | Proceso activo sin source mount; Icecast sin mount; playlist de runtime obsoleta | GET de status Icecast y revisión runtime; el reinicio de Liquidsoap interrumpe stream. Runbook de catálogo advierte el incidente `reload_mode=watch`. |
| Now playing | Icecast status + mapa de playlist/catalog → updater → JSON | Endpoint antiguo, ID no resuelto o JSON desactualizado | Comparar edad/salida con Icecast; no inferir historial. |
| Stats | Callback GREEN → spool → consumer timer → SQLite → report timer → archivos públicos | Spool acumulado/invalid; base ocupada; report stale | Revisar timers/último resultado sin editar DB; conservar spool y DB. |
| Audience analytics | Icecast local JSON → sampler timer → SQLite → export | Mount ausente produce `missing_mount`; timeout produce dato desconocido | Tratar `NULL`/freshness como unknown; nunca traducir a cero. |
| Relay YouTube | OBS/señal externa → MediaMTX `mdk-live` → relay → YouTube | Servicio relay activo sin path listo o sin tracks | Consultar MediaMTX; la salud remota de YouTube requiere CLI y OAuth y no se incluyó en inspección segura. |
| Administrador web | nginx, PHP-FPM, MariaDB/Hestia | Certbot failed observado; vhosts no inspeccionados | Revisar con runbook separado, sin cambios aquí. |

## Contratos existentes

- `contracts/CONTRACT-1.1.0.md`: contrato público de catálogo.
- `contracts/SNAPSHOT-1.1.0.md` y `contracts/MEDIA-MANIFEST-1.0.0.md`:
  contratos Atlas y snapshot/media asociados.
- Contrato JSON now-playing: implementado en `bin/update-now-playing.py` y
  consumido por frontend. Confirmar versión concreta del archivo desplegado.
- Eventos de historial: JSON con `event_uid`, `track_id`, `started_at`,
  `observed_at`, `detection_source`; detalle y semántica en `docs/PLAY-HISTORY.md`.
- Listener analytics: SQLite agregado y JSON con unknown/freshness; ver
  `docs/LISTENER-ANALYTICS.md`.
- YouTube CLI: estados por componente (`ok`, `degraded`, `down`, `unknown`) y
  freshness; operaciones con dry-run por defecto y confirmaciones explícitas.
  Contrato completo en `docs/MDK-YOUTUBE-STATUS.md`; estado API no verificado.
- Tiempo: host `America/New_York`; journal/systemd enseña hora local. Los
  generadores MDK y el API YouTube usan timestamps UTC; `--start-at` necesita
  zona/offset explícitos y se normaliza a UTC. No hay calendario editorial
  mexicano autoritativo en el registro. El mensaje Jamulus `Sunday at 9:00 AM
  (UTC-6)` no debe reutilizarse como horario editorial.
