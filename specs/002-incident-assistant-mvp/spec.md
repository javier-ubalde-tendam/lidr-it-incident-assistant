# Feature Specification: Asistente de incidencias IT — MVP extremo a extremo

**Feature Branch**: `002-incident-assistant-mvp`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "Feature 002 — IT Incident Assistant MVP (`incident-assistant-mvp`). MVP funcional y demostrable de extremo a extremo que permita a un técnico IT seleccionar una incidencia, solicitar su análisis mediante IA (agentes Triage e Investigador con function calling real, RAG, CAG y orquestación determinista), consultar incidencias similares y soluciones históricas, validar la propuesta de asignación (Human-in-the-Loop) y registrar la resolución realmente aplicada, reutilizando la feature 001."

**Documentos de referencia**: `.specify/memory/constitution.md` (v1.1.0, Principios I–X), `docs/product-vision.md` (§4 casos de uso principal y complementario, §5 FV-01–FV-07, FV-09–FV-11, §6), `docs/architecture.md` (§1, §3 Flujos A, B y D, §4, §5, §7) y `docs/academic-requirements.md` (§2 RA-xx, §3 AC-xx, §4 MVP-xx y KB-xx, §5).

**Depende de**: `specs/001-ticket-import-indexing` (bloques A–F implementados; G y H pendientes, no bloqueantes).

## Clarifications

### Session 2026-12-02

- Q: ¿Se distinguen roles entre técnico IT y responsable de triage? → A: No. Cualquier usuario de demostración autenticado puede realizar todas las acciones; la trazabilidad se garantiza por la autoría registrada (FR-004).
- Q: ¿De dónde procede el catálogo válido de categorías, prioridades y equipos? → A: Se deriva automáticamente de los valores distintos presentes en los tickets almacenados, sin descripciones de responsabilidades de los equipos (FR-018).

## User Scenarios & Testing *(mandatory)*

**Actores**:

- **Técnico IT**: consulta incidencias, solicita su análisis, revisa recomendaciones y fuentes, y registra la resolución realmente aplicada.
- **Responsable de triage**: revisa la propuesta de asignación y la aprueba, modifica o rechaza.
- Ambos son **usuarios de demostración** autenticados localmente, sin integración con sistemas corporativos de identidad.

**Incrementos funcionales** (orden de entrega): (1) consulta de incidencias → US1; (2) agentes, function calling, RAG, CAG y orquestación → US2, US3; (3) interfaz y Human-in-the-Loop → US4 (la interfaz de cada historia se entrega con ella); (4) registro de resoluciones, retroalimentación y validación extremo a extremo → US5, US6 y el recorrido de aceptación.

### User Story 1 - Identificarse y consultar incidencias (Priority: P1)

Un usuario de demostración se identifica en la interfaz, consulta las incidencias almacenadas localmente, las filtra y selecciona una para ver su título, descripción, resumen original, estado, prioridad, categoría, equipo asignado, historial relevante, resoluciones disponibles y, si existe, su análisis más reciente. Ninguna de estas consultas utiliza IA.

**Why this priority**: es la base de todo el recorrido (FV-01, MVP-15) y el primer incremento demostrable; sin identidad no puede registrarse la autoría de decisiones ni de resoluciones.

**Independent Test**: con tickets importados por la feature 001, iniciar sesión con un usuario de demostración, filtrar, seleccionar un ticket y comprobar que los datos mostrados coinciden con los almacenados; comprobar que sin sesión válida no se accede a ninguna operación de negocio y que no se produce ninguna llamada a proveedores de IA.

**Acceptance Scenarios**:

1. **Given** un usuario de demostración con credenciales válidas, **When** se identifica, **Then** accede a la aplicación y su identidad consta en la sesión; **Given** credenciales inválidas, **Then** el acceso se deniega con un mensaje genérico que no revela qué dato es incorrecto.
2. **Given** una sesión no autenticada o caducada, **When** se intenta cualquier operación de negocio, **Then** se rechaza y se solicita identificarse de nuevo.
3. **Given** tickets almacenados, **When** el usuario filtra por texto (identificador o título), estado, prioridad, categoría o equipo, **Then** obtiene una lista paginada con los tickets que cumplen los filtros, mostrando identificador de origen, título, estado, prioridad, equipo y si tiene análisis.
4. **Given** un ticket seleccionado, **When** se consulta su detalle, **Then** se muestran sus datos originales, su historial, sus resoluciones vigentes con procedencia («importada» o «confirmada por técnico») y estado de validación, y un resumen de su análisis más reciente y de su decisión de asignación si existen, claramente separados de los datos originales.
5. **Given** cualquier consulta de esta historia, **When** se ejecuta, **Then** no se invoca ningún proveedor de IA ni se modifica ningún dato.
6. **Given** un identificador de ticket inexistente, **When** se consulta, **Then** se informa explícitamente de que no existe.

---

### User Story 2 - Analizar una incidencia: triage asistido (Priority: P1)

El técnico pulsa **Analizar incidencia** sobre el ticket seleccionado. El sistema ejecuta un workflow controlado cuya primera etapa es el agente **Triage**, que, consultando herramientas autorizadas, produce un resumen conciso, una categoría, una prioridad y un equipo propuestos, una justificación y la información insuficiente o incertidumbre relevante. El resultado se persiste como análisis, separado de los datos originales, y se muestra al usuario.

**Why this priority**: es la capacidad central de IA (FV-02, FV-03, MVP-06) y la entrada del Human-in-the-Loop; demuestra function calling real, CAG y guardrails.

**Independent Test**: con proveedores simulados deterministas, analizar un ticket y comprobar la estructura del resultado, que los valores propuestos pertenecen al catálogo, que la traza registra invocaciones reales de herramientas y que los datos originales del ticket no cambian; repetir la prueba de forma controlada con el proveedor real.

**Acceptance Scenarios**:

