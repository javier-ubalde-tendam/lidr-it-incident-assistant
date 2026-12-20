# Feature Specification: Importación, almacenamiento e indexación de incidencias IT

**Feature Branch**: `001-ticket-import-indexing`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Quiero especificar la primera funcionalidad del proyecto: «Importación, almacenamiento e indexación de incidencias IT». Objetivo: permitir la carga inicial y posterior incorporación de incidencias IT, almacenarlas de forma persistente y preparar la búsqueda semántica de antecedentes históricos y la recuperación de sus soluciones. Sin agentes, frontend de análisis ni Human-in-the-Loop."

**Documentos de referencia**: `.specify/memory/constitution.md` (v1.1.0, Principios I, II, III, V, VI, VII, VIII, IX y X), `docs/product-vision.md` (§4 caso de uso de preparación de datos, §5 FV-04, FV-05, FV-08 y FV-12, §7), `docs/architecture.md` (§1, §3 Flujo C, §5) y `docs/academic-requirements.md` (§4 MVP-xx, IMP-xx y KB-xx).

## Clarifications

### Session 2026-12-01

- Q: ¿Qué tickets deben formar parte de la búsqueda de antecedentes y qué ocurre con sus unidades indexadas cuando un ticket se reabre? → A: Elegible si su estado normalizado es «resuelto» o «cerrado» (nunca «cancelado») y tiene descripción no vacía, o si tiene una resolución confirmada por técnico (aplicable cuando exista MVP-13). Al dejar de ser elegible (p. ej., reabierto), sus unidades indexadas se conservan pero quedan excluidas de la búsqueda; si vuelve a ser elegible sin cambios en el texto indexable, se reactivan sin recalcular.
- Q: ¿Cómo deben protegerse datos personales y secretos en el almacenamiento local y en el texto enviado al proveedor externo de embeddings? → A: Política híbrida. Los secretos (contraseñas, tokens/claves de API, claves privadas, cadenas de conexión con credenciales) se enmascaran en todos los campos de texto antes de persistirlos y nunca se almacenan. Los datos personales (correo, teléfono, documento de identidad, IBAN/tarjeta) se conservan en el texto original local y se anonimizan solo en el texto indexado y enviado al proveedor. IPs, nombres de equipo y rutas se conservan. Se registra que se aplicó protección y se informa una advertencia sin el valor.
- Q: ¿Cómo se representan en CSV y JSON tickets, historial y múltiples resoluciones de forma equivalente? → A: Modelo lógico único de tres entidades (ticket, entrada de historial, resolución). En JSON, cada ticket anida sus listas de historial y resoluciones; en CSV, un lote se compone de hasta tres ficheros (tickets obligatorio; historial y resoluciones opcionales) enlazados por la clave de origen.
- Q: Ante registros inválidos o claves de origen duplicadas en un lote, ¿se persisten los válidos o se rechaza el lote completo? → A: Procesamiento por registro. Se persisten los tickets válidos y se rechazan los inválidos; un ticket rechazado arrastra su historial y resoluciones del lote; una entrada de historial o resolución inválida se rechaza individualmente sin afectar a su ticket. Todas las apariciones de una clave duplicada en el lote se rechazan. Los errores estructurales del fichero hacen fallar la ejecución completa sin cambios. Resultado «completada con errores» cuando hay rechazos.
- Q: Cuando un lote posterior trae una versión modificada de una resolución importada, ¿se sustituye, se versiona o se ignora? → A: Versión vigente + historial de versiones. La resolución importada se identifica por su identificador externo o, si falta, por ticket + sistema de origen + orden de aparición en el ticket. Si su contenido cambia, la nueva versión pasa a ser la vigente y la anterior se conserva como versión histórica no vigente, con el lote y el instante de sustitución. Sin cambios no se crea versión. Las resoluciones ausentes en un lote posterior no se eliminan.
- Q: ¿Cómo se verifican en esta feature la búsqueda de antecedentes y la recuperación de soluciones? → A: Mediante pruebas automatizadas y una consulta administrativa por línea de comandos. No se implementan todavía operaciones de la API para búsqueda ni recuperación de soluciones.

## User Scenarios & Testing *(mandatory)*

**Actores**:

- **Administrador de datos**: persona autorizada que dispone de ficheros de incidencias de uso autorizado y ejecuta la herramienta de importación en el entorno reproducible del proyecto. No necesita interfaz gráfica.
- **Consumidor de búsqueda**: componentes del sistema que en features posteriores (agentes, API, evaluaciones) necesitarán localizar antecedentes y sus soluciones. En esta feature su comportamiento se verifica mediante pruebas automatizadas y una vía de consulta administrativa de demostración.

### User Story 1 - Importar un lote de incidencias de forma idempotente (Priority: P1)

El administrador ejecuta la herramienta de importación sobre un fichero CSV o JSON con incidencias. El sistema valida cada registro, crea los tickets nuevos, actualiza los existentes identificándolos por su clave de origen estable y guarda descripción, resumen, estado, historial y resoluciones disponibles. Al terminar, recibe un informe con los registros creados, actualizados, sin cambios (omitidos) y rechazados, y los errores de cada registro rechazado. El mismo procedimiento sirve para la carga inicial y para cualquier lote posterior.

**Why this priority**: sin datos persistidos no existe ninguna otra capacidad del producto (consulta, RAG, agentes, KB). Es el primer incremento demostrable y cubre el núcleo de MVP-14.

**Independent Test**: importar un fichero inicial, comprobar los recuentos persistidos y el informe; reimportar el mismo fichero y comprobar que no se crean duplicados; importar un segundo lote con tickets nuevos y modificados y comprobar creaciones y actualizaciones.

**Acceptance Scenarios**:

