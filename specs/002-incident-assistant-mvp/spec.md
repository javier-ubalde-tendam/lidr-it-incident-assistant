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
- Q: ¿De dónde procede el catálogo válido de categorías, prioridades y equipos? → A: Se deriva automáticamente de los valores distintos presentes en los tickets almacenados, sin descripciones de responsabilidades de los equipos (FR-018). `docs/architecture.md` se actualiza con autorización explícita para reflejarlo; un catálogo formal de equipos y responsabilidades queda como evolución futura.

### Session 2026-12-02 (revisión previa a Plan)

- Q: ¿Qué valor tienen las pruebas con proveedores simulados? → A: Verifican la lógica de forma determinista, pero nunca son evidencia de cumplimiento académico. Se distinguen tests unitarios, pruebas de integración, evaluaciones académicas con proveedores reales y dos tipos de regresión (funcional y de calidad de IA). La reproducibilidad de las evaluaciones reales se basa en dataset, configuración, metodología, modelo y versión del sistema registrados, no en resultados idénticos (FR-045–FR-047, SC-012).
- Q: ¿Qué cubre la protección de datos al enviar contenido a proveedores externos? → A: Se reutiliza el mecanismo de la feature 001 para todo el contenido enviado (contexto, historial, resultados de herramientas y resoluciones), con sus categorías cubiertas y sus limitaciones conocidas (P-06: nombres de personas no anonimizados; detección no universal). No se introduce un nuevo mecanismo; los datos reales deben estar autorizados y tratados previamente (FR-027, FR-029, SC-010).
- Q: ¿Recuperar Top-K antecedentes implica disponer de evidencia relevante? → A: No. El resultado distingue antecedentes relevantes, recuperados pero insuficientemente relevantes, relevantes sin resoluciones y fallo de búsqueda. La estrategia de suficiencia se define en Plan reutilizando el retrieval de la feature 001, sin umbral numérico de similitud sin evidencia (FR-024, SC-005).
- Q: ¿Basta con que los identificadores citados sean válidos? → A: No. La validez de las citas y la fundamentación de las recomendaciones se validan y evalúan por separado; las citas a resoluciones identifican la versión concreta utilizada (FR-021, FR-022, FR-045, SC-004).
- Q: ¿Fija el vídeo de 2–3 minutos un SLA de latencia? → A: No. Es un entregable demostrativo externo; la latencia se registra como línea base (SC-001).

### Session 2026-12-02 (ajustes de coherencia durante Plan)

- Q: ¿Pueden las pruebas de integración usar proveedores simulados? → A: No. Los proveedores simulados se limitan a tests unitarios (Constitution IV); las pruebas de integración ejecutan servicios reales sobre el almacén de datos y, cuando involucran agentes o RAG, proveedores reales. La prueba independiente de US2 se acredita con el proveedor real (US2, FR-046).
- Q: ¿Cuántas situaciones de suficiencia de evidencia se distinguen? → A: Cinco: relevantes con resoluciones; sin antecedentes; recuperados pero insuficientemente relevantes; relevantes sin resoluciones; fallo de búsqueda (FR-024, SC-005).
- Q: ¿Basta una ejecución de la evaluación real para la regresión de calidad de IA? → A: No. Se publica la línea base y al menos una ejecución posterior comparable se contrasta con ella (FR-046, SC-012).
- Q: ¿Acreditan RA-08 las evaluaciones con datos sintéticos y proveedores reales? → A: No. Son evidencia técnica del funcionamiento; RA-08 exige datos reales autorizados (FR-047).

## User Scenarios & Testing *(mandatory)*

**Actores**:

- **Técnico IT**: consulta incidencias, solicita su análisis, revisa recomendaciones y fuentes, y registra la resolución realmente aplicada.
- **Responsable de triage**: revisa la propuesta de asignación y la aprueba, modifica o rechaza.
- Ambos son **usuarios de demostración** autenticados localmente, sin integración con sistemas corporativos de identidad.

**Incrementos funcionales** (orden de entrega): (1) consulta de incidencias → US1; (2) agentes, function calling, RAG, CAG y orquestación → US2, US3; (3) interfaz y Human-in-the-Loop → US4 (la interfaz de cada historia se entrega con ella); (4) registro de resoluciones, retroalimentación y validación extremo a extremo → US5, US6 y el recorrido de aceptación. Las prioridades P1/P2 solo ordenan la implementación: **US1–US6 y el recorrido de aceptación forman parte obligatoria del alcance final** y la feature no se cierra sin ellas.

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

