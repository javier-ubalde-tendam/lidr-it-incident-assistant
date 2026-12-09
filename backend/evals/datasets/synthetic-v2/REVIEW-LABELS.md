# Revisión humana de etiquetas — `synthetic-v2` (ampliación `kb-032…043`)

**Estado: aprobada** por Javier Ubalde el 2026-12-09: los 12 casos sin cambios y los 12 textos adoptados tal cual. Los 31 casos heredados de `synthetic-v1` y el texto KB de `kb-031` siguen **aprobados**
(Javier Ubalde, 2026-12-08; hoja de v1 en `../synthetic-v1/REVIEW-LABELS.md`). Aquí se revisan solo los **12 casos nuevos**
y los **12 textos de resolución confirmada**, redactados por IA (Claude) como propuesta.

## Cómo registrar la revisión

1. Para cada caso marca **Decisión** (`OK` / `Cambiar: …`): categoría, prioridad, equipo, antecedentes relevantes y resolución esperada.
2. Para cada texto de resolución confirmada, adopta o reescribe (FR-037: debe redactarlo o adoptarlo una persona). Se registrará como `technician_confirmed` en la BD aislada de `kb_cycle`.
3. Con tus decisiones se aplican los cambios, se registra `label_review` / `draft_review` = `{"status": "approved", "reviewed_by": "<revisor>", "reviewed_at": "<fecha>"}` en `cases.jsonl` y `scenarios.json`, y se recalculan los SHA-256 de `DATASET.md`.

Catálogo: categorías `Stock`, `Pedidos`, `TPV`, `Integración`, `Despliegue`, `Infraestructura`, `Accesos`; prioridades `1 - Critical`…`4 - Low`;
equipos `Inventory Apps`, `Order Management`, `Store Systems`, `Integration Platform`, `Infrastructure & Network`, `Identity & Access`.

Grupo A (`kb-032…037`): el antecedente `register_on` no tiene resolución importada. Grupo B (`kb-038…043`): además tiene una resolución importada completa, y el caso mide si se cita la confirmada.

## Resumen

| Caso | Consulta | Categoría | Prioridad | Equipo | Antecedentes relevantes | Confirmada en |
|---|---|---|---|---|---|---|
| `kb-032` | EVAL-Q-032 | TPV | 2 - High | Store Systems | HIST-005, HIST-006 | HIST-006 |
| `kb-033` | EVAL-Q-033 | Despliegue | 2 - High | Integration Platform | HIST-011, HIST-012 | HIST-012 |
| `kb-034` | EVAL-Q-034 | Infraestructura | 3 - Moderate | Infrastructure & Network | HIST-015, HIST-016 | HIST-016 |
| `kb-035` | EVAL-Q-035 | Accesos | 3 - Moderate | Identity & Access | HIST-017, HIST-018 | HIST-018 |
| `kb-036` | EVAL-Q-036 | Accesos | 2 - High | Identity & Access | HIST-019, HIST-020 | HIST-020 |
| `kb-037` | EVAL-Q-037 | Stock | 3 - Moderate | Inventory Apps | HIST-023, HIST-024 | HIST-024 |
| `kb-038` | EVAL-Q-038 | Stock | 2 - High | Inventory Apps | HIST-001, HIST-002 | HIST-001 |
| `kb-039` | EVAL-Q-039 | TPV | 2 - High | Store Systems | HIST-007, HIST-008 | HIST-007 |
| `kb-040` | EVAL-Q-040 | Integración | 2 - High | Integration Platform | HIST-009, HIST-010 | HIST-009 |
| `kb-041` | EVAL-Q-041 | Infraestructura | 1 - Critical | Infrastructure & Network | HIST-013, HIST-014 | HIST-013 |
| `kb-042` | EVAL-Q-042 | Integración | 1 - Critical | Integration Platform | HIST-025, HIST-026 | HIST-025 |
| `kb-043` | EVAL-Q-043 | Pedidos | 2 - High | Order Management | HIST-021, HIST-022 | HIST-021 |