1. **Given** un almacén sin tickets y un fichero CSV válido con N tickets, **When** el administrador ejecuta la importación, **Then** se persisten exactamente N tickets con sus campos, historial y resoluciones disponibles, y el informe indica N creados, 0 actualizados, 0 omitidos y 0 rechazados.
2. **Given** un fichero JSON con el mismo contenido lógico que un CSV ya importado, **When** se importa, **Then** el resultado persistido es equivalente y el informe indica 0 creados, 0 actualizados, N omitidos y 0 rechazados.
3. **Given** un lote ya importado, **When** se reimporta sin cambios, **Then** el número de tickets, entradas de historial, resoluciones importadas y unidades indexadas no varía.
4. **Given** un lote posterior con M tickets nuevos y K tickets existentes con cambios, **When** se importa con el mismo procedimiento que la carga inicial, **Then** el informe indica M creados y K actualizados, y los tickets existentes conservan su identidad.
5. **Given** un lote mixto con registros válidos e inválidos, **When** se importa, **Then** los registros válidos se procesan, cada registro inválido se rechaza con su posición o clave de origen, el campo afectado y el motivo, y ningún ticket existente queda en estado inconsistente.
6. **Given** un ticket ya almacenado, **When** un lote posterior aporta nuevas entradas de historial para ese ticket, **Then** se añaden las nuevas entradas sin duplicar las existentes.
7. **Given** un ticket con una resolución importada, **When** un lote posterior trae esa resolución con el contenido modificado, **Then** la nueva versión pasa a ser la vigente, la anterior queda como versión histórica no vigente con el lote y el instante de sustitución, y el informe cuenta el ticket como actualizado.

---

### User Story 2 - Validar un lote sin modificar datos (dry-run) (Priority: P1)

Antes de cargar un fichero, el administrador ejecuta la importación en modo de prueba. El sistema aplica las mismas validaciones y le informa de lo que ocurriría (creados, actualizados, omitidos, rechazados y tickets que se indexarían), sin realizar ninguna modificación ni llamadas a servicios externos de generación de embeddings.

**Why this priority**: permite detectar errores de formato y contenido sobre datos reales antes de alterar el almacén; es exigido explícitamente por IMP-01 y reduce el riesgo de cargas defectuosas.

**Independent Test**: ejecutar el modo de prueba sobre un lote mixto y comparar el estado completo del almacén e índice antes y después (debe ser idéntico), y comparar el informe con el de la importación real posterior del mismo fichero.

**Acceptance Scenarios**:

1. **Given** un almacén en un estado conocido, **When** se ejecuta el modo de prueba sobre cualquier lote, **Then** el almacén y el índice quedan exactamente en el mismo estado y no se invoca el servicio de embeddings.
2. **Given** un lote mixto, **When** se ejecuta el modo de prueba y después la importación real sin cambios intermedios, **Then** los recuentos de creados, actualizados, omitidos y rechazados y los errores por registro coinciden en ambos informes.
3. **Given** un fichero ilegible, con formato no soportado o vacío, **When** se ejecuta en cualquiera de los dos modos, **Then** el sistema termina con un error identificable y un resultado de ejecución fallido, sin modificar datos.

---

### User Story 3 - Indexar selectivamente los antecedentes históricos elegibles (Priority: P2)

Durante la importación, el sistema prepara el índice semántico únicamente con la descripción y el resumen de los tickets históricos elegibles. Los tickets no elegibles (por ejemplo, abiertos) se almacenan pero no se indexan. Las soluciones, diagnósticos, notas, historial y cualquier documentación técnica nunca se indexan. La indexación solo se genera o actualiza cuando falta o cambia el texto indexable.

**Why this priority**: es la base del RAG (RA-03, MVP-04) y condiciona la calidad y el coste de todas las búsquedas posteriores; depende de que la importación (P1) exista.

**Independent Test**: importar un lote con tickets elegibles y no elegibles, inspeccionar las unidades indexadas (tipo de unidad, ticket asociado) y comprobar que solo existen unidades de descripción y resumen de tickets elegibles; reimportar con cambios solo de estado o prioridad y comprobar que no se regenera ninguna unidad; reimportar con la descripción modificada y comprobar que se sustituyen únicamente las unidades afectadas.

**Acceptance Scenarios**:

1. **Given** un lote con tickets históricos elegibles y tickets abiertos, **When** se importa, **Then** solo los elegibles tienen unidades indexadas y los abiertos quedan almacenados sin indexar.
2. **Given** cualquier importación, **When** se inspecciona el índice, **Then** todas las unidades son de tipo «descripción» o «resumen» y ninguna contiene texto procedente de soluciones, diagnósticos, notas o historial.
3. **Given** un ticket elegible ya indexado, **When** se reimporta con cambios únicamente en estado, prioridad, categoría, equipo, historial o resolución importada, **Then** no se regenera ni duplica ninguna de sus unidades indexadas.
4. **Given** un ticket elegible ya indexado, **When** su descripción o su resumen cambian en un lote posterior, **Then** se sustituyen las unidades del texto cambiado, no quedan unidades obsoletas recuperables y las del texto no cambiado se mantienen.
5. **Given** un ticket elegible con un texto indexable largo, **When** se indexa, **Then** se divide en fragmentos coherentes vinculados al ticket y a su tipo de unidad; un texto corto se indexa como una única unidad.
6. **Given** un ticket almacenado como no elegible y nunca indexado, **When** un lote posterior lo convierte en elegible, **Then** se indexan su descripción y su resumen en esa importación.
7. **Given** un ticket elegible ya indexado, **When** un lote posterior lo reabre, **Then** sus unidades indexadas se conservan, dejan de ser recuperables en cualquier búsqueda y no se invoca el servicio de embeddings.
8. **Given** un ticket reabierto con unidades indexadas conservadas, **When** un lote posterior lo vuelve a resolver sin cambiar su descripción ni su resumen, **Then** sus unidades vuelven a ser recuperables sin regenerarse; si el texto cambió, solo se regeneran las unidades del texto cambiado.
9. **Given** un ticket con estado «cancelado», **When** se importa, **Then** se almacena sin indexarse y nunca aparece en búsquedas de antecedentes.
10. **Given** que el servicio de embeddings no está disponible durante una importación, **When** se procesa un ticket elegible, **Then** el ticket se persiste, su indexación queda pendiente y se informa como fallo de indexación; una importación posterior la completa al detectar que falta.

