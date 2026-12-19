# T060 — Casos de demostración y del vídeo (plantilla)

> **Estado: SELECCIÓN VALIDADA por el responsable (2026-12-19); sin análisis ejecutados.** Lectura del dataset autorizada por el responsable; solo se consultaron metadatos y títulos. Las columnas «Resultado observado» y «En vídeo» siguen vacías hasta el recorrido; el responsable puede sustituir cualquier caso. Volumen del dataset operativo orientativo, **no criterio de aceptación**. Sin datos reales autorizados se usan datos **sintéticos representativos**; esto **no declara RA-08** (sigue «no cubierto»). Datos corporativos reales solo si están autorizados y tratados previamente (P-06: nombres de personas no se anonimizan).

## Dataset operativo (copia estable, fuera de Git)

- Ruta: `data/operational/` (ignorada por `data/*` en `.gitignore`).
- Fichero: `synthetic-ops-v1.json` (`schema_version` 1.0, `source_system` synthetic-ops-v1; ≈ 2,5 MB; 2026-12-07). **Sintético.** ¿Es la copia estable de T060? ☑ sí (confirmado por el responsable el 2026-12-19).
- SHA-256: `7c80b42c847de4c645108b9859088f4ccde2a89ba6d2f03549b7ee33d4349f03` (calculado el 2026-12-19).
- Contenido (lectura de metadatos): 2.000 tickets (Closed 1.375, New 318, In Progress 160, On Hold 147); 1.181 con resolución importada; 730 títulos distintos (hay muchos tickets por título). Los 625 abiertos o en espera no traen prioridad, categoría ni equipo, de modo que el triage los propone.
- Importación en el entorno de demostración (solo si el responsable lo pide; no reimportar el de desarrollo): `docker compose run --rm api python scripts/import_tickets.py --file <ruta dentro del contenedor>` (comprobar que `data/operational` esté montado en `api`; si no, usar un `-p` aislado o `docker compose cp`).
- Nº de tickets importados: ____ (el dataset trae 2.000; orientativo, sin umbral).

## Selección de casos

Criterios sugeridos (no obligatorios): cubrir resultado con antecedentes claros; antecedentes con resolución importada; caso con evidencia insuficiente; caso para aprobar, uno para modificar y uno para rechazar; par de tickets similares para el paso 9 (resolución confirmada citada).

| Rol en la demo | Escenario/paso | ID del ticket | Resumen (sintético) | Motivo de elección | Resultado observado | En vídeo |
|---|---|---|---|---|---|---|
| Análisis principal (triage + investigación) | B / 4–6 | SYN-00250 (New) | Ubicaciones de picking que no coinciden con el sistema de gestión de almacén | Título con 43 tickets y 23 con resolución importada: antecedentes y resoluciones citables | | ☐ |
| Aprobar asignación | D / 7 | SYN-00250 | (el mismo análisis) | Reutiliza el análisis principal | | ☐ |
| Modificar asignación | D | SYN-00001 (New) | Stock visible en tienda distinto del almacén central | 40 tickets, 22 con resolución; análisis propio | | ☐ |
| Rechazar asignación | D | SYN-00063 (New) | El cajón portamonedas no abre al finalizar la venta | 39 tickets, 25 con resolución | | ☐ |
| Registrar resolución | E / 8 | SYN-00250 | (el mismo del análisis principal) | Cierra el ciclo sobre el ticket ya analizado | | ☐ |
| Ticket similar (cita «confirmada por técnico») | E / 9 | SYN-00382 (New) | Mismo título que SYN-00250 | Descripción similar para comprobar la cita de la resolución registrada | | ☐ |
| Evidencia insuficiente / parcial (opcional) | C | SYN-00006 (título único) y SYN-00083 (3+ tickets del título, 0 resoluciones) | Calendario de TDA-00… / impresora multifunción de planta calzado | Pocos o ningún antecedente con resolución; resultado real **sin predecir** | | ☐ |
| Reserva | — | SYN-00151, SYN-00295 (In Progress) | Segundo factor que no llega al móvil | 41 tickets, 25 con resolución; sustitutos si algún análisis falla | | ☐ |

Los IDs son `external_id` del dataset; en la UI se localizan por ese identificador o por texto del título. Comprobar tras la importación que el estado del ticket sigue siendo abierto.

## Notas de procedencia

- Origen de los datos: ☐ sintéticos (generador/versión: ____) ☐ reales autorizados (autorización y tratamiento previo: ____; si se marca, valorar RA-08 por separado, **no** se declara aquí).
- Vídeo (RA-06/MVP-10): entregable externo de 2–3 min, no fija límites de latencia ni queda acreditado por este fichero.

## Carga del entorno `t060` (2026-12-19)

Sin reimportar ni llamar a OpenAI: datos de las tablas de la feature 001 (tickets, historial, resoluciones y versiones, índice con embeddings y trabajos de importación) copiados con `pg_dump --data-only` desde el proyecto `fixture-i2d2-ops` (solo lectura, 2.000 tickets `SYN-*`) a `t060` migrada a 0005. Resultado: 2.000 tickets, 3.009 entradas de historial, 1.181 resoluciones, 3.543 versiones, 1.375 documentos y 1.375 chunks con embedding (idénticos a los del origen); 0 usuarios, 0 análisis, 0 decisiones. Las versiones de resolución copiadas tienen NULL en las columnas añadidas por 0005 (`change_reason`, `created_by_user_id`, `references_text`, `steps_text`). Esta carga no ejercita la CLI de importación.