## Fichas por caso

### `kb-032` — EVAL-Q-032: Cajas de la tienda sin sacar el ticket después de reiniciar

- **Incidencia** (New): Tras reiniciar los terminales al abrir, cuatro cajas registran las ventas pero no sacan el ticket; el cajón y el lector funcionan con normalidad.
- **Esperado**: categoría `TPV` · prioridad `2 - High` · equipo `Store Systems` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-005, HIST-006; resolución esperada (confirmada): HIST-006
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-006**
  - Diagnóstico: Tras el reinicio, el servicio de impresión de las cajas no arrancó y la cola de tickets quedó detenida.
  - Solución:
    > 1) Comprobar en cada caja afectada el estado del servicio de impresión y la cola de tickets pendientes.  
    > 2) Reiniciar el servicio de impresión y vaciar la cola atascada.  
    > 3) Imprimir un ticket de prueba desde el TPV.  
    > 4) Configurar el servicio para que arranque automáticamente con el sistema y reimprimir las ventas pendientes.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-033` — EVAL-Q-033: La publicación de la app de tienda se corta en la firma del paquete

- **Incidencia** (New): Todas las ejecuciones del pipeline de la aplicación de tienda se detienen en la fase de firma desde el cambio de ayer; no se publica ninguna versión nueva.
- **Esperado**: categoría `Despliegue` · prioridad `2 - High` · equipo `Integration Platform` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-011, HIST-012; resolución esperada (confirmada): HIST-012
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-012**
  - Diagnóstico: El certificado de firma se sustituyó en el almacén de secretos por uno sin la cadena intermedia y la firma no podía validarse.
  - Solución:
    > 1) Abrir el registro de la fase de firma y localizar el error de validación de la cadena de certificación.  
    > 2) Comparar el certificado cargado en el almacén de secretos con el último válido.  
    > 3) Cargar el certificado completo con su cadena intermedia.  
    > 4) Relanzar el pipeline desde la fase de firma y confirmar la publicación en una tienda piloto.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-034` — EVAL-Q-034: Las PDA del almacén pierden el Wi-Fi en el pasillo central

- **Incidencia** (New): Varios terminales de mano del almacén se quedan sin red al pasar por el pasillo central y hay que reiniciar la sesión de preparación de pedidos.
- **Esperado**: categoría `Infraestructura` · prioridad `3 - Moderate` · equipo `Infrastructure & Network` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-015, HIST-016; resolución esperada (confirmada): HIST-016
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-016**
  - Diagnóstico: Dos puntos de acceso del pasillo central compartían canal y se interferían, lo que provocaba reconexiones.
  - Solución:
    > 1) Revisar en el controlador inalámbrico el mapa de canales y las alertas de interferencia del pasillo central.  
    > 2) Asignar un canal distinto a uno de los dos puntos de acceso.  
    > 3) Recorrer el pasillo con un terminal y confirmar que no hay cortes.  
    > 4) Registrar el cambio de canales en la documentación de la red del almacén.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-035` — EVAL-Q-035: Cuentas de empleados bloqueadas tras renovar la clave

- **Incidencia** (New): Esta mañana varios empleados de tienda no pueden entrar en el TPV ni en el portal del empleado después de renovar su clave de acceso.
- **Esperado**: categoría `Accesos` · prioridad `3 - Moderate` · equipo `Identity & Access` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-017, HIST-018; resolución esperada (confirmada): HIST-018
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-018**
  - Diagnóstico: Las cuentas de servicio de los terminales conservaban la clave anterior y sus reintentos bloqueaban a los usuarios.
  - Solución:
    > 1) Consultar en el directorio los bloqueos recientes y el equipo que origina los intentos fallidos.  
    > 2) Localizar las cuentas o servicios de los terminales que siguen usando la clave anterior.  
    > 3) Actualizar la credencial en esos servicios y desbloquear las cuentas afectadas.  
    > 4) Vigilar durante una hora que no vuelven a producirse bloqueos.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-036` — EVAL-Q-036: El segundo factor falla al entrar en el escritorio remoto