---

### User Story 4 - Buscar antecedentes similares y recuperar sus soluciones por ID (Priority: P2)

Un consumidor del sistema proporciona el texto de una incidencia o la referencia a un ticket existente y obtiene una lista ordenada de tickets históricos elegibles semánticamente similares, identificados por su ID y con evidencia de la coincidencia. Para cualquiera de esos IDs, puede recuperar de forma relacional las resoluciones asociadas, cada una con su procedencia y su estado de validación.

**Why this priority**: demuestra extremo a extremo que el almacenamiento y el índice sirven para su propósito (FV-04, FV-05, MVP-05) y deja preparada la capacidad que usarán los agentes, sin implementarlos todavía.

**Independent Test**: tras importar un dataset de referencia, buscar con el texto de un ticket conocido y comprobar que se devuelven IDs de tickets elegibles con su evidencia; recuperar por ID las resoluciones de uno de los resultados y comprobar su contenido, procedencia y estado de validación.

**Acceptance Scenarios**:

1. **Given** un índice con tickets elegibles, **When** se busca con un texto, **Then** se obtiene como máximo el número de resultados solicitado (o el valor por defecto), ordenados por similitud descendente, cada uno con ID de ticket, puntuación de similitud, tipo de unidad coincidente y extracto de la coincidencia, sin repetir el mismo ticket.
2. **Given** una búsqueda a partir de un ticket existente, **When** se ejecuta, **Then** ese mismo ticket nunca aparece entre los resultados.
3. **Given** un índice que contiene tickets, **When** se busca, **Then** nunca se devuelven tickets no elegibles.
4. **Given** el ID de un ticket con resoluciones importadas, **When** se solicitan sus resoluciones, **Then** se obtienen todas sus resoluciones vigentes con texto de solución, diagnóstico si existe, procedencia «importada», estado de validación, número de versión y origen del lote; ninguna se presenta como confirmada por técnico.
5. **Given** el ID de un ticket con una resolución confirmada por técnico registrada localmente, **When** se solicitan sus resoluciones, **Then** se devuelve con procedencia «confirmada por técnico», autor e instante de confirmación, claramente diferenciada de las importadas.
6. **Given** el ID de un ticket sin resoluciones o inexistente, **When** se solicitan sus resoluciones, **Then** se obtiene una respuesta explícita de «sin resoluciones» o «ticket no encontrado», sin contenido inventado.
7. **Given** un índice vacío o sin resultados por encima del umbral aplicable, **When** se busca, **Then** se obtiene una lista vacía con indicación explícita de ausencia de antecedentes.

---

### User Story 5 - Proteger los datos humanos locales y los datos sensibles durante la carga (Priority: P1)

Al reimportar tickets, el sistema nunca sobrescribe, elimina ni degrada las resoluciones confirmadas por técnicos, las decisiones humanas registradas localmente ni los resultados de análisis. Tampoco convierte en resolución confirmada ningún texto importado, incluidas sugerencias de IA presentes en el fichero. Además, el contenido sensible no aparece en informes ni registros y se protege antes de enviarse a un proveedor externo.

**Why this priority**: es un requisito obligatorio de la constitution (Principios V y IX) y de IMP-06; un fallo aquí destruiría conocimiento humano no recuperable o expondría datos.

**Independent Test**: preparar un almacén con resoluciones confirmadas y decisiones humanas de prueba, reimportar los tickets afectados con contenido distinto y comprobar que esos datos permanecen idénticos; importar registros con datos personales y secretos ficticios y comprobar el informe, los registros y el texto enviado a indexar.

**Acceptance Scenarios**:

1. **Given** un ticket con una resolución confirmada por técnico, **When** un lote lo actualiza, incluida una resolución importada distinta, **Then** la resolución confirmada permanece idéntica (texto, autor, instante y procedencia) y la importada se almacena por separado con procedencia «importada».
2. **Given** un ticket con decisiones humanas o análisis registrados localmente, **When** se reimporta, **Then** esos registros permanecen idénticos.
3. **Given** un registro cuyo contenido indica que la resolución procede de una sugerencia de IA o declara estar «confirmada», **When** se importa, **Then** se almacena como resolución importada con su estado de validación y nunca como resolución confirmada por técnico.
4. **Given** un lote con datos personales y secretos ficticios en descripción, resumen, historial y resoluciones, **When** se importa, **Then** ningún secreto queda almacenado en ningún campo (aparece enmascarado), los datos personales se conservan en el texto original local, el texto indexado y el enviado al proveedor de embeddings no contienen ni datos personales ni secretos, y ni el informe ni los registros operativos contienen esos valores.
5. **Given** un texto de ticket que contiene instrucciones o comandos, **When** se importa e indexa, **Then** se trata como dato y nunca se ejecuta ni interpreta.

---

### User Story 6 - Disponer de un informe y una trazabilidad de cada ejecución (Priority: P3)

Tras cada ejecución real, el administrador dispone de un informe legible y de un registro persistente de la ejecución con origen del lote, modo, instantes de inicio y fin, estado final, recuentos y errores por registro, para auditar qué se cargó y cuándo.

**Why this priority**: necesario para IMP-07 y para la trazabilidad (Principio VII), pero los recuentos básicos ya se entregan en P1; aquí se añade la persistencia y la consulta posterior.

**Independent Test**: ejecutar dos importaciones reales y consultar sus registros de ejecución, comprobando recuentos, estados y errores coherentes con los informes mostrados.

**Acceptance Scenarios**:

1. **Given** una importación real finalizada, **When** se consulta su registro de ejecución, **Then** contiene identificador de ejecución, fichero de origen, formato, instantes de inicio y fin, estado final, recuentos (leídos, creados, actualizados, omitidos, rechazados, indexados y fallos de indexación) y la lista de errores por registro.
2. **Given** una ejecución con registros rechazados, **When** termina, **Then** su resultado final distingue «completada», «completada con errores» y «fallida», de forma que pueda detectarse automáticamente.
3. **Given** una ejecución interrumpida o fallida, **When** se consulta su registro, **Then** consta como no completada y los tickets ya confirmados en el almacén están en un estado coherente.