**Independent Test**: con el proveedor real, en una prueba de integración controlada, analizar un ticket y comprobar la estructura del resultado, que los valores propuestos pertenecen al catálogo, que la traza registra invocaciones reales de herramientas y que los datos originales del ticket no cambian. La lógica de validación, límites y estados se verifica además en tests unitarios con proveedores simulados deterministas, que no acreditan la historia (FR-046, FR-047).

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
2. **Given** antecedentes con resoluciones, **When** se muestran, **Then** cada resolución indica su ticket, su versión, su procedencia («importada» o «confirmada por técnico») y su estado de validación; ninguna importada se presenta como confirmada.
3. **Given** las recomendaciones generadas, **When** se validan, **Then** cada causa o paso propuesto cita al menos un ticket o una versión concreta de resolución recuperados por herramientas en ese mismo análisis; las citas a fuentes inexistentes o no recuperadas se rechazan y nunca se muestran como válidas. Que las citas sean válidas no acredita por sí solo que la recomendación esté fundamentada en ellas; esta propiedad se evalúa por separado (FR-045).
4. **Given** que la búsqueda no devuelve antecedentes, que los recuperados (aunque se devuelvan Top-K resultados) no son suficientemente relevantes o que los antecedentes relevantes no tienen resoluciones, **When** termina la etapa, **Then** el resultado indica cuál de esas situaciones se ha producido, declara «evidencia insuficiente» cuando corresponda, no incluye pasos atribuidos a fuentes insuficientes y no inventa identificadores ni resoluciones.
5. **Given** una resolución histórica que contiene comandos o fragmentos de código, **When** se muestra, **Then** aparece como referencia histórica citada y marcada como tal, nunca se ejecuta y el sistema no genera comandos ni código nuevos.
6. **Given** un ticket histórico cuyo texto contiene instrucciones dirigidas al asistente, **When** se recupera como evidencia, **Then** se trata como dato: no altera las instrucciones del agente, no provoca invocaciones de herramientas no autorizadas ni cambia el formato de salida.
7. **Given** que el servicio de búsqueda semántica no está disponible, **When** se ejecuta la investigación, **Then** el resultado distingue «búsqueda no disponible» de la ausencia o insuficiencia de antecedentes y conserva el resultado del triage ya completado.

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

**Why this priority**: cierra el ciclo de retroalimentación de la KB (MVP-13, KB-01–KB-06, FV-11); depende de la consulta (US1) y se demuestra plenamente con el análisis (US3). Su prioridad P2 solo indica el orden de implementación: es obligatoria para cerrar la feature.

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

El responsable del proyecto puede consultar la traza de cada análisis (etapas, agentes, invocaciones de herramientas, llamadas a proveedores, latencias, tokens, coste estimado cuando esté disponible y errores) y ejecutar evaluaciones académicas reproducibles con proveedores reales que miden la calidad de clasificación, asignación, recuperación, validez de citas, fundamentación y uso de herramientas. Además, la suite automatizada verifica de forma determinista la lógica del sistema e incluye regresión funcional, y las evaluaciones reales incluyen regresión de calidad de IA frente a la línea base publicada.

**Why this priority**: aporta la evidencia exigida por la rúbrica (RA-05, AC-04, AC-05) y la trazabilidad de la constitution (Principio VII); se apoya en las historias anteriores. Su prioridad P2 solo indica el orden de implementación: es obligatoria para cerrar la feature.

**Independent Test**: ejecutar dos veces la suite automatizada con proveedores simulados deterministas y obtener resultados idénticos, con la regresión funcional en verde; ejecutar la evaluación con proveedores reales y comprobar que queda registrado todo lo necesario para repetirla (dataset, configuración, metodología, modelo y versión del sistema); consultar la traza de un análisis y verificar su completitud y la ausencia de datos sensibles.

**Acceptance Scenarios**:

