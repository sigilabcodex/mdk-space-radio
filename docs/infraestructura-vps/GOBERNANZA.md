# Gobernanza del registro

## Mantenimiento

1. Todo despliegue de componente actualiza su ficha en este índice y su
   documentación especializada en el mismo cambio.
2. Todo cambio de servicio registra configuración/ruta afectada sin secretos,
   dependencia, validación posterior, fecha, responsable, rollback probado o
   razón por la que no se probó.
3. Una herramienta nueva recibe ID, propósito, propietario, permisos, entradas,
   salidas, servicios/endpoints, datos sensibles, consultas, escrituras, fallos,
   respaldo y clasificación prod/staging/lab antes de entrar al flujo operativo.
4. Retirados quedan como históricos con fecha; no se borran del mapa de
   dependencias hasta verificar consumidores y rollback.
5. Staging, preview, laboratorio y propuestas se etiquetan como tales y no se
   elevan a producción sin evidencia de publicación y smoke check.
6. Runtime que no coincide con la documentación genera aviso en el registro;
   este repositorio no ejecuta autocorrecciones.
7. En cada verificación registrar hora y método. Estados volátiles requieren
   consulta breve antes de una operación sensible.
8. No guardar secretos, tokens, valores de entorno, contraseñas, material OAuth,
   claves privadas ni volcados completos de configuración. Guardar solo ruta,
   propietario, modo y método de verificación cuando esté autorizado.

## Revisión por cambio

Antes de fusionar una modificación operativa, revisar:

- ¿Se añadió/retiró/renombró servicio, timer, puerto, endpoint o dependencia?
- ¿Cambió contrato de entrada/salida o ubicación de estado/backup?
- ¿Está claro qué comandos son lectura, escritura, reinicio, migración o
  destructivos?
- ¿Quedaron claros owner, permisos, secretos, validación, fallo y rollback?
- ¿Se probó una restauración/rollback o se marcó explícitamente “no probado”?
- ¿Se separaron producción, staging y laboratorios?
- ¿El inventario automatizado, si se usa, reporta la discrepancia sin cambiar
  runtime ni documentación?

## Estado Git de la misión

Antes de editar ya existían cambios staged/unstaged y numerosos archivos
untracked en la rama `codex/atlas-alpha1-prep-20261120`, incluyendo documentos
de `docs/`, unidades, código y artefactos. Se preservaron sin checkout, reset,
stash, stage ni commit. La misión añadió solo Markdown bajo
`docs/infraestructura-vps/`. Validar el estado final exclusivamente con:

```sh
git status --short --untracked-files=all -- docs/infraestructura-vps
git diff --no-index /dev/null docs/infraestructura-vps/README.md
```

El primer comando debe mostrar los seis documentos nuevos como untracked; no
usar `git add` en esta misión. No se ejecutaron tests porque el entregable es
documentación y no se solicitó test.

### Propuesta de commit (no ejecutada)

Mensaje propuesto: `docs: add canonical MDK VPS infrastructure registry`.
La lista de paths sería exactamente:

```sh
git add -- \
  docs/infraestructura-vps/README.md \
  docs/infraestructura-vps/INVENTARIO.md \
  docs/infraestructura-vps/ARQUITECTURA.md \
  docs/infraestructura-vps/HERRAMIENTAS.md \
  docs/infraestructura-vps/RUNBOOKS.md \
  docs/infraestructura-vps/GOBERNANZA.md
git diff --cached --name-only
git commit -m "docs: add canonical MDK VPS infrastructure registry"
```

No se hizo stage ni commit: el índice enlaza evidencia de handovers que siguen
untracked (incluidos `docs/MDK-YOUTUBE-STATUS.md`, `docs/GREEN-LIQUIDSOAP.md`,
el handover Stats 2.0, Atlas y audiovisual). Un commit de solo los seis
documentos guardaría conclusiones cuyos respaldos no sobrevivirían a un
checkout limpio. El worktree además tiene muchos cambios operativos previos.
Conservar o versionar primero las fuentes referenciadas y después decidir si
la serie canónica puede entrar sola. Si se autoriza una preparación posterior,
stage paths explícitos y confirmar con `git diff --cached --name-only` que solo
aparecen los seis antes de crear cualquier commit.