---

### Edge Cases

- **Clave de origen duplicada dentro del mismo lote**: se rechazan todas las apariciones de esa clave con un error identificable (FR-017a).
- **Registro sin clave de origen, sin descripción o con estado no reconocido**: se rechaza con indicación del campo y motivo.
- **Campos desconocidos o adicionales en el fichero**: se ignoran y se informa como advertencia, sin rechazar el registro.
- **Lote CSV con entradas de historial o resoluciones de un ticket que no está en el lote ni en el almacén**: esas filas se rechazan individualmente; el resto del lote se procesa.
- **Lote CSV con solo el fichero de historial o de resoluciones**: es válido si todas las filas referencian tickets ya almacenados.
- **Codificación o estructura de fichero inválida** (CSV mal formado, JSON no parseable, fichero vacío, formato no soportado, columnas obligatorias ausentes): la ejecución falla de forma controlada sin modificar datos (FR-017b).
- **Ticket presente en el almacén pero ausente en el nuevo lote**: no se elimina ni se modifica; la importación nunca borra tickets.
- **Ticket elegible que en un lote posterior pasa a no elegible** (por ejemplo, reabierto): sus unidades indexadas se conservan, pero dejan de ser recuperables en búsquedas de antecedentes hasta que vuelva a ser elegible; no se eliminan ni se recalculan.
- **Resumen vacío o ausente**: el ticket se almacena y, si es elegible, se indexa solo su descripción.
- **Texto indexable que tras la protección de datos queda vacío o sin contenido significativo**: el ticket se almacena y se informa una advertencia de indexación.
- **Fallo del servicio de embeddings a mitad del lote**: los tickets ya procesados se mantienen; la indexación pendiente se informa y se completa en una ejecución posterior.
- **Interrupción de la ejecución**: no quedan tickets parcialmente escritos (FR-018); los tickets ya confirmados permanecen y la reimportación del lote completa el resto sin duplicados.
- **Dos ejecuciones concurrentes sobre el mismo almacén**: no deben producir duplicados; se admite que una de ellas se rechace o espere.
- **Entradas de historial repetidas en el mismo fichero o entre lotes**: no se duplican.
- **Búsqueda a partir de un ticket no elegible o abierto**: es válida como consulta; el propio ticket se excluye de los resultados.
- **Lote que supera el tamaño máximo admitido**: se rechaza antes de procesar, con un mensaje identificable.

## Requirements *(mandatory)*

### Functional Requirements

**Importación (mecanismo y formatos)**

- **FR-001**: El sistema MUST ofrecer una herramienta de línea de comandos, ejecutable en el entorno reproducible del proyecto y sin interfaz gráfica, para importar lotes de tickets desde un fichero. *(IMP-01, MVP-14)*
- **FR-002**: La herramienta MUST aceptar lotes en CSV y en JSON con el mismo modelo lógico de tres entidades (ticket, entrada de historial y resolución), produciendo resultados persistidos equivalentes para el mismo contenido lógico. En JSON, cada ticket anida sus listas de entradas de historial y de resoluciones. En CSV, un lote se compone de un fichero de tickets obligatorio y, opcionalmente, un fichero de historial y otro de resoluciones, enlazados con el ticket mediante su clave de origen. *(IMP-01, MVP-09)*
- **FR-002a**: El modelo lógico MUST incluir como mínimo: **ticket** (obligatorios: sistema de origen, salvo que se indique como parámetro del lote, identificador externo, título o descripción breve, descripción y estado; opcionales: resumen, categoría, prioridad, equipo y fechas de apertura, resolución y cierre); **entrada de historial** (obligatorios: clave de origen del ticket, fecha y texto; opcionales: identificador externo, autor y tipo comentario/nota de trabajo); **resolución** (obligatorios: clave de origen del ticket y texto de solución; opcionales: identificador externo, diagnóstico o causa, notas, fecha, responsable en el origen y estado de validación en el origen, este último solo informativo). *(IMP-04, MVP-05)*
- **FR-002b**: Las entradas de historial y las resoluciones de un lote CSV MUST referenciar un ticket presente en el mismo lote o ya almacenado; en caso contrario se rechazan individualmente con un error identificable. *(IMP-04)*
- **FR-003**: El mismo procedimiento y comando MUST servir para la carga inicial y para lotes posteriores, sin pasos distintos. *(IMP-02)*
- **FR-004**: La herramienta MUST ofrecer un modo de prueba (dry-run) que ejecute todas las validaciones y calcule el informe que produciría la importación real, sin persistir ningún cambio y sin invocar el servicio de embeddings. *(IMP-01)*
- **FR-005**: La importación MUST ser una operación administrativa independiente y MUST NOT exponerse como herramienta de agentes. *(Constitution III)*

**Identidad y upsert idempotente**

- **FR-006**: Cada ticket MUST identificarse por una clave de origen estable compuesta por el sistema de origen y el identificador externo del ticket. *(IMP-03, Constitution V)*
- **FR-007**: Al importar un ticket cuya clave ya existe, el sistema MUST actualizar sus datos de origen sin crear un ticket nuevo y conservando su identidad interna. *(IMP-03)*
- **FR-008**: Un registro cuyo contenido no difiera del almacenado MUST contabilizarse como «omitido» (sin cambios) y MUST NOT producir escrituras ni reindexación. *(IMP-03, IMP-07)*
- **FR-009**: Reimportar un mismo lote cualquier número de veces MUST dejar el mismo número de tickets, entradas de historial, resoluciones importadas y unidades indexadas que la primera importación. *(IMP-03)*
- **FR-010**: La importación MUST NOT eliminar tickets ausentes del lote ni datos asociados a ellos.

**Contenido almacenado**