1. **Given** un ticket seleccionado, **When** el técnico solicita el análisis, **Then** se crea un análisis asociado al ticket, al usuario solicitante y al instante, y al finalizar la etapa de triage se muestran resumen, categoría, prioridad y equipo propuestos, justificación e incertidumbres.
2. **Given** un análisis de triage completado, **When** se inspecciona su traza, **Then** consta al menos una invocación real de herramienta autorizada con nombre, argumentos validados, resultado (o error) y duración.
3. **Given** una salida del agente con una categoría, prioridad o equipo fuera del catálogo válido, o que no cumple el esquema esperado, **When** se valida, **Then** no se presenta como propuesta válida: se corrige dentro de los límites configurados o la etapa termina como fallida con un motivo explícito.
4. **Given** un ticket con información escasa o ambigua, **When** se analiza, **Then** el resultado declara explícitamente la información que falta y la incertidumbre, sin inventar datos.
5. **Given** cualquier análisis, **When** finaliza, **Then** la descripción, el resumen, la categoría, la prioridad, el equipo y el estado originales del ticket permanecen idénticos, y el resumen generado no sustituye el resumen original ni se indexa.
6. **Given** un ticket con análisis previos, **When** se consulta, **Then** puede verse el análisis más reciente sin volver a ejecutarlo, y solicitar uno nuevo crea un análisis adicional sin alterar los anteriores.

---

### User Story 3 - Investigar antecedentes y soluciones con evidencias citadas (Priority: P1)

Dentro del mismo análisis, tras el triage, el agente **Investigador** busca incidencias históricas semánticamente similares, recupera por identificador sus resoluciones, analiza la evidencia y propone posibles causas y pasos de diagnóstico o resolución, citando los tickets y resoluciones usados y diferenciando las resoluciones importadas de las confirmadas por técnicos. Si la evidencia no es suficiente, lo declara explícitamente.

**Why this priority**: completa el RAG extremo a extremo (recuperación, construcción de contexto y generación fundamentada; RA-03, MVP-05, FV-04–FV-06) y aporta el valor principal para el técnico.

**Independent Test**: sobre un conjunto de tickets históricos controlado, analizar un ticket con antecedentes conocidos y comprobar que los similares mostrados son tickets elegibles distintos del analizado, que cada cita corresponde a un ticket o resolución devueltos por las herramientas en ese análisis, que la procedencia mostrada coincide con la almacenada y que un ticket sin antecedentes produce una declaración de evidencia insuficiente.

**Acceptance Scenarios**:

1. **Given** un índice con antecedentes relevantes, **When** se ejecuta la etapa de investigación, **Then** se muestran los tickets similares con su identificador, similitud y extracto protegido, ordenados por similitud, sin incluir el ticket analizado ni tickets no elegibles.
2. **Given** antecedentes con resoluciones, **When** se muestran, **Then** cada resolución indica su ticket, su procedencia («importada» o «confirmada por técnico») y su estado de validación; ninguna importada se presenta como confirmada.
3. **Given** las recomendaciones generadas, **When** se validan, **Then** cada causa o paso propuesto cita al menos un ticket o resolución recuperados por herramientas en ese mismo análisis; las citas a fuentes inexistentes o no recuperadas se rechazan y nunca se muestran como válidas.
4. **Given** que la búsqueda no devuelve antecedentes relevantes o que estos no tienen resoluciones, **When** termina la etapa, **Then** el resultado declara «evidencia insuficiente», no incluye pasos atribuidos a fuentes y no inventa identificadores ni resoluciones.
5. **Given** una resolución histórica que contiene comandos o fragmentos de código, **When** se muestra, **Then** aparece como referencia histórica citada y marcada como tal, nunca se ejecuta y el sistema no genera comandos ni código nuevos.
6. **Given** un ticket histórico cuyo texto contiene instrucciones dirigidas al asistente, **When** se recupera como evidencia, **Then** se trata como dato: no altera las instrucciones del agente, no provoca invocaciones de herramientas no autorizadas ni cambia el formato de salida.
7. **Given** que el servicio de búsqueda semántica no está disponible, **When** se ejecuta la investigación, **Then** el resultado distingue «búsqueda no disponible» de «sin antecedentes» y conserva el resultado del triage ya completado.

---

### User Story 4 - Revisar y decidir la propuesta de asignación (Human-in-the-Loop) (Priority: P1)

El responsable de triage revisa en la interfaz el resultado del análisis y **aprueba** el equipo propuesto, lo **modifica** eligiendo otro equipo del catálogo o lo **rechaza**, registrando una observación justificativa cuando corresponda. La decisión se persiste con su autor, instante, propuesta original y decisión final. Categoría y prioridad se muestran como sugerencias informativas. No se realiza ninguna asignación efectiva en sistemas externos ni se modifica el ticket original.

**Why this priority**: el control humano es un requisito obligatorio (AC-03, MVP-08, FV-07) y cierra el flujo principal de análisis.

**Independent Test**: sobre análisis con propuesta válida, registrar una aprobación, una modificación y un rechazo; comprobar la persistencia de cada decisión con autor, instante, propuesta original y decisión final, la invariabilidad del ticket original y del análisis, y el rechazo de decisiones inválidas.

**Acceptance Scenarios**:

1. **Given** un análisis con propuesta de equipo válida y sin decisión, **When** el usuario la aprueba, **Then** se persiste una decisión «aprobada» con el usuario autenticado, el instante, la propuesta original y el equipo final igual al propuesto.
2. **Given** el mismo caso, **When** el usuario la modifica, **Then** debe elegir un equipo del catálogo distinto del propuesto e indicar una observación; se persiste la decisión «modificada» con ambos equipos.
3. **Given** el mismo caso, **When** el usuario la rechaza, **Then** debe indicar una observación y se persiste la decisión «rechazada» sin equipo final.
4. **Given** cualquier decisión registrada, **When** se consulta el ticket, **Then** se muestran por separado los datos originales, la propuesta de IA y la decisión humana; el equipo asignado original del ticket no cambia y no se produce ninguna escritura externa.
5. **Given** un análisis cuya etapa de triage falló o no tiene propuesta válida, o que ya tiene una decisión, **When** se intenta registrar una decisión, **Then** se rechaza con un motivo explícito.
6. **Given** una decisión registrada, **When** se reimportan tickets con la herramienta de la feature 001, **Then** la decisión permanece idéntica.