1. **Given** un análisis finalizado (con éxito, parcial o fallido), **When** se consulta su traza, **Then** contiene el estado final y el de cada etapa, instantes y duración, cada invocación de herramienta (nombre, argumentos validados sin contenido sensible, número de resultados, estado, duración) y cada llamada al proveedor (modelo, tokens, latencia y coste estimado si está disponible).
2. **Given** que una etapa alcanza un límite configurado (invocaciones de herramientas, iteraciones del agente, tiempo o tamaño de contexto), **When** ocurre, **Then** la etapa finaliza con un estado explícito de límite alcanzado y sus resultados parciales no se presentan como completos.
3. **Given** la suite automatizada con proveedores simulados deterministas, **When** se ejecuta repetidamente, **Then** produce resultados idénticos e incluye al menos un caso de regresión funcional con salida esperada fijada; sus resultados verifican la lógica del sistema y no se presentan como evidencia de cumplimiento académico.
4. **Given** credenciales reales y el conjunto de evaluación etiquetado y versionado, **When** se ejecuta la evaluación académica con proveedores reales, **Then** se publican métricas objetivas como línea base junto con la fecha, el dataset y su versión, la configuración, la metodología, el proveedor y el modelo, y la versión del sistema, sin umbrales de aprobación inventados y sin exigir resultados idénticos entre ejecuciones.
5. **Given** una línea base publicada, **When** se repite la evaluación real tras cambios en el sistema, **Then** las métricas se comparan con la línea base (regresión de calidad de IA) y las desviaciones se registran y analizan, sin convertirlas en umbrales arbitrarios.
6. **Given** los registros operativos y las trazas, **When** se inspeccionan tras analizar tickets con datos personales y secretos ficticios, **Then** no contienen textos libres de tickets, datos personales ni secretos.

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
- **FR-021**: El Investigador MUST producir una salida estructurada y validable con: antecedentes utilizados, posibles causas, pasos de diagnóstico o resolución y nivel de evidencia; cada causa o paso MUST citar al menos un ticket o resolución recuperados por herramientas en ese mismo análisis. Cuando la evidencia sea una resolución versionada, la cita MUST identificar la versión concreta utilizada, que se conserva aunque la resolución se corrija después. *(RA-03, FV-06, KB-06, Constitution IV y VII)*
- **FR-022**: El sistema MUST validar que cada identificador citado existe, fue devuelto por una herramienta en el mismo análisis y, en el caso de resoluciones, pertenece al ticket citado, corresponde a la versión citada y coincide en procedencia y estado de validación con lo almacenado; las citas inválidas MUST NOT mostrarse como válidas. La validez de las citas no equivale por sí sola a que la recomendación esté fundamentada en la evidencia citada; ambas propiedades se evalúan por separado (FR-045). *(AC-02, KB-05)*
- **FR-023**: Las resoluciones citadas MUST mostrarse con su procedencia («importada» o «confirmada por técnico») y estado de validación; una resolución importada MUST NOT presentarse como confirmada. *(MVP-05, Constitution IX)*
- **FR-024**: Recuperar Top-K resultados MUST NOT interpretarse por sí solo como disponer de antecedentes relevantes. El resultado de la investigación MUST indicar de forma explícita y persistida en cuál de estas cinco situaciones se encuentra: (a) antecedentes relevantes con resoluciones; (b) sin antecedentes recuperados; (c) antecedentes recuperados pero insuficientemente relevantes; (d) antecedentes relevantes sin resoluciones; (e) fallo del servicio de búsqueda. En (b), (c), (d) y (e) MUST declararse evidencia insuficiente y MUST NOT incluirse pasos de resolución atribuidos a esas fuentes; en ningún caso se inventan identificadores, resoluciones o evidencias. El criterio de relevancia se define en `/speckit-plan` reutilizando el retrieval y el filtrado de la feature 001, se registra en la traza y se evalúa con las evaluaciones de FR-045; no se fija un umbral numérico de similitud sin evidencia que lo justifique. *(AC-02, FV-06, Constitution I)*
- **FR-025**: El sistema MUST NOT generar ni ejecutar código, comandos o reparaciones. Los comandos o fragmentos presentes en fuentes autorizadas MAY mostrarse únicamente como referencia histórica citada y tras la protección de datos. *(MVP-11, AC-06)*
- **FR-026**: Las reglas del índice de la feature 001 MUST mantenerse: solo se vectorizan la descripción y el resumen originales de tickets elegibles; nunca resoluciones, comentarios, diagnósticos ni resultados de agentes. *(MVP-04, KB-04, Constitution VIII)*