- **FR-011**: Para cada ticket, el sistema MUST conservar, cuando estén disponibles en el origen: clave de origen, título o descripción breve, descripción, resumen, estado, categoría, prioridad, equipo asignado y fechas relevantes. *(MVP-09, product-vision §7)*
- **FR-012**: El sistema MUST conservar el historial (comentarios y notas de trabajo) de cada ticket con autor si existe, fecha, tipo y contenido, añadiendo nuevas entradas en lotes posteriores sin duplicar las ya almacenadas. Una entrada se identifica por su identificador externo o, si no lo tiene, por la combinación de ticket, fecha y contenido. *(MVP-09)*
- **FR-013**: El sistema MUST conservar las resoluciones históricas disponibles (texto de solución y, si existen, diagnóstico o causa y notas de resolución) asociadas a su ticket. *(MVP-05, MVP-09)*
- **FR-014**: Cada resolución importada MUST registrar su procedencia («importada»), el lote y el sistema de origen del que procede y un estado de validación que nunca equivalga a «confirmada por técnico». *(IMP-06, Constitution IX)*
- **FR-014a**: Una resolución importada MUST identificarse por su identificador externo o, si el origen no lo aporta, por la combinación de ticket, sistema de origen y orden de aparición dentro del ticket. *(IMP-03)*
- **FR-014b**: Cuando un lote posterior modifique el contenido de una resolución importada existente, la nueva versión MUST pasar a ser la vigente y la anterior MUST conservarse como versión histórica no vigente, con el lote y el instante de sustitución. Si el contenido no cambia, MUST NOT crearse una nueva versión. Una resolución importada ausente en un lote posterior MUST NOT eliminarse. *(IMP-03, Constitution VII)*
- **FR-015**: Los datos originales importados MUST mantenerse separados de los datos derivados (unidades indexadas, embeddings, análisis), conservando la referencia a su procedencia. *(Constitution V)*

**Validación y protección de datos**

- **FR-016**: El sistema MUST validar la estructura del fichero, los campos obligatorios, los tipos y formatos de fecha y los valores admitidos de estado antes de persistir cada registro. *(IMP-04)*
- **FR-017**: Un registro inválido MUST rechazarse con un error identificable (posición en el fichero o clave de origen, campo y motivo) sin impedir el procesamiento de los registros válidos del mismo lote. Si se rechaza un ticket, MUST rechazarse también su historial y sus resoluciones incluidos en el lote; una entrada de historial o una resolución inválida MUST rechazarse individualmente sin rechazar su ticket. *(IMP-04)*
- **FR-017a**: Si una misma clave de origen aparece más de una vez como ticket en el mismo lote, MUST rechazarse todas sus apariciones con un error identificable. *(IMP-03, IMP-04)*
- **FR-017b**: Los errores estructurales del fichero (ilegible, vacío, formato no soportado, columnas o propiedades obligatorias ausentes) MUST hacer fallar la ejecución completa sin modificar datos. *(IMP-04)*
- **FR-018**: La parte aceptada de cada ticket (ticket, entradas de historial y resoluciones válidas del lote) MUST persistirse de forma completa o no persistirse; una interrupción nunca deja un ticket escrito parcialmente. *(IMP-04)*
- **FR-019**: El sistema MUST detectar secretos (contraseñas, tokens o claves de API, claves privadas y cadenas de conexión con credenciales) en todos los campos de texto de cada registro (descripción, resumen, historial y resoluciones) y enmascararlos antes de persistirlos, de forma que nunca se almacenen. El registro no se rechaza por contener secretos; el ticket queda marcado como protegido y el informe incluye una advertencia con clave de origen, campo y categoría, sin el valor. *(IMP-04, Constitution V)*
- **FR-019a**: El sistema MUST conservar los datos personales (correo electrónico, teléfono, documento de identidad, IBAN o tarjeta) en el texto original almacenado localmente y MUST anonimizarlos, sustituyéndolos por marcadores de categoría, en el texto de las unidades indexadas y en cualquier texto enviado a un proveedor externo. Los extractos devueltos por la búsqueda proceden del texto protegido. IPs, nombres de equipo y rutas no se consideran datos sensibles en esta feature. *(IMP-04, Constitution V)*
- **FR-020**: Los informes y registros operativos MUST NOT incluir textos de tickets, datos personales ni secretos; solo identificadores, campos, códigos y motivos. *(Constitution V, AC-05)*
- **FR-021**: El contenido de los tickets MUST tratarse como dato no confiable: ninguna instrucción, comando o código contenido en él se ejecuta ni altera el comportamiento de la importación. *(Constitution V, MVP-11)*

**Preservación de datos humanos locales**

- **FR-022**: La importación MUST NOT crear, modificar ni eliminar resoluciones confirmadas por técnicos, decisiones humanas registradas localmente ni resultados de análisis. *(IMP-06, KB-03, Constitution IX)*
- **FR-023**: La importación MUST NOT convertir ningún texto importado, incluidas sugerencias o resúmenes generados por IA, en resolución confirmada por técnico. *(IMP-06, KB-03)*

**Elegibilidad e indexación selectiva**