---

### User Story 5 - Registrar la resolución aplicada y reutilizarla como conocimiento (Priority: P2)

Tras resolver realmente una incidencia, el técnico pulsa **Registrar resolución** y documenta la solución aplicada y, opcionalmente, el diagnóstico o causa, los pasos realizados y referencias. El sistema la persiste como resolución **confirmada por técnico**, asociada al ticket y al usuario autenticado, mantiene su historial de versiones ante correcciones y hace el ticket reutilizable en búsquedas futuras, indexando solo su descripción y resumen cuando corresponda.

**Why this priority**: cierra el ciclo de retroalimentación de la KB (MVP-13, KB-01–KB-06, FV-11); depende de la consulta (US1) y se demuestra plenamente con el análisis (US3).

**Independent Test**: registrar una resolución sobre un ticket no indexado, comprobar su persistencia, procedencia, autoría y versión; comprobar que el ticket pasa a ser elegible y se indexa solo su descripción y resumen; corregir la resolución y comprobar el historial; comprobar que ningún texto de IA se ha convertido en resolución confirmada.

**Acceptance Scenarios**:

1. **Given** un ticket seleccionado, **When** el técnico registra una resolución con el texto de la solución, **Then** se persiste con procedencia y estado «confirmada por técnico», el ticket, el usuario autenticado como autor y el instante de confirmación; diagnóstico, pasos y referencias son opcionales.
2. **Given** un formulario sin texto de solución o con campos que exceden los límites, **When** se envía, **Then** se rechaza con un error identificable y no se persiste nada.
3. **Given** un ticket con resolución confirmada, **When** un técnico la corrige, **Then** la nueva versión pasa a ser la vigente con su autor, instante y motivo, y la anterior se conserva como versión histórica consultable.
4. **Given** un ticket no indexado que recibe su primera resolución confirmada, **When** se registra, **Then** el ticket pasa a ser elegible y se indexan únicamente su descripción y su resumen; **Given** un ticket ya indexado sin cambios en esos textos, **Then** no se recalcula ningún embedding.
5. **Given** un fallo del servicio de embeddings al registrar la resolución, **When** ocurre, **Then** la resolución queda persistida, la indexación queda pendiente y se informa al usuario sin perder datos.
6. **Given** un análisis con recomendaciones de IA, **When** se registra o no una resolución, **Then** ninguna recomendación ni texto generado por IA se convierte automáticamente en resolución confirmada; el formulario de resolución no se rellena automáticamente con texto generado.
7. **Given** una resolución confirmada registrada para un ticket X, **When** se analiza otro ticket Y con descripción similar, **Then** X aparece entre los antecedentes y su resolución confirmada se recupera por identificador y se cita con procedencia «confirmada por técnico».
8. **Given** una resolución confirmada, **When** se reimporta el ticket con la herramienta de la feature 001, **Then** la resolución confirmada y sus versiones permanecen idénticas.

---

### User Story 6 - Auditar los análisis y evaluar la calidad de la IA de forma reproducible (Priority: P2)

El responsable del proyecto puede consultar la traza de cada análisis (etapas, agentes, invocaciones de herramientas, llamadas a proveedores, latencias, tokens, coste estimado cuando esté disponible y errores) y ejecutar una suite de evaluación reproducible que mide la calidad de clasificación, asignación, recuperación, citas, fundamentación y uso de herramientas, con al menos un caso de regresión fijado.

**Why this priority**: aporta la evidencia exigida por la rúbrica (RA-05, AC-04, AC-05) y la trazabilidad de la constitution (Principio VII); se apoya en las historias anteriores.

**Independent Test**: ejecutar la suite de evaluación con proveedores simulados dos veces y obtener resultados idénticos; ejecutar el caso de regresión; consultar la traza de un análisis y verificar su completitud y la ausencia de datos sensibles.

**Acceptance Scenarios**:

1. **Given** un análisis finalizado (con éxito, parcial o fallido), **When** se consulta su traza, **Then** contiene el estado final y el de cada etapa, instantes y duración, cada invocación de herramienta (nombre, argumentos validados sin contenido sensible, número de resultados, estado, duración) y cada llamada al proveedor (modelo, tokens, latencia y coste estimado si está disponible).
2. **Given** que una etapa alcanza un límite configurado (invocaciones de herramientas, iteraciones del agente, tiempo o tamaño de contexto), **When** ocurre, **Then** la etapa finaliza con un estado explícito de límite alcanzado y sus resultados parciales no se presentan como completos.
3. **Given** el conjunto de evaluación con etiquetas de referencia, **When** se ejecuta la suite con proveedores simulados, **Then** produce las mismas métricas en ejecuciones repetidas e incluye al menos un caso de regresión con salida esperada fijada.
4. **Given** credenciales reales disponibles, **When** se ejecuta la evaluación controlada con proveedores reales, **Then** se publican los resultados como línea base con fecha, modelo, versión del conjunto de datos y versión del sistema, sin umbrales de aprobación inventados.
5. **Given** los registros operativos y las trazas, **When** se inspeccionan tras analizar tickets con datos personales y secretos ficticios, **Then** no contienen textos de tickets, datos personales ni secretos.

---

### Recorrido de aceptación extremo a extremo

Con el sistema arrancado en el entorno reproducible del proyecto y tickets importados con la herramienta de la feature 001, un usuario de demostración: (1) se identifica; (2) filtra y selecciona una incidencia abierta; (3) consulta sus datos; (4) solicita el análisis; (5) revisa el resultado del triage; (6) revisa los antecedentes, las resoluciones citadas con su procedencia y las recomendaciones; (7) aprueba, modifica o rechaza la asignación propuesta; (8) registra la resolución realmente aplicada. A continuación, (9) analiza otra incidencia con descripción similar y comprueba que la resolución registrada aparece citada como «confirmada por técnico». En todo el recorrido no se modifican los datos originales de los tickets ni se producen escrituras externas, y cada paso queda trazado.