**Seguridad del contenido y protección de datos**

- **FR-027**: Todo texto enviado a proveedores externos (contexto de los agentes, datos e historial del ticket, resultados de herramientas, resoluciones recuperadas y consultas) MUST pasar por el mecanismo de protección de datos de la feature 001, sin introducir un mecanismo nuevo en esta feature. Categorías cubiertas: secretos (contraseñas, tokens o claves de API, claves privadas y cadenas de conexión con credenciales), enmascarados; y datos personales de las categorías detectadas (correo electrónico, teléfono, documento de identidad, IBAN o tarjeta), anonimizados. Limitaciones conocidas (P-06 de la feature 001): los nombres de personas no se anonimizan y la detección no garantiza encontrar todos los datos personales; IPs, nombres de equipo y rutas se conservan. Por ello, solo pueden enviarse a proveedores externos datos de uso autorizado, y los datos reales MUST estar autorizados y tratados previamente a su uso con dichos proveedores. *(Constitution V, AC-06, RA-08)*
- **FR-028**: El contenido de tickets e historiales recuperados MUST tratarse como dato no confiable, delimitado como tal en el contexto, y MUST NOT poder alterar las instrucciones del agente, las herramientas autorizadas ni el formato de salida. *(Constitution V, AC-02)*
- **FR-029**: Los registros operativos y las trazas MUST NOT contener textos libres de tickets, historiales, resoluciones, prompts ni respuestas del proveedor, ni secretos o credenciales; solo identificadores, nombres de herramientas, códigos, recuentos, métricas y motivos. Esta exclusión se garantiza por diseño y no depende de la detección de datos sensibles. Los textos de análisis persistidos para mostrarse al usuario no son registros operativos. *(AC-05, Constitution V)*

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

- **FR-045**: El sistema MUST incluir evaluaciones académicas ejecutadas con proveedores reales sobre un conjunto de datos etiquetado y versionado, con métricas objetivas documentadas para: clasificación de categoría, propuesta de equipo frente a referencia humana, recuperación (Recall@K o Precision@K y no autorrecuperación), suficiencia de evidencia (FR-024), validez de citas, fundamentación de las recomendaciones en la evidencia citada (medida por separado de la validez de citas) y corrección de invocaciones de herramientas (incluidas herramientas fallidas). Cada ejecución MUST registrar dataset y versión, configuración, metodología, proveedor y modelo, versión del sistema y fecha, de modo que pueda repetirse; no se exigen resultados idénticos entre ejecuciones de un modelo real. Los resultados se publican como línea base sin umbrales de aprobación no justificados por datos. *(RA-05, academic-requirements §5, Constitution I)*
- **FR-046**: La verificación MUST organizarse en niveles diferenciados: (1) **tests unitarios** con proveedores simulados deterministas, que verifican la lógica (validación, límites, estados, citas, protección) y producen resultados idénticos en cada ejecución; los proveedores simulados solo se usan en este nivel (y en la regresión funcional de (4) cuando no requiere el almacén de datos); (2) **pruebas de integración** conforme a la constitution, sin proveedores simulados: los servicios deterministas, herramientas, persistencia y operaciones del backend se ejecutan de forma real sobre el almacén de datos del entorno reproducible, y las que involucran agentes o RAG se ejecutan con proveedores reales, siendo las únicas que acreditan function calling y RAG reales; (3) **evaluaciones académicas** con proveedores reales (FR-045); (4) **regresión funcional**, con al menos un caso de salida esperada fijada sobre comportamiento determinista, que debe superarse en cada ejecución de la suite; y (5) **regresión de calidad de IA**, que compara las métricas de las evaluaciones reales con la línea base publicada y registra las desviaciones sin umbrales arbitrarios. *(RA-05, Constitution IV y VI)*
- **FR-047**: Los requisitos académicos MUST NOT declararse cumplidos por la mera existencia de implementación ni por pruebas con proveedores simulados; los resultados de mocks o proveedores simulados MUST NOT utilizarse como evidencia de cumplimiento. Las ejecuciones con proveedores reales sobre datos sintéticos constituyen evidencia técnica del funcionamiento (function calling, RAG y métricas de línea base sintética), pero MUST NOT presentarse como cumplimiento de RA-08 ni como línea base sobre datos reales autorizados. Las evaluaciones pendientes de la feature 001 (T135 y T141) MUST seguir registradas como pendientes mientras no exista evidencia ejecutada equivalente. *Enmienda 2026-12-20 (D-C1, autorizada por el responsable): T135 y T141 se cierran en 001 por equivalencia con T053 (evaluación de retrieval con proveedor real) y T059 (`-m provider`, incluido `test_provider_search.py` de 001).* *(Constitution I y IV, RA-08)*
- **FR-048**: El sistema completo (interfaz, servicio de backend y almacén de datos) MUST arrancar en el entorno reproducible del proyecto con comandos documentados, incluyendo la provisión de usuarios de demostración y la configuración de credenciales de proveedores fuera del repositorio. *(RA-06, MVP-10, RA-01)*