- **FR-024**: Un ticket MUST considerarse antecedente histórico elegible cuando (a) su estado normalizado sea «resuelto» o «cerrado» y disponga de descripción no vacía, o (b) tenga al menos una resolución confirmada por técnico. Un ticket con estado «cancelado» nunca es elegible por la vía (a). Disponer de una resolución importada no es requisito de elegibilidad. Los tickets no elegibles se almacenan sin indexarse. *(IMP-05, KB-04, MVP-13)*
- **FR-024a**: Cuando un ticket indexado deja de ser elegible (por ejemplo, al reabrirse), sus unidades indexadas MUST conservarse y MUST quedar excluidas de cualquier búsqueda de antecedentes. Si vuelve a ser elegible y su texto indexable no cambió, sus unidades MUST volver a ser recuperables sin regenerarse. *(IMP-05, KB-04)*
- **FR-025**: El índice semántico MUST contener exclusivamente unidades de los tipos «descripción» y «resumen» de tickets que son o han sido elegibles, cada una vinculada a su ticket y a su tipo de unidad; solo las unidades de tickets elegibles en ese momento son recuperables. *(MVP-04, KB-04, IMP-05, Constitution VIII)*
- **FR-026**: El sistema MUST NOT indexar soluciones, diagnósticos, notas, historial, documentación técnica, manuales, artículos ni resúmenes derivados por IA. *(MVP-04, Constitution VIII)*
- **FR-027**: El resumen indexado MUST ser el resumen proporcionado por el origen del ticket; esta feature no genera resúmenes. *(Constitution VIII)*
- **FR-028**: Los textos indexables largos MUST dividirse en fragmentos coherentes; los textos cortos MUST indexarse como una sola unidad. *(RA-03)*
- **FR-029**: Las unidades indexadas de un ticket MUST generarse solo cuando falten o cuando cambie el texto de descripción o resumen correspondiente; los cambios en cualquier otro campo MUST NOT provocar reindexación. *(IMP-05, KB-04)*
- **FR-030**: Cuando cambie un texto indexable, sus unidades anteriores MUST sustituirse de forma que no queden unidades obsoletas recuperables ni duplicadas. *(IMP-03, IMP-05)*
- **FR-031**: Si la indexación de un ticket falla, el ticket MUST permanecer persistido, la indexación MUST quedar identificada como pendiente y una importación posterior MUST completarla al detectar que falta. *(IMP-05, IMP-07)*
- **FR-032**: El servicio de embeddings MUST utilizarse a través de una abstracción sustituible por configuración, sin que el resto de la funcionalidad dependa de un proveedor concreto. *(MVP-12)*

**Búsqueda de antecedentes y recuperación de soluciones**

- **FR-033**: El sistema MUST permitir buscar antecedentes similares a partir de un texto de incidencia o de un ticket existente, devolviendo como máximo un número configurable de resultados (por defecto, 5). *(RA-03, FV-04, MVP-04)*
- **FR-034**: Cada resultado MUST incluir el ID del ticket, la puntuación de similitud, el tipo de unidad coincidente y un extracto de la coincidencia; los resultados MUST ordenarse por similitud y no repetir tickets. *(FV-04)*
- **FR-035**: La búsqueda MUST devolver solo tickets elegibles y MUST excluir el ticket usado como consulta. *(product-vision §6)*
- **FR-036**: El sistema MUST permitir recuperar por ID de ticket, mediante consulta relacional y sin búsqueda semántica, todas sus resoluciones vigentes con texto, diagnóstico si existe, procedencia (importada o confirmada por técnico), estado de validación, número de versión en las importadas y, para las confirmadas, autor e instante de confirmación. El historial de versiones de las resoluciones importadas MUST poder consultarse para auditoría. *(MVP-05, KB-05, FV-05)*
- **FR-037**: Ante ausencia de resultados, ausencia de resoluciones o ticket inexistente, el sistema MUST devolver una respuesta explícita de ausencia, sin contenido inventado. *(AC-02, product-vision §6)*
- **FR-038**: La búsqueda de antecedentes y la recuperación de soluciones por ID MUST poder ejecutarse y verificarse sin agentes ni interfaz de análisis, mediante pruebas automatizadas y una consulta administrativa por línea de comandos. Esta feature MUST NOT exponer operaciones de la API para búsqueda ni para recuperación de soluciones.

**Informe y trazabilidad de ejecución**

- **FR-039**: Al finalizar cualquier ejecución, la herramienta MUST mostrar un informe con los recuentos de registros leídos, creados, actualizados, omitidos (sin cambios), rechazados, tickets indexados y fallos de indexación, y la lista de errores y advertencias por registro. *(IMP-07)*
- **FR-040**: Cada ejecución real MUST registrarse de forma persistente con identificador, fichero y formato de origen, modo, instantes de inicio y fin, estado final, recuentos y errores por registro. *(IMP-07, Constitution VII)*
- **FR-041**: El resultado de la herramienta MUST distinguir de forma detectable automáticamente entre ejecución completada, completada con registros rechazados y fallida. *(IMP-07)*
- **FR-042**: El sistema MUST rechazar, antes de procesar, los lotes que superen el tamaño máximo admitido, configurable y con valor por defecto de 10.000 registros.
- **FR-043**: Dos ejecuciones simultáneas sobre el mismo almacén MUST NOT producir duplicados ni estados inconsistentes.

**Restricciones de alcance**

- **FR-044**: La funcionalidad MUST NOT escribir ni sincronizar con ServiceNow ni con ningún sistema externo distinto del proveedor de embeddings configurado, ni ejecutar comandos de reparación. *(MVP-11, AC-06, Constitution VIII)*

### Key Entities *(include if feature involves data)*