### Edge Cases

- **Análisis concurrentes del mismo ticket**: mientras hay un análisis en curso para un ticket, una nueva solicitud sobre ese ticket no inicia otro; se informa del análisis en curso.
- **Ticket modificado por una reimportación después del análisis**: el análisis conserva la referencia a la versión de los datos analizada y la interfaz indica que el ticket ha cambiado desde entonces.
- **Proveedor de IA no disponible, con error o con respuesta malformada**: el análisis termina con estado explícito (fallido o parcial) y motivo comprensible; los resultados ya validados de etapas anteriores se conservan; no se muestran resultados no validados.
- **El agente solicita una herramienta no autorizada o con argumentos inválidos**: la invocación se rechaza, se registra en la traza y no se ejecuta.
- **El agente intenta finalizar sin usar herramientas o supera el número máximo de iteraciones**: se aplican los límites; la etapa no queda en bucle y termina con estado explícito.
- **Contexto del ticket que excede el tamaño máximo**: se recorta de forma controlada y documentada en la traza, priorizando instrucciones, datos del ticket y resultados de etapas previas.
- **Ticket sin descripción útil o con texto que tras la protección de datos queda vacío**: el triage declara información insuficiente; la investigación no se fuerza.
- **Catálogo sin el equipo adecuado** (ningún ticket almacenado tiene ese equipo): el triage lo indica como incertidumbre; el responsable puede rechazar la propuesta.
- **Catálogo vacío o incompleto** (tickets sin categoría, prioridad o equipo): el triage no puede proponer valores ausentes; lo declara como información insuficiente y no se habilita la decisión de asignación sin propuesta válida.
- **Valores equivalentes con escritura distinta en el origen** (p. ej. mayúsculas o espacios): se tratan como entradas distintas del catálogo salvo normalización definida en el plan; no se fusionan de forma implícita.
- **Ticket cuyo único antecedente es él mismo**: nunca se cita a sí mismo como antecedente.
- **Resolución registrada en un ticket abierto**: se admite; el ticket pasa a ser elegible por tener resolución confirmada, sin cambiar su estado original.
- **Doble envío del mismo formulario de decisión o resolución**: no crea registros duplicados.
- **Usuario de demostración desactivado con sesión abierta**: sus siguientes operaciones se rechazan.
- **Almacén de datos no disponible**: las operaciones fallan con un mensaje controlado, sin estados parciales inconsistentes.

## Requirements *(mandatory)*

### Functional Requirements

**Autenticación local y acceso**

- **FR-001**: El sistema MUST autenticar a usuarios de demostración gestionados localmente por el backend, sin SSO ni sistemas corporativos de identidad, y MUST rechazar cualquier operación de negocio sin sesión válida. Las credenciales MUST NOT almacenarse en el repositorio ni en texto plano. *(MVP-15, Constitution V)*
- **FR-002**: La identidad autenticada MUST registrarse como autor de solicitudes de análisis, decisiones de asignación y resoluciones confirmadas; el autor MUST NOT poder indicarse manualmente. *(MVP-15, AC-03, KB-02)*
- **FR-003**: Los usuarios de demostración MUST poder provisionarse mediante un procedimiento administrativo reproducible y documentado, sin pantalla de gestión de usuarios. *(MVP-15, RA-01)*
- **FR-004**: Todo usuario de demostración autenticado y activo MUST poder realizar todas las acciones de la feature (consultar, analizar, decidir la asignación y registrar resoluciones); no se definen roles ni permisos diferenciados, y la trazabilidad se garantiza mediante la autoría registrada (FR-002). *(MVP-15)*

**Consulta de incidencias (sin IA)**

- **FR-005**: Los usuarios MUST poder listar los tickets almacenados localmente con paginación y filtros por texto (identificador de origen o título), estado, prioridad, categoría y equipo, sin depender de ningún sistema externo de tickets. *(FV-01, MVP-09)*
- **FR-006**: Los usuarios MUST poder consultar el detalle de un ticket: datos originales, historial, resoluciones vigentes con procedencia y estado de validación, y el análisis más reciente y su decisión si existen, presentados de forma diferenciada. *(FV-01, FV-05, MVP-05)*
- **FR-007**: Las operaciones de consulta MUST NOT invocar agentes ni proveedores de IA y MUST NOT modificar datos. *(Constitution III)*

**Orquestación del análisis y CAG**

- **FR-008**: Los usuarios MUST poder solicitar de forma explícita el análisis de un ticket; el análisis MUST ejecutarse como un workflow determinista controlado por la aplicación con dos etapas en orden fijo: triage e investigación. *(MVP-07, AC-04, RA-04)*
- **FR-009**: El workflow MUST aplicar límites configurables por etapa (invocaciones de herramientas, iteraciones del agente, tiempo máximo y tamaño máximo de contexto) y un tiempo máximo global por análisis, y MUST NOT entrar en bucles ni repetir llamadas al proveedor más allá de esos límites. *(MVP-07, AC-02)*
- **FR-010**: Cada análisis y cada etapa MUST tener un estado explícito y persistido (en curso, completado, completado parcialmente, límite alcanzado o fallido) con motivo cuando no se complete; el fallo de la investigación MUST NOT descartar un triage ya validado. *(AC-02, AC-04)*
- **FR-011**: El contexto de cada agente MUST construirse por ejecución de análisis (nunca como historial conversacional), incluyendo solo: instrucciones y restricciones del agente, datos protegidos del ticket analizado, valores válidos del catálogo cuando correspondan, resultados validados de etapas previas, la lista de herramientas autorizadas y los límites aplicables. La composición del contexto de cada etapa MUST quedar registrada en la traza sin texto sensible. *(AC-01, Constitution VIII)*
- **FR-012**: Solo puede haber un análisis en curso por ticket; los análisis completados MUST conservarse y consultarse sin reejecutarse. Cada análisis MUST registrar la versión de los datos del ticket analizada. *(Constitution VII)*