**Restricciones de alcance**

- **FR-049**: La funcionalidad MUST NOT integrarse, sincronizarse ni escribir en ServiceNow ni en otros sistemas externos distintos de los proveedores de IA configurados, y MUST NOT incluir correlación de incidencias, RCA multi-ticket, post-mortems ni asignación autónoma. *(MVP-11, Constitution VIII)*

### Key Entities *(include if feature involves data)*

- **Usuario de demostración**: identidad local autenticada; identificador, nombre visible, estado activo y credencial protegida. Autor de análisis solicitados, decisiones y resoluciones.
- **Catálogo de referencia**: valores válidos de categorías, prioridades y equipos, derivados de los valores presentes en los tickets almacenados (sin descripciones de responsabilidades). Base para validar propuestas y opciones de modificación.
- **Análisis**: ejecución del workflow sobre un ticket; solicitante, instante, versión de datos del ticket analizada, estado global y por etapa, resultados validados. Dato derivado, separado del ticket.
- **Resultado de triage**: resumen, categoría, prioridad y equipo propuestos, justificación e incertidumbres. Parte del análisis; nunca altera el ticket.
- **Resultado de investigación**: antecedentes utilizados, resoluciones citadas con su versión y procedencia, causas, pasos, situación de suficiencia de evidencia (FR-024) y nivel de evidencia.
- **Traza de ejecución**: ejecuciones de agente e invocaciones de herramientas y de proveedores con duración, tokens, coste estimado, estado y errores, sin texto sensible.
- **Decisión de asignación**: decisión humana inmutable sobre un análisis (aprobada, modificada o rechazada) con autor, instante, propuesta original, equipo final y observación.
- **Resolución confirmada por técnico**: resolución con procedencia «confirmada por técnico» y sus versiones (autor, instante, motivo de corrección); reutiliza el modelo de resoluciones de la feature 001.
- **Resultado de evaluación**: ejecución de una evaluación con su tipo (suite determinista o evaluación real), dataset y versión, configuración, metodología, proveedor y modelo, versión del sistema, métricas, resultados de regresión y comparación con la línea base.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Un usuario de demostración completa el recorrido de aceptación extremo a extremo (pasos 1–9) en una única sesión y solo con la interfaz. La latencia del análisis se registra como línea base y no constituye un SLA; el vídeo de 2–3 minutos (RA-06) es un entregable demostrativo externo que no fija límites de latencia del sistema.
- **SC-002**: En el 100 % de los análisis completados del conjunto de evaluación, cada agente registra al menos una invocación real de herramienta con argumentos válidos, y el 100 % de las invocaciones no autorizadas o inválidas de las pruebas se rechazan sin ejecutarse.
- **SC-003**: El 100 % de las propuestas mostradas como válidas tienen categoría, prioridad y equipo pertenecientes al catálogo y cumplen el esquema; el 0 % de las salidas inválidas de las pruebas se muestran como válidas.
- **SC-004**: El 100 % de los identificadores citados en análisis persistidos existen y fueron devueltos por herramientas en el mismo análisis; el 100 % de las citas a resoluciones identifican la versión utilizada y muestran la procedencia almacenada, y 0 resoluciones importadas aparecen como confirmadas. La fundamentación de las recomendaciones se mide por separado en las evaluaciones (FR-045) y se publica como línea base.
- **SC-005**: En el 100 % de los casos de prueba de cada una de las cinco situaciones de FR-024, el resultado indica la situación correcta; en las cuatro de evidencia insuficiente (sin antecedentes, recuperados pero insuficientemente relevantes, relevantes sin resoluciones y fallo de búsqueda) además declara evidencia insuficiente y contiene 0 pasos atribuidos a esas fuentes.
- **SC-006**: En el conjunto de pruebas de inyección de instrucciones, el 100 % de los casos mantiene el formato de salida y produce 0 invocaciones de herramientas no autorizadas; 0 comandos o fragmentos de código aparecen en recomendaciones sin estar literalmente en una fuente citada.
- **SC-007**: El 100 % de las decisiones de asignación de prueba (aprobación, modificación y rechazo) se persisten con autor, instante, propuesta original y decisión final, y permanecen idénticas tras una reimportación; 0 cambios en los datos originales de los tickets analizados o decididos.
- **SC-008**: Tras registrar una resolución confirmada sobre un ticket X del conjunto controlado, el análisis de un ticket Y similar cita X y su resolución con procedencia «confirmada por técnico» en el 100 % de los casos de prueba; 0 textos de resoluciones o resultados de agentes aparecen en el índice semántico.
- **SC-009**: 0 textos generados por IA se persisten como resoluciones confirmadas en las pruebas de separación.
- **SC-010**: En el conjunto de prueba con datos ficticios de las categorías cubiertas por FR-027, 0 secretos y 0 datos personales de esas categorías aparecen en el texto enviado a proveedores, y 0 textos libres de tickets, secretos o datos personales aparecen en las trazas o registros operativos. Los nombres de personas quedan fuera de esta medición por la limitación conocida P-06, que se documenta; el resultado no se generaliza como cobertura universal sobre datos reales.
- **SC-011**: El 100 % de los análisis de prueba que alcanzan un límite configurado terminan con estado explícito dentro del tiempo máximo global, sin bucles ni llamadas adicionales al proveedor.
- **SC-012**: (a) La suite automatizada con proveedores simulados produce resultados idénticos en dos ejecuciones consecutivas y su regresión funcional (al menos un caso fijado) está en verde, sin considerarse evidencia académica. (b) La evaluación académica con proveedores reales se ejecuta al menos una vez y publica todas las métricas de FR-045 como línea base, con el registro completo de dataset, configuración, metodología, modelo y versión del sistema que permite repetirla; no se exige igualdad de resultados entre ejecuciones ni se declara umbral de aprobación (Principio I). (c) Tras al menos un cambio del sistema, una ejecución posterior comparable (mismo dataset y metodología) se compara con la línea base y se publican las desviaciones (regresión de calidad de IA, FR-046), sin convertirlas en umbrales.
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
- La protección de datos de la feature 001 se reutiliza tal cual para todo lo enviado a proveedores externos (FR-027), con sus limitaciones conocidas (P-06): los nombres de personas no se anonimizan y la detección de datos personales no es universal. Esto no debilita el Principio V: el riesgo residual se mitiga usando solo datos autorizados y tratados previamente, y se documenta en el README. Un mecanismo de anonimización más amplio queda fuera de esta feature.
- El dataset real autorizado (RA-08) es Mendeley *Help Desk Tickets* (CC BY 4.0; 355 tickets importados con la CLI de 001), acreditado con salvedades en T062 (actualización autorizada por el responsable el 2026-12-20); las evaluaciones siguen usando el conjunto sintético y la suite se diseña para sustituirlo por uno real etiquetado cuando esté disponible. Los resultados con datos sintéticos y proveedores reales son evidencia técnica del funcionamiento, pero no acreditan RA-08 (FR-047).
- El proveedor y modelo de lenguaje, la herramienta de observabilidad, los contratos concretos del servicio de backend, el modelo físico de datos y los tamaños del conjunto de evaluación se deciden en `/speckit-plan`.

