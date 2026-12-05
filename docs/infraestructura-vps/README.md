# Registro canónico de infraestructura MDK

**Estado:** reconciliado con lectura del VPS el 2026-11-30 (America/New_York).
**Autoridad:** este directorio documenta el VPS que aloja MDK Space Radio y
relaciona la documentación especializada existente. No sustituye contratos,
runbooks de despliegue ni documentación de cada producto.

## Regla de uso

Antes de operar sobre el VPS, leer este índice y la ficha específica. La ficha
describe lo verificado; el runtime puede cambiar, por lo que se debe ejecutar
su comprobación breve antes de una operación. Si runtime y documentación
discrepan, detener la operación dependiente y registrar la discrepancia. No
corregir automáticamente el host ni asumir que una receta histórica sigue
vigente.

## Índice

| Documento | Contenido |
|---|---|
| [Inventario reconciliado](INVENTARIO.md) | Sistema, servicios, endpoints, estados, ubicaciones, verificación y discrepancias |
| [Arquitectura y dependencias](ARQUITECTURA.md) | Flujos Radio, YouTube, estadísticas, web y administración |
| [Fichas de herramientas](HERRAMIENTAS.md) | Contratos, consultas seguras, entradas/salidas, límites y procedimientos existentes |
| [Runbooks](RUNBOOKS.md) | Inspecciones habituales y referencias a procedimientos autorizados |
| [Gobernanza](GOBERNANZA.md) | Reglas de actualización, secretos, cambios y experimentos |

## Registro local relacionado

- Radio y catálogo: `README.md`, `docs/CATALOG-DEPLOY.md`,
  `docs/GREEN-LIQUIDSOAP.md`, `docs/STATUS-v3.6.md`.
- Historial y audiencia: `docs/PLAY-HISTORY.md`,
  `docs/LISTENER-ANALYTICS.md`, `docs/STATS-2.0-AUDIT-PROPOSAL.md`.
- YouTube: `docs/MDK-YOUTUBE-STATUS.md`.
- Atlas: documentos `docs/ATLAS-*`, staging y contratos. Los documentos de
  preparación describen candidatos, no prueban despliegue en el VPS.
- Operación de radio histórica: `docs/SYNC-AUDIT-20260718.md` y
  `docs/SYNC-OPERATIONAL-FIX-20260719.md`; son evidencia histórica, no un
  runbook general vigente.
- Handover del camino audiovisual y su laboratorio:
  `experimental/mdk_terminal_backup/HANDOFF.md`. Describe OBS → MediaMTX →
  relay → YouTube y distingue observaciones anteriores de valores no
  corroborados. Los handovers guardan contexto/cambios puntuales; este registro
  es el índice transversal y resume el estado reconciliado.
- Publicación Stats 2.0: `web/stats/preview-stats-2.0/candidate/PREDEPLOY-CONTROLLED.md`;
  Alpha Atlas: `docs/ATLAS-ALPHA1-PREPARATION.md` y
  `docs/ATLAS-GITHUB-CICD-ALPHA1.md`. Son evidencia de candidatos, no inventario
  de producción.

## Alcance y evidencia

El inventario se obtuvo desde el host `MDK` mediante consultas no modificantes:
`uname`, `/etc/os-release`, `nproc`, `free`, `df`, `systemctl list-units`,
`systemctl list-timers`, `systemctl show`, `systemctl status`, `ss -lntup`,
`tailscale status`, `stat` limitado a rutas y permisos, y GET locales a Icecast
y MediaMTX. No se leyeron valores de secretos, ni se iniciaron, detuvieron,
recargaron o reconfiguraron servicios. Las consultas privilegiadas se
autorizaron para lectura. No se ejecutó la consulta de estado integral de
YouTube porque esa ruta lee credenciales OAuth y consulta la API externa.

Los estados volátiles reflejan el instante de verificación, no una garantía de
disponibilidad continua. La superficie Git estaba ya muy modificada antes de
esta documentación; ver [estado de cambios](GOBERNANZA.md).