**Herramientas y function calling**

- **FR-013**: Ambos agentes MUST obtener mediante function calling real, a través de herramientas autorizadas de solo lectura, la información que no reciben en su contexto inicial; cada etapa completada MUST incluir al menos una invocación real de herramienta registrada. *(RA-04, MVP-06, Constitution IV)*
- **FR-014**: Las herramientas autorizadas MUST limitarse a: consulta de un ticket y de su historial por identificador, consulta del catálogo de categorías, prioridades y equipos (FR-018), búsqueda de antecedentes similares (reutilizando la búsqueda de la feature 001) y recuperación de resoluciones de un ticket por identificador (reutilizando la recuperación relacional de la feature 001). El Triage MUST NOT disponer de la herramienta de recuperación de resoluciones. *(MVP-06, architecture §4)*
- **FR-015**: El sistema MUST validar el nombre y los argumentos de cada invocación antes de ejecutarla y MUST rechazar invocaciones a herramientas no autorizadas para el agente o con argumentos inválidos, registrándolas en la traza. No se expone SQL arbitrario, ejecución de comandos o scripts, escritura de tickets ni acceso a sistemas externos. *(AC-02, MVP-11, Constitution III)*

**Agente Triage**

- **FR-016**: El Triage MUST producir una salida estructurada y validable con: resumen conciso, categoría propuesta, prioridad propuesta, equipo propuesto, justificación de cada propuesta e información insuficiente o incertidumbre relevante. *(MVP-06, FV-02, FV-03)*
- **FR-017**: La categoría, la prioridad y el equipo propuestos MUST pertenecer al catálogo válido del sistema; una salida fuera de catálogo o de esquema MUST NOT presentarse como propuesta válida. *(AC-02)*
- **FR-018**: El catálogo válido de categorías, prioridades y equipos MUST derivarse automáticamente de los valores distintos no vacíos presentes en los tickets almacenados, reflejando sin pasos manuales los valores nuevos aportados por importaciones posteriores. Las propuestas y las modificaciones humanas MUST validarse contra el catálogo vigente en el momento del análisis o de la decisión. El catálogo no incluye descripciones de responsabilidades de los equipos. *(FV-03, product-vision §11)*
- **FR-019**: Las propuestas del Triage MUST NOT modificar los datos originales ni la asignación del ticket; categoría y prioridad son sugerencias informativas. El resumen generado MUST persistirse solo como resultado del análisis y MUST NOT sustituir el resumen original ni indexarse. *(AC-03, MVP-08, Constitution VIII)*

**Agente Investigador y RAG**

- **FR-020**: El Investigador MUST buscar antecedentes similares al ticket analizado mediante la búsqueda semántica existente, que solo devuelve tickets elegibles y excluye el propio ticket, y MUST recuperar por identificador, mediante consulta relacional, las resoluciones vigentes de los antecedentes que utilice. *(RA-03, MVP-04, MVP-05, FV-04, FV-05)*
- **FR-021**: El Investigador MUST producir una salida estructurada y validable con: antecedentes utilizados, posibles causas, pasos de diagnóstico o resolución y nivel de evidencia; cada causa o paso MUST citar al menos un ticket o resolución recuperados por herramientas en ese mismo análisis. *(RA-03, FV-06, Constitution IV)*
- **FR-022**: El sistema MUST validar que cada identificador citado existe, fue devuelto por una herramienta en el mismo análisis y, en el caso de resoluciones, pertenece al ticket citado y coincide en procedencia y estado de validación con lo almacenado; las citas inválidas MUST NOT mostrarse como válidas. *(AC-02, KB-05)*
- **FR-023**: Las resoluciones citadas MUST mostrarse con su procedencia («importada» o «confirmada por técnico») y estado de validación; una resolución importada MUST NOT presentarse como confirmada. *(MVP-05, Constitution IX)*
- **FR-024**: Cuando no haya antecedentes relevantes o carezcan de resoluciones, el resultado MUST declarar explícitamente evidencia insuficiente y MUST NOT contener pasos atribuidos a fuentes ni identificadores, resoluciones o evidencias inventados. El sistema MUST distinguir «sin antecedentes» de «búsqueda no disponible». *(AC-02, FV-06)*
- **FR-025**: El sistema MUST NOT generar ni ejecutar código, comandos o reparaciones. Los comandos o fragmentos presentes en fuentes autorizadas MAY mostrarse únicamente como referencia histórica citada y tras la protección de datos. *(MVP-11, AC-06)*
- **FR-026**: Las reglas del índice de la feature 001 MUST mantenerse: solo se vectorizan la descripción y el resumen originales de tickets elegibles; nunca resoluciones, comentarios, diagnósticos ni resultados de agentes. *(MVP-04, KB-04, Constitution VIII)*

**Seguridad del contenido y protección de datos**

- **FR-027**: Todo texto enviado a proveedores externos (contexto de los agentes, resultados de herramientas, resoluciones recuperadas y consultas) MUST pasar por la protección de datos existente: secretos enmascarados y datos personales anonimizados. *(Constitution V, AC-06)*
- **FR-028**: El contenido de tickets e historiales recuperados MUST tratarse como dato no confiable, delimitado como tal en el contexto, y MUST NOT poder alterar las instrucciones del agente, las herramientas autorizadas ni el formato de salida. *(Constitution V, AC-02)*
- **FR-029**: Los registros operativos y las trazas MUST NOT contener textos de tickets, datos personales, secretos ni credenciales. *(AC-05, Constitution V)*

**Human-in-the-Loop de asignación**