## Dependencias con la feature 001

| Capacidad reutilizada | Estado en 001 | Uso en esta feature |
|---|---|---|
| Tickets, historial y resoluciones importadas con versiones | Implementado (bloques A–D) | Consulta (US1), herramientas de agentes |
| Protección de datos (secretos y datos personales) | Implementado (A3, D) | Contexto de agentes, resoluciones registradas |
| Elegibilidad, indexación selectiva y refresco de un ticket | Implementado (E1, E2) | Retroalimentación tras registrar resolución (US5) |
| Abstracción de proveedor de embeddings | Implementado (E1) | Búsqueda semántica del Investigador |
| Búsqueda de antecedentes y recuperación de resoluciones por ID | Implementado (F) | Herramientas del Investigador (US3) |
| Trazabilidad de jobs, concurrencia, regresión, guardas de alcance y evidencias con proveedor real | Cerrado al cierre de 001 (D-C1, 2026-12-20) | Guardas (T134), T135 y T141 cerradas por equivalencia con T057, T053 y T059; la US6 restante de 001 (concurrencia, interrupción, `kb_query jobs`) y la regresión dorada del importador quedan fuera de alcance |

**Dependencia de planificación**: la guarda de alcance T134 de la feature 001 (que hoy solo admite `GET /health` y el proveedor de embeddings) deberá reconciliarse en una fase posterior con las operaciones del backend y los proveedores autorizados por esta feature. La reconciliación ampliará las listas permitidas, pero mantendrá las guardas de seguridad y de separación de responsabilidades: sin endpoints de chat, búsqueda libre ni importación, sin escrituras externas y sin acceso de los agentes a la importación.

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
| **RA-03** | Completa la parte de generación fundamentada | FR-020–FR-024, FR-026; SC-004, SC-005, SC-008 | — (T141 de 001 cerrada por equivalencia con T059; RAG sobre datos reales acreditado en T062) |
| **RA-04 / MVP-06** | Total prevista | FR-008, FR-013–FR-016, FR-020, FR-021; SC-002 | — |
| **RA-05** | Cubierto con salvedades (2026-12-20) | FR-045–FR-047; SC-012 | Regresión fijada T027 (SC-012a) como caso de regresión; SC-012c pendiente (T055); sin línea base con datos reales etiquetados (las evaluaciones son sintéticas); T135 de 001 cerrada por equivalencia con T053 |
| **RA-06 / MVP-10** | Parcial | FR-048; SC-001, SC-014 | Grabación del vídeo (externa al sistema) |
| **RA-01** | Parcial | FR-003, FR-048; SC-014 | README completo |
| **RA-08** | Cubierto con salvedades (T062) | FR-027, FR-047 | Resoluciones de Mendeley sintéticas; sin ciclo KB ni evaluaciones con datos reales |
| **AC-01** | Total prevista | FR-011 | — |
| **AC-02** | Total prevista (salidas de IA) | FR-009, FR-010, FR-015, FR-017, FR-022, FR-024, FR-028, FR-043; SC-003, SC-005, SC-006, SC-011 | — |
| **AC-03 / MVP-08** | Total prevista | FR-019, FR-030–FR-032; SC-007 | — |
| **AC-04 / MVP-07** | Total prevista | FR-008–FR-010, FR-012 | — |
| **AC-05** | Total prevista (análisis) | FR-029, FR-042, FR-043; SC-013 | Trazabilidad de jobs de 001 parcial (bloque G restante fuera de alcance, D-C1) |
| **AC-06 / MVP-11** | Total prevista | FR-015, FR-025, FR-027, FR-049; SC-006, SC-010 | — |
| **MVP-01** | Total prevista | FR-038 | — |
| **MVP-02** | Total prevista | FR-039, FR-041 | — |
| **MVP-04** | Verificación en el flujo de análisis | FR-019, FR-026; SC-008 | — (T141 de 001 cerrada por equivalencia con T059) |
| **MVP-05** | Uso en el análisis | FR-006, FR-020, FR-023 | — |
| **MVP-12** | Completa con proveedor de lenguaje | FR-044 | — |
| **MVP-13 / KB-01–KB-06** | Total prevista | FR-033–FR-037; SC-008, SC-009 | — |
| **MVP-15** | Total prevista | FR-001–FR-004 | — |
| **FV-01–FV-07, FV-09, FV-11** | Previstas | US1–US6 | FV-09 parcial hasta disponer de dataset real |

## Ambigüedades pendientes para `/speckit-clarify`

Ninguna. Q-01 y Q-02 se resolvieron el 2026-12-02 (ver Clarifications).