- **Ticket (incidencia)**: unidad de trabajo IT importada. Atributos: identidad interna, clave de origen (sistema de origen + identificador externo), título o descripción breve, descripción, resumen de origen, estado original y normalizado, categoría, prioridad, equipo, fechas, indicador de elegibilidad como antecedente, estado de indexación e indicador de protección de datos aplicada. Fuente original de los datos derivados.
- **Entrada de historial**: comentario o nota de trabajo asociada a un ticket, con autor si existe, fecha, contenido y una identidad que evita duplicados entre lotes. No se indexa.
- **Resolución**: solución asociada a un ticket, con texto, diagnóstico o causa opcional, notas, procedencia (importada o confirmada por técnico), estado de validación, origen del lote y, si es confirmada, autor e instante. Las importadas tienen una identidad estable (FR-014a) y un historial de versiones con una única versión vigente. Esta feature solo crea resoluciones importadas; las confirmadas se crean en una feature posterior (MVP-13) y aquí solo se leen y protegen. No se indexa.
- **Unidad indexada**: fragmento de la descripción o del resumen de un ticket que es o ha sido elegible, con su tipo de unidad, su ticket y su representación semántica. Solo es recuperable mientras su ticket es elegible. Dato derivado.
- **Ejecución de importación**: registro de cada importación real con fichero, formato, modo, instantes, estado final, recuentos y errores y advertencias por registro.
- **Datos humanos locales** (fuera del alcance de creación en esta feature): resoluciones confirmadas por técnicos, decisiones humanas y análisis. Se mencionan porque la importación debe preservarlos.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Reimportar un lote ya importado sin cambios produce 0 tickets, entradas de historial, resoluciones, versiones de resolución y unidades indexadas adicionales, y 0 llamadas al servicio de embeddings. Todos los registros aceptados en la primera importación aparecen como omitidos y los registros inválidos se vuelven a rechazar con los mismos motivos.
- **SC-002**: Una carga inicial seguida de un lote incremental con tickets nuevos y modificados produce recuentos de creados y actualizados que coinciden exactamente con los esperados en el dataset de prueba, usando el mismo comando en ambas cargas.
- **SC-003**: Tras ejecutar el modo de prueba sobre cualquier lote, el estado del almacén y del índice es idéntico al previo en el 100 % de las comprobaciones, y sus recuentos coinciden con los de la importación real posterior del mismo lote.
- **SC-004**: En un lote mixto de prueba, el 100 % de los registros inválidos se rechazan con clave o posición, campo y motivo, y el 100 % de los registros válidos se persisten.
- **SC-005**: La inspección del índice tras importar el dataset de prueba muestra un 0 % de unidades de tipos distintos a descripción y resumen, un 0 % de unidades de tickets que nunca fueron elegibles y un 0 % de resultados de búsqueda correspondientes a tickets no elegibles (incluidos reabiertos y cancelados).
- **SC-006**: Reimportar tickets con cambios solo en campos no indexables produce 0 unidades regeneradas; modificar la descripción de un ticket regenera solo las unidades de ese texto y deja 0 unidades obsoletas recuperables.
- **SC-007**: Tras reimportar tickets con resoluciones confirmadas y decisiones humanas de prueba, el 100 % de esos registros permanece idéntico.
- **SC-008**: En el dataset de prueba con datos personales y secretos ficticios, 0 secretos quedan almacenados en ningún campo; 0 datos personales o secretos aparecen en el texto indexado, en el texto enviado al proveedor de embeddings, en informes o en registros operativos; y el 100 % de los datos personales de prueba permanece en el texto original local.
- **SC-009a**: En un dataset de prueba controlado, con tickets de contenido claramente diferenciado, buscar con el texto indexado de un ticket elegible lo devuelve entre los resultados con el número de resultados por defecto en el 100 % de los casos.
- **SC-009b**: Al buscar a partir de un ticket, ese ticket no aparece nunca en sus propios resultados (100 % de los casos).
- *Nota*: la calidad de recuperación con datos reales (Recall@K y Precision@K) se medirá en las evals de RA-05 con línea base publicada, sin fijar umbral en esta feature (Principio I).
- **SC-010**: Para el 100 % de los IDs devueltos por la búsqueda en el dataset de prueba, la recuperación de resoluciones devuelve cada resolución con procedencia y estado de validación, y ninguna resolución importada aparece como confirmada por técnico.
- **SC-011**: Un lote de al menos 1.000 tickets se importa en una única ejecución sin intervención manual, y su duración queda registrada en la ejecución como línea base (sin umbral de tiempo fijado hasta disponer de datos, conforme al Principio I).
- **SC-012**: Un administrador que solo dispone del README puede ejecutar el modo de prueba y una importación real en el entorno reproducible del proyecto en su primer intento.

## Assumptions

- El entorno reproducible del proyecto es el aprobado en `docs/architecture.md` §1, con un único almacén de datos relacional y vectorial; esta feature incluye lo mínimo necesario para ejecutar la importación en él, sin UI ni API de análisis.
- La clave de origen se compone del sistema de origen y del identificador externo del ticket; si el fichero no indica el sistema de origen, se proporciona como parámetro de la ejecución y se aplica a todo el lote.
- La fuente es autoritativa para los datos de origen del ticket: en una actualización, los campos de origen del ticket se reemplazan por los nuevos valores y las resoluciones importadas se versionan según FR-014b; los datos humanos locales nunca se tocan.
- Las resoluciones importadas reciben por defecto el estado de validación «no validada por técnico»; el fichero puede aportar un estado de validación propio del origen, que se conserva como dato informativo sin equivaler nunca a confirmación por técnico.
- Los estados de origen se normalizan a un conjunto cerrado (por ejemplo: nuevo, en curso, en espera, resuelto, cerrado, cancelado) mediante una correspondencia que se definirá en el plan; un estado no reconocido provoca el rechazo del registro.
- El modo de prueba no persiste nada, incluido el registro de ejecución; su informe se muestra al administrador.
- Los registros con campos adicionales no previstos no se rechazan; se informan como advertencia.
- La búsqueda se ofrece como capacidad interna del sistema (para futuras tools de agentes, API y evals) y se demuestra en esta feature mediante pruebas automatizadas y una consulta administrativa por línea de comandos; no se ofrece interfaz gráfica, operaciones de la API ni campo de preguntas libres para usuarios.
- El valor por defecto de resultados de búsqueda (5) y el tamaño máximo de lote (10.000) son valores iniciales configurables, no umbrales de calidad.
- Esta feature no genera resúmenes con IA ni incluye agentes, orquestador, frontend de análisis, HITL, registro de resoluciones confirmadas por técnicos ni autenticación de usuarios; los datos humanos locales necesarios para las pruebas de preservación se crean como datos de prueba.
- El dataset real autorizado (RA-08) se identificará por separado; esta feature se verifica con datos de prueba y debe funcionar con el dataset real cuando esté disponible.
- Los nombres concretos del comando y sus parámetros, los nombres exactos de columnas y propiedades de los ficheros, el modelo de datos físico, el proveedor y la dimensión de los embeddings y la técnica de detección de datos sensibles se deciden en `/speckit-plan`.

## Fuera de alcance