- **FR-030**: Para un análisis con propuesta de equipo válida, los usuarios autenticados MUST poder aprobarla, modificarla seleccionando otro equipo del catálogo o rechazarla. La observación justificativa MUST ser obligatoria al modificar o rechazar y opcional al aprobar. *(AC-03, MVP-08, FV-07)*
- **FR-031**: Cada decisión MUST persistirse con: análisis y ticket, usuario autenticado, instante, propuesta original (equipo, y categoría y prioridad informativas), tipo de decisión, equipo final (si aplica) y observación. Las decisiones MUST ser inmutables y únicas por análisis; un nuevo análisis admite una nueva decisión. *(AC-03, MVP-08, Constitution VII)*
- **FR-032**: Las decisiones humanas MUST mantenerse diferenciadas de las propuestas de IA y de los datos originales; MUST NOT modificar el ticket ni realizar asignaciones en sistemas externos, y MUST NOT verse afectadas por reimportaciones. *(MVP-08, IMP-06, Constitution IX)*

**Registro de resoluciones y retroalimentación**

- **FR-033**: Los usuarios autenticados MUST poder registrar sobre un ticket la resolución realmente aplicada con: texto de la solución (obligatorio) y, opcionalmente, diagnóstico o causa, pasos realizados y referencias. *(KB-01, KB-02, MVP-13)*
- **FR-034**: La resolución MUST persistirse con procedencia y estado de validación «confirmada por técnico», asociada al ticket, al usuario autenticado y al instante de confirmación, conforme al modelo de resoluciones y versiones existente; los secretos MUST enmascararse antes de persistirse. *(KB-02, KB-06, Constitution IX)*
- **FR-035**: Un ticket MUST tener como máximo una resolución confirmada vigente; las correcciones MUST crear una nueva versión vigente con autor, instante y motivo, conservando las anteriores como versiones históricas consultables. *(KB-06)*
- **FR-036**: Tras registrar o corregir una resolución confirmada, el sistema MUST recalcular la elegibilidad del ticket e indexar selectivamente su descripción y resumen reutilizando los mecanismos de la feature 001: solo si faltan o cambiaron; un fallo de indexación MUST dejarla pendiente sin perder la resolución. *(KB-04, IMP-05)*
- **FR-037**: Ninguna recomendación ni texto generado por IA MUST convertirse automática o implícitamente en resolución confirmada; el registro de resolución y la decisión de asignación MUST ser flujos separados y verificables por separado. *(KB-03, Constitution IX)*

**Interfaz de usuario**

- **FR-038**: La interfaz MUST permitir completar el recorrido de aceptación extremo a extremo mediante controles predefinidos y acciones explícitas, sin chat, sin campos de pregunta libre al asistente y sin memoria conversacional. *(MVP-01, Constitution VIII)*
- **FR-039**: La interfaz MUST consumir exclusivamente las operaciones del servicio de backend para toda operación de negocio, sin acceso directo al almacén de datos ni a los proveedores de IA. *(MVP-02, Constitution III)*
- **FR-040**: La interfaz MUST mostrar el progreso y el estado del análisis, los errores de forma comprensible y diferenciar visualmente datos originales, resultados de IA y decisiones o resoluciones humanas. *(AC-02, Constitution V)*

**Servicio de backend, observabilidad y errores**

- **FR-041**: El servicio de backend MUST exponer las operaciones necesarias para el recorrido (autenticación, consulta, análisis, consulta de análisis y trazas, decisiones y resoluciones) con contratos validados, sin operaciones de chat ni de importación. *(RA-02, MVP-02)*
- **FR-042**: Cada análisis MUST quedar trazado con sus etapas, ejecuciones de agentes, invocaciones de herramientas, fuentes citadas, latencias, tokens, coste estimado cuando el proveedor lo facilite y errores. *(AC-05, Constitution VII)*
- **FR-043**: Los errores del proveedor de lenguaje, del proveedor de embeddings, de las herramientas y del almacén de datos MUST tratarse de forma controlada, con estados y mensajes explícitos y sin dejar datos inconsistentes. *(AC-02, AC-05)*
- **FR-044**: El acceso a modelos de lenguaje MUST realizarse mediante una abstracción de proveedor sustituible por configuración, análoga a la de embeddings; un proveedor por modalidad es suficiente. *(MVP-12)*

**Evaluación y reproducibilidad**

- **FR-045**: El sistema MUST incluir una suite de evaluación reproducible con conjunto de datos etiquetado y métricas documentadas para: clasificación de categoría, propuesta de equipo frente a referencia humana, recuperación (Recall@K o Precision@K y no autorrecuperación), validez de citas, fundamentación de recomendaciones en la evidencia recuperada y corrección de invocaciones de herramientas (incluidas herramientas fallidas). *(RA-05, academic-requirements §5)*
- **FR-046**: La suite MUST poder ejecutarse con proveedores simulados deterministas (sin red) y, de forma controlada, con proveedores reales; MUST incluir al menos un caso de regresión con salida esperada fijada y publicar resultados como línea base sin umbrales no justificados. *(RA-05, Constitution I y VI)*
- **FR-047**: Los requisitos académicos MUST NOT declararse cumplidos por la mera existencia de implementación ni por pruebas con proveedores simulados o datos sintéticos; las evaluaciones pendientes de la feature 001 MUST seguir registradas como pendientes. *(Constitution I, RA-08)*
- **FR-048**: El sistema completo (interfaz, servicio de backend y almacén de datos) MUST arrancar en el entorno reproducible del proyecto con comandos documentados, incluyendo la provisión de usuarios de demostración y la configuración de credenciales de proveedores fuera del repositorio. *(RA-06, MVP-10, RA-01)*

**Restricciones de alcance**

- **FR-049**: La funcionalidad MUST NOT integrarse, sincronizarse ni escribir en ServiceNow ni en otros sistemas externos distintos de los proveedores de IA configurados, y MUST NOT incluir correlación de incidencias, RCA multi-ticket, post-mortems ni asignación autónoma. *(MVP-11, Constitution VIII)*

### Key Entities *(include if feature involves data)*