- **Incidencia** (New): Un grupo de personal de oficina recibe 'código no válido' en el segundo factor al conectar por escritorio remoto, aunque introduce el código enseguida.
- **Esperado**: categoría `Accesos` · prioridad `2 - High` · equipo `Identity & Access` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-019, HIST-020; resolución esperada (confirmada): HIST-020
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-020**
  - Diagnóstico: El servidor de autenticación había perdido la sincronización horaria y rechazaba códigos temporales válidos.
  - Solución:
    > 1) Comparar la hora del servidor de autenticación con la fuente horaria corporativa.  
    > 2) Corregir la sincronización horaria del servidor y reiniciar el servicio de segundo factor.  
    > 3) Probar el acceso con un usuario afectado.  
    > 4) Avisar a los usuarios y vigilar el servicio de hora.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-037` — EVAL-Q-037: El recuento cíclico de la PDA se rechaza al sincronizar

- **Incidencia** (New): Al sincronizar el recuento cíclico desde la PDA aparece 'fichero rechazado' y las cantidades no llegan al sistema de inventario.
- **Esperado**: categoría `Stock` · prioridad `3 - Moderate` · equipo `Inventory Apps` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-023, HIST-024; resolución esperada (confirmada): HIST-024
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-024**
  - Diagnóstico: Un artículo nuevo sin código de ubicación en el recuento hacía fallar la validación del fichero.
  - Solución:
    > 1) Descargar desde la consola de inventario el detalle del error de validación del fichero de recuento.  
    > 2) Identificar las líneas sin código de ubicación.  
    > 3) Completar la ubicación en la PDA y reenviar el recuento.  
    > 4) Verificar que el recuento queda registrado en el sistema de inventario.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-038` — EVAL-Q-038: Almacén y tiendas con stock distinto tras el cierre nocturno

- **Incidencia** (New): Dos tiendas ven diferencias de stock respecto al almacén en los artículos traspasados ayer; el cierre nocturno terminó con un aviso.
- **Esperado**: categoría `Stock` · prioridad `2 - High` · equipo `Inventory Apps` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-001, HIST-002; resolución esperada (confirmada): HIST-001
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-001**
  - Diagnóstico: El lote de traspasos quedó en cola por falta de espacio en el área temporal de la sincronización nocturna.
  - Solución:
    > 1) Localizar en el planificador el lote de traspasos pendiente de la sincronización nocturna.  
    > 2) Comprobar el espacio libre del área temporal de integración y liberar el ocupado por ficheros antiguos.  
    > 3) Relanzar únicamente el lote pendiente.  
    > 4) Ejecutar la conciliación almacén-tienda y confirmar que desaparecen las diferencias.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-039` — EVAL-Q-039: Ventas de una tienda sin llegar a central tras una caída de red

- **Incidencia** (New): Después de una caída de comunicaciones de hora y media, las ventas de la tienda siguen pendientes de enviar a central.
- **Esperado**: categoría `TPV` · prioridad `2 - High` · equipo `Store Systems` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-007, HIST-008; resolución esperada (confirmada): HIST-007
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-007**
  - Diagnóstico: El servicio de reenvío del TPV se detuvo al llenarse la cola local durante la caída.
  - Solución:
    > 1) Comprobar en el TPV el estado del servicio de reenvío y el tamaño de la cola local.  
    > 2) Reiniciar el servicio de reenvío.  
    > 3) Forzar el envío de la cola y verificar en central que llegan las ventas del periodo sin conexión.  
    > 4) Cuadrar el total de ventas del día entre el TPV y central.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-040` — EVAL-Q-040: Los precios nuevos del ERP no se ven en las cajas