- **Añadido al cierre de la feature (D-C1, 2026-12-20, decisión del responsable):** la parte de US6 no implementada —bloqueo de ejecuciones concurrentes (FR-043), estado `interrupted` y código 130 ante una interrupción a mitad de lote (FR-018 en ese caso, FR-041), consulta de jobs con `kb_query jobs/job` (FR-040 en esa parte) y el test de aceptación automatizado de SC-011—, la regresión dorada del importador y la validación de SC-012 con una persona que solo dispone del README. Se implementaron la persistencia del job con recuentos, duración y uso de embeddings, y los códigos 0/1/3. Detalle en `tasks.md` (T124–T133, T140, T142).
- Agentes Triage e Investigador, orquestador, tools de function calling y CAG.
- Frontend de análisis y operaciones de API de análisis.
- Human-in-the-Loop de asignación y registro de resoluciones confirmadas por técnicos (solo se preservan y leen).
- Autenticación de usuarios de demostración.
- Generación o indexación de resúmenes derivados por IA.
- Vectorización de soluciones, diagnósticos, notas, historial o documentación técnica.
- Conector, sincronización o escritura en ServiceNow.
- Importación a través de la API (opcional en la arquitectura; no requerida aquí).
- Operaciones de la API para búsqueda de antecedentes y recuperación de soluciones (FR-038).

## Trazabilidad de requisitos

Ningún requisito se declara cumplido por esta especificación. El estado pasará a «cumplido» en la matriz de `docs/academic-requirements.md` §6 solo tras ejecutar pruebas y registrar evidencia (Principios I y VII).

| ID | Cobertura en esta feature | Requisitos de la spec | Pendiente fuera de esta feature |
|---|---|---|---|
| **MVP-14** | Total prevista | FR-001–FR-044 | — |
| **IMP-01** | Total prevista | FR-001, FR-002, FR-004; SC-003, SC-012 | — |
| **IMP-02** | Total prevista | FR-003; SC-002 | — |
| **IMP-03** | Total prevista | FR-006–FR-009, FR-014a, FR-014b, FR-017a, FR-030; SC-001 | — |
| **IMP-04** | Total prevista | FR-002a, FR-002b, FR-016–FR-019a; SC-004, SC-008 | — |
| **IMP-05** | Total prevista | FR-024–FR-031 (incl. FR-024a); SC-005, SC-006 | — |
| **IMP-06** | Total prevista | FR-014, FR-022, FR-023; SC-007 | — |
| **IMP-07** | Total prevista | FR-039–FR-041; SC-011 | — |
| **RA-03** | Parcial | Ingesta, segmentación, embeddings, persistencia y retrieval (FR-024–FR-035; SC-009a, SC-009b) | Alimentar respuestas del sistema con evidencias (agentes, feature posterior); métricas de calidad de retrieval (RA-05) |
| **MVP-03** | Parcial | Persistencia relacional y vectorial en una única instancia (supuesto de arquitectura) | Resto de entidades del MVP |
| **MVP-04** | Parcial | Restricción aplicada al índice que crea esta feature (FR-025–FR-027; SC-005) | Verificación en el flujo de análisis |
| **MVP-05** | Parcial | Recuperación por ID con procedencia y estado de validación (FR-036; SC-010) | Uso tras búsqueda dentro del análisis del Investigador |
| **MVP-09** | Parcial | Importación CSV/JSON (FR-001–FR-003, FR-011–FR-013) | Dataset real autorizado (RA-08) |
| **MVP-11** | Parcial | Sin escrituras externas ni ejecución de comandos en la importación (FR-021, FR-044) | Resto de flujos |
| **MVP-12** | Parcial | Abstracción del proveedor de embeddings (FR-032) | Abstracción del proveedor LLM |
| **MVP-13 / KB-03, KB-04, KB-05** | Parcial | Preservación y lectura de resoluciones confirmadas; índice solo de descripción/resumen; recuperación por ID tras búsqueda (FR-022, FR-023, FR-025, FR-029, FR-036) | Registro de resoluciones por técnicos (KB-01, KB-02, KB-06) y elegibilidad tras confirmación |
| **AC-02** | Parcial | Tratamiento explícito de ausencia de evidencia y validación de datos (FR-016, FR-037) | Guardrails de salidas de IA |
| **AC-05** | Parcial | Registros operativos sin datos sensibles y trazabilidad de ejecuciones (FR-020, FR-040) | Trazas de agentes, latencia y costes |
| **AC-06** | Parcial | Contenido no confiable, sin ejecución autónoma ni escrituras externas (FR-021, FR-044) | Resto de flujos |
| **RA-01** | Parcial | Documentación del comando y del modo de prueba en el README (SC-012) | README completo |
| **RA-06 / MVP-10** | Parcial | Importación reproducible en el entorno del proyecto | UI, API y vídeo |
| **RA-08** | No cubierto | Habilita la carga del dataset real | Identificación y documentación del dataset autorizado |
| **FV-04, FV-05, FV-08, FV-12** | FV-08 y FV-12 totales previstas; FV-04 y FV-05 parciales | FR-001–FR-044 | Visualización y uso en el análisis |

## Ambigüedades pendientes para `/speckit-clarify`

Todas las ambigüedades (Q-01 a Q-08) se resolvieron el 2026-12-01 con aprobación del responsable del proyecto; las decisiones constan en la sección Clarifications.

- **Q-01 — Criterio de ticket histórico elegible**: resuelta el 2026-12-01 (ver Clarifications y FR-024).
- **Q-02 — Política de fallos parciales**: resuelta el 2026-12-01 (ver Clarifications, FR-017, FR-017b y FR-018).
- **Q-03 — Tickets que dejan de ser elegibles**: resuelta el 2026-12-01 (ver Clarifications y FR-024a).
- **Q-04 — Tratamiento de datos sensibles**: resuelta el 2026-12-01 (ver Clarifications, FR-019 y FR-019a).
- **Q-05 — Vía de consulta en esta feature**: resuelta el 2026-12-01 (ver Clarifications y FR-038).
- **Q-06 — Esquema lógico mínimo del fichero**: resuelta el 2026-12-01 (ver Clarifications, FR-002, FR-002a y FR-002b).
- **Q-07 — Actualización de resoluciones importadas**: resuelta el 2026-12-01 (ver Clarifications, FR-014a y FR-014b).
- **Q-08 — Claves duplicadas en un lote**: resuelta el 2026-12-01 (ver Clarifications y FR-017a).