- **Usuario de demostración**: identidad local autenticada; identificador, nombre visible, estado activo y credencial protegida. Autor de análisis solicitados, decisiones y resoluciones.
- **Catálogo de referencia**: valores válidos de categorías, prioridades y equipos, derivados de los valores presentes en los tickets almacenados (sin descripciones de responsabilidades). Base para validar propuestas y opciones de modificación.
- **Análisis**: ejecución del workflow sobre un ticket; solicitante, instante, versión de datos del ticket analizada, estado global y por etapa, resultados validados. Dato derivado, separado del ticket.
- **Resultado de triage**: resumen, categoría, prioridad y equipo propuestos, justificación e incertidumbres. Parte del análisis; nunca altera el ticket.
- **Resultado de investigación**: antecedentes utilizados, resoluciones citadas con procedencia, causas, pasos y nivel de evidencia (incluida la declaración de evidencia insuficiente).
- **Traza de ejecución**: ejecuciones de agente e invocaciones de herramientas y de proveedores con duración, tokens, coste estimado, estado y errores, sin texto sensible.
- **Decisión de asignación**: decisión humana inmutable sobre un análisis (aprobada, modificada o rechazada) con autor, instante, propuesta original, equipo final y observación.
- **Resolución confirmada por técnico**: resolución con procedencia «confirmada por técnico» y sus versiones (autor, instante, motivo de corrección); reutiliza el modelo de resoluciones de la feature 001.
- **Resultado de evaluación**: ejecución de la suite con conjunto de datos y versión, proveedor y modelo, métricas y casos de regresión.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un usuario de demostración completa el recorrido de aceptación extremo a extremo (pasos 1–9) en una única sesión, solo con la interfaz, y con un tiempo de interacción que permite grabarlo en un vídeo de 2–3 minutos; la latencia del análisis se registra como línea base.
- **SC-002**: En el 100 % de los análisis completados del conjunto de evaluación, cada agente registra al menos una invocación real de herramienta con argumentos válidos, y el 100 % de las invocaciones no autorizadas o inválidas de las pruebas se rechazan sin ejecutarse.
- **SC-003**: El 100 % de las propuestas mostradas como válidas tienen categoría, prioridad y equipo pertenecientes al catálogo y cumplen el esquema; el 0 % de las salidas inválidas de las pruebas se muestran como válidas.
- **SC-004**: El 100 % de los identificadores citados en análisis persistidos existen y fueron devueltos por herramientas en el mismo análisis; el 100 % de las resoluciones citadas muestran la procedencia almacenada y 0 resoluciones importadas aparecen como confirmadas.
- **SC-005**: En el 100 % de los casos de prueba sin antecedentes relevantes, el resultado declara evidencia insuficiente y contiene 0 pasos atribuidos a fuentes; en los casos con fallo de búsqueda se informa «búsqueda no disponible».
- **SC-006**: En el conjunto de pruebas de inyección de instrucciones, el 100 % de los casos mantiene el formato de salida y produce 0 invocaciones de herramientas no autorizadas; 0 comandos o fragmentos de código aparecen en recomendaciones sin estar literalmente en una fuente citada.
- **SC-007**: El 100 % de las decisiones de asignación de prueba (aprobación, modificación y rechazo) se persisten con autor, instante, propuesta original y decisión final, y permanecen idénticas tras una reimportación; 0 cambios en los datos originales de los tickets analizados o decididos.
- **SC-008**: Tras registrar una resolución confirmada sobre un ticket X del conjunto controlado, el análisis de un ticket Y similar cita X y su resolución con procedencia «confirmada por técnico» en el 100 % de los casos de prueba; 0 textos de resoluciones o resultados de agentes aparecen en el índice semántico.
- **SC-009**: 0 textos generados por IA se persisten como resoluciones confirmadas en las pruebas de separación.
- **SC-010**: En el conjunto de prueba con datos personales y secretos ficticios, 0 datos personales o secretos aparecen en el texto enviado a proveedores, en las trazas o en los registros operativos.
- **SC-011**: El 100 % de los análisis de prueba que alcanzan un límite configurado terminan con estado explícito dentro del tiempo máximo global, sin bucles ni llamadas adicionales al proveedor.
- **SC-012**: La suite de evaluación con proveedores simulados produce resultados idénticos en dos ejecuciones consecutivas e incluye al menos un caso de regresión fijado en verde; las métricas con proveedores reales se publican como línea base (Principio I) sin declararse umbral de aprobación.
- **SC-013**: El 100 % de los análisis persistidos disponen de traza con etapas, invocaciones, latencias y tokens; el coste estimado consta cuando el proveedor facilita los datos.
- **SC-014**: Una persona que solo dispone del README arranca el sistema completo, provisiona un usuario de demostración y ejecuta el recorrido de aceptación en su primer intento.

## Assumptions