- **Incidencia** (New): Los precios publicados hoy desde el ERP no aparecen en los TPV y la interfaz de precios acumula mensajes sin procesar.
- **Esperado**: categoría `Integración` · prioridad `2 - High` · equipo `Integration Platform` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-009, HIST-010; resolución esperada (confirmada): HIST-009
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-009**
  - Diagnóstico: Un cambio de formato en el ERP enviaba el importe con otro separador decimal y la interfaz rechazaba los mensajes.
  - Solución:
    > 1) Revisar la cola de errores de la interfaz de precios y el motivo de rechazo.  
    > 2) Confirmar con el equipo del ERP el formato actual del campo de importe.  
    > 3) Ajustar la conversión del separador decimal en la interfaz.  
    > 4) Reprocesar los mensajes en error y comprobar los precios en un TPV de prueba.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-041` — EVAL-Q-041: Tienda aislada de central: la VPN no levanta

- **Incidencia** (New): Una tienda ha perdido la conexión con central y el túnel VPN no se establece; no puede cobrar con tarjeta.
- **Esperado**: categoría `Infraestructura` · prioridad `1 - Critical` · equipo `Infrastructure & Network` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-013, HIST-014; resolución esperada (confirmada): HIST-013
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-013**
  - Diagnóstico: El router de la tienda perdió la configuración del túnel tras un reinicio y no restableció la VPN.
  - Solución:
    > 1) Comprobar en la consola de red que el túnel está caído y que el router tiene acceso a internet.  
    > 2) Revisar si el router conserva la configuración del túnel tras el reinicio.  
    > 3) Restaurar la configuración guardada del túnel y forzar la renegociación.  
    > 4) Verificar el cobro con tarjeta y la consulta de stock desde la tienda.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-042` — EVAL-Q-042: Las facturas electrónicas no salen hacia la plataforma pública

- **Incidencia** (New): Desde primera hora ninguna factura electrónica llega a la plataforma pública y las pendientes se acumulan en la cola de envío.
- **Esperado**: categoría `Integración` · prioridad `1 - Critical` · equipo `Integration Platform` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-025, HIST-026; resolución esperada (confirmada): HIST-025
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-025**
  - Diagnóstico: El conector de factura electrónica no tenía cargado el certificado renovado y la firma resultaba inválida.
  - Solución:
    > 1) Revisar el motivo de rechazo en el conector de factura electrónica.  
    > 2) Confirmar si el certificado renovado está instalado y activo en el conector.  
    > 3) Cargar el certificado renovado y reiniciar el servicio.  
    > 4) Reenviar las facturas pendientes y confirmar su aceptación.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

### `kb-043` — EVAL-Q-043: El almacén no consigue etiquetas de envío del transportista

- **Incidencia** (New): La preparación de pedidos no obtiene etiquetas del transportista: el servicio recibe 'no autorizado' cada vez que las solicita.
- **Esperado**: categoría `Pedidos` · prioridad `2 - High` · equipo `Order Management` · escenario `kb_cycle` · situación `relevant_with_resolutions`
- **Antecedentes relevantes**: HIST-021, HIST-022; resolución esperada (confirmada): HIST-021
- **Decisión de etiquetas**: ☑ OK ☐ Cambiar: …
- **Texto de la resolución confirmada propuesto para HIST-021**
  - Diagnóstico: Una limpieza de secretos eliminó la credencial de la API del transportista y el servicio de pedidos no podía autenticarse.
  - Solución:
    > 1) Revisar las llamadas del servicio de pedidos a la API del transportista y el error 'no autorizado'.  
    > 2) Comprobar si la credencial existe en el almacén de secretos.  
    > 3) Restaurar o volver a generar la credencial y reiniciar el conector del transportista.  
    > 4) Reintentar las etiquetas pendientes y confirmar con el almacén que se imprimen.  
- **Decisión del texto**: ☑ Adopto el texto ☐ Reescribo: …