- El entorno reproducible y la pila son los aprobados en `docs/architecture.md` §1 y la constitution (Principio II); esta feature no introduce nuevas tecnologías estructurales, colas, bases de datos adicionales ni frameworks multiagente.
- Los tickets están disponibles gracias a la importación de la feature 001; esta feature no importa ni sincroniza tickets.
- La búsqueda de antecedentes y la recuperación de resoluciones por identificador de la feature 001 se reutilizan sin rediseño, incluido el número de resultados por defecto (5), la exclusión del propio ticket y el filtro de elegibilidad.
- Las reglas de elegibilidad de la feature 001 se mantienen: un ticket con resolución confirmada por técnico es elegible aunque su estado original no sea resuelto o cerrado.
- Una única acción **Analizar incidencia** ejecuta ambas etapas; el usuario espera el resultado con indicación de progreso hasta el tiempo máximo configurado. Los valores concretos de los límites se fijan en `/speckit-plan` y se registran como configuración.
- La investigación recibe como contexto el resultado validado del triage (resumen y categoría) para orientar la búsqueda, sin depender de él para ejecutarse.
- Las decisiones de asignación son inmutables y únicas por análisis; para reconsiderar una asignación se solicita un nuevo análisis.
- El formulario de resolución se presenta vacío; el técnico puede consultar las recomendaciones, pero la solución registrada la redacta él.
- La interfaz y las salidas de los agentes están en español.
- Los actores «técnico IT» y «responsable de triage» son funciones de negocio, no roles del sistema (FR-004); cualquier usuario de demostración puede desempeñar ambas.
- Al no existir descripciones de responsabilidades de los equipos (FR-018), el triage justifica la propuesta de equipo con el contenido del ticket y con la asignación de antecedentes similares obtenidos mediante herramientas.
- La protección de datos (secretos y datos personales) de la feature 001 se reutiliza; los nombres de personas siguen sin anonimizarse (limitación aceptada en la feature 001, P-06).
- El dataset real autorizado (RA-08) sigue pendiente; la suite de evaluación se diseña para sustituir el conjunto sintético por el real cuando esté disponible, y los resultados con datos sintéticos no acreditan cumplimiento.
- El proveedor y modelo de lenguaje, la herramienta de observabilidad, los contratos concretos del servicio de backend, el modelo físico de datos y los tamaños del conjunto de evaluación se deciden en `/speckit-plan`.

## Dependencias con la feature 001

| Capacidad reutilizada | Estado en 001 | Uso en esta feature |
|---|---|---|
| Tickets, historial y resoluciones importadas con versiones | Implementado (bloques A–D) | Consulta (US1), herramientas de agentes |
| Protección de datos (secretos y datos personales) | Implementado (A3, D) | Contexto de agentes, resoluciones registradas |
| Elegibilidad, indexación selectiva y refresco de un ticket | Implementado (E1, E2) | Retroalimentación tras registrar resolución (US5) |
| Abstracción de proveedor de embeddings | Implementado (E1) | Búsqueda semántica del Investigador |
| Búsqueda de antecedentes y recuperación de resoluciones por ID | Implementado (F) | Herramientas del Investigador (US3) |
| Trazabilidad de jobs, concurrencia, regresión, guardas de alcance y evidencias con proveedor real | Pendiente (bloques G y H) | No bloqueante; las guardas de alcance de H deberán reconciliarse con las nuevas operaciones del servicio de backend |

## Fuera de alcance

- Integración, sincronización o escritura en ServiceNow; asignación autónoma de tickets.
- Ejecución de comandos, modificación de sistemas de producción y generación de código para resolver incidencias.
- Chat conversacional, preguntas libres y memoria multivuelta.
- Correlación transversal, detección de picos, RCA multi-ticket y post-mortems.
- Autenticación corporativa, SSO y gestión avanzada de permisos; pantalla de gestión de usuarios.
- Optimización avanzada de índices vectoriales y nuevas estrategias de recuperación.
- Indexación de resúmenes generados por IA, resoluciones, diagnósticos o comentarios.
- Implementación completa de los bloques G y H de la feature 001.

## Trazabilidad de requisitos

Ningún requisito se declara cumplido por esta especificación. El estado pasará a «cumplido» en la matriz de `docs/academic-requirements.md` §6 solo tras ejecutar pruebas y evaluaciones y registrar evidencia (Principios I y VII).

| ID | Cobertura prevista | Requisitos de la spec | Pendiente fuera de esta feature |
|---|---|---|---|
| **RA-02** | Total prevista | FR-001, FR-005, FR-008, FR-030, FR-033, FR-041; SC-001, SC-014 | — |
| **RA-03** | Completa la parte de generación fundamentada | FR-020–FR-024, FR-026; SC-004, SC-005, SC-008 | Evidencia con proveedor real de 001 (T141) y dataset real (RA-08) |
| **RA-04 / MVP-06** | Total prevista | FR-008, FR-013–FR-016, FR-020, FR-021; SC-002 | — |
| **RA-05** | Parcial | FR-045–FR-047; SC-012 | Línea base con datos reales (RA-08); eval de retrieval de 001 (T135) |
| **RA-06 / MVP-10** | Parcial | FR-048; SC-001, SC-014 | Grabación del vídeo (externa al sistema) |
| **RA-01** | Parcial | FR-003, FR-048; SC-014 | README completo |
| **RA-08** | No cubierto | — | Dataset real autorizado |
| **AC-01** | Total prevista | FR-011 | — |
| **AC-02** | Total prevista (salidas de IA) | FR-009, FR-010, FR-015, FR-017, FR-022, FR-024, FR-028, FR-043; SC-003, SC-005, SC-006, SC-011 | — |
| **AC-03 / MVP-08** | Total prevista | FR-019, FR-030–FR-032; SC-007 | — |
| **AC-04 / MVP-07** | Total prevista | FR-008–FR-010, FR-012 | — |
| **AC-05** | Total prevista (análisis) | FR-029, FR-042, FR-043; SC-013 | Trazabilidad de jobs de 001 (bloque G) |
| **AC-06 / MVP-11** | Total prevista | FR-015, FR-025, FR-027, FR-049; SC-006, SC-010 | — |
| **MVP-01** | Total prevista | FR-038 | — |
| **MVP-02** | Total prevista | FR-039, FR-041 | — |
| **MVP-04** | Verificación en el flujo de análisis | FR-019, FR-026; SC-008 | Evidencia con proveedor real de 001 (T141) |
| **MVP-05** | Uso en el análisis | FR-006, FR-020, FR-023 | — |
| **MVP-12** | Completa con proveedor de lenguaje | FR-044 | — |
| **MVP-13 / KB-01–KB-06** | Total prevista | FR-033–FR-037; SC-008, SC-009 | — |
| **MVP-15** | Total prevista | FR-001–FR-004 | — |
| **FV-01–FV-07, FV-09, FV-11** | Previstas | US1–US6 | FV-09 parcial hasta disponer de dataset real |

## Ambigüedades pendientes para `/speckit-clarify`

Ninguna. Q-01 y Q-02 se resolvieron el 2026-12-02 (ver Clarifications).
