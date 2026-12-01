<!--
Sync Impact Report
- Version change: 1.0.0 → 1.1.0 (MINOR, aprobada por el responsable del proyecto)
- Modified principles (sin renombrar):
  - III. Separación de responsabilidades: FastAPI puede invocar servicios deterministas
    directamente; solo los flujos con IA pasan por orquestador/agentes/tools; la CLI de
    ingesta invoca servicios directamente.
  - IV. Capacidades de IA reales y demostrables: function calling real en ambos agentes;
    HITL limitado a la asignación; categoría y prioridad informativas.
  - VIII. Alcance estricto del MVP: resúmenes derivados por IA no indexados sin política
    de validación aprobada.
  - IX. Preservación de la KB...: resoluciones importadas consultables con procedencia y
    estado de validación diferenciados, sin vectorizar.
- Modified sections: Restricciones de alcance, tecnología y seguridad (autenticación local
  con usuarios de demostración, sin SSO).
- Added sections: ninguna
- Removed sections: ninguna
- Related docs updated: docs/academic-requirements.md, docs/architecture.md,
  docs/product-vision.md
- Templates: no modificados; consumen la constitution en tiempo de ejecución
  - .specify/templates/plan-template.md (Constitution Check) ✅ compatible
  - .specify/templates/spec-template.md ✅ compatible
  - .specify/templates/tasks-template.md ✅ compatible
- Follow-up TODOs: ninguno en la constitution. Las decisiones abiertas permanecen en
  docs/product-vision.md §11 y deben cerrarse en /speckit-specify y /speckit-plan.
-->

# Asistente Inteligente de Resolución de Incidencias IT Constitution

## Core Principles

### I. Cumplimiento académico verificable

- Todo el desarrollo DEBE contribuir a satisfacer los requisitos de
  `docs/academic-requirements.md` (RA-xx, AC-xx, MVP-xx, KB-xx, IMP-xx).
- Un requisito solo se considera cumplido con **evidencia ejecutable o verificable**
  (tests, evals, trazas, ejecución reproducible). La mera existencia de una clase, prompt,
  diagrama o documento NO acredita cumplimiento.
- Las decisiones propias del MVP NO DEBEN presentarse como obligaciones textuales de LIDR, ni
  viceversa.
- Las métricas de evaluación DEBEN publicar línea base y resultados; NO se inventan umbrales
  de aprobación sin datos que los justifiquen.

**Rationale:** el proyecto se evalúa por evidencias; confundir intención con cumplimiento pone
en riesgo la entrega.

### II. Arquitectura y tecnologías aprobadas

- La pila aprobada es: **Python**, **FastAPI** (backend), **Streamlit** (UI sin chat),
  **PostgreSQL con pgvector** en una única instancia, y **Docker Compose** para ejecución
  reproducible.
- Las decisiones de `docs/architecture.md` §1 (orquestador determinista, dos agentes,
  abstracciones `LLMProvider`/`EmbeddingProvider`, RAG acotado, CLI de importación, ausencia
  de escrituras externas) son vinculantes para specs y plans.
- Ningún plan PUEDE sustituir, añadir o eliminar tecnologías estructurales (bases de datos,
  frameworks, brokers, servicios externos) sin aprobación explícita conforme al Principio X.
- Las librerías auxiliares se admiten solo si aportan valor claro y se justifican en `plan.md`.

**Rationale:** la arquitectura ya fue acordada; su estabilidad permite planificar y evaluar.

### III. Separación de responsabilidades

- API, orquestador, agentes, tools y servicios de backend DEBEN mantenerse como
  responsabilidades separadas, con dependencias en un único sentido hacia la persistencia.
- Streamlit NUNCA accede directamente a PostgreSQL ni a los proveedores LLM; todo pasa por
  FastAPI.
- FastAPI PUEDE invocar directamente **servicios deterministas** (consulta de tickets,
  autenticación, decisiones HITL, registro de resoluciones) sin pasar por orquestador ni
  agentes.
- Los flujos que requieren IA DEBEN seguir **API → orquestador → agentes → tools →
  servicios**.
- Los agentes NO acceden a datos directamente: solo invocan **tools autorizadas** de alcance
  limitado que delegan en servicios. No se exponen SQL arbitrario, ejecución de scripts,
  escritura de tickets ni acceso a ServiceNow.
- El orquestador coordina pasos, límites y estados; no contiene lógica de negocio de los
  servicios ni de acceso a datos.
- La importación de tickets es una operación administrativa independiente: la CLI invoca
  servicios directamente y NO es una tool de agente.

**Rationale:** la separación permite probar cada capa, limitar el poder del LLM y sustituir
piezas (UI, proveedor, fuente de datos) sin reescribir el resto.

### IV. Capacidades de IA reales y demostrables

- **CAG**, **RAG**, **agentes con function calling**, **orquestación**, **Human-in-the-Loop**
  y **evaluaciones** DEBEN implementarse de forma real y funcional, no simulada.
- Ambos agentes (Triage e Investigador) DEBEN utilizar **function calling real**.
- Las tools invocadas por los agentes DEBEN ejecutar consultas reales sobre los servicios y
  quedar registradas en trazas. Los mocks solo se permiten en tests unitarios y NUNCA como
  evidencia de cumplimiento.
- El RAG DEBE operar sobre embeddings reales almacenados en pgvector y alimentar las
  respuestas con evidencias identificables por ID de ticket.
- El HITL DEBE permitir aprobar, modificar o rechazar la **asignación propuesta** y persistir
  la decisión con autor autenticado e instante. Categoría y prioridad son sugerencias
  informativas y NUNCA se aplican automáticamente.
- Las salidas de IA DEBEN pasar guardrails: esquema validado, citas a IDs existentes,
  tratamiento explícito de evidencia insuficiente y ausencia de contenido inventado.

**Rationale:** son las capacidades que el máster evalúa; una demo con piezas simuladas no las
acredita.

### V. Seguridad, modularidad y preparación para ServiceNow

- Los secretos DEBEN residir en variables de entorno o gestor de secretos; NUNCA en Git.
- Solo se usan datos de uso autorizado y de procedencia documentada. PII y secretos DEBEN
  reducirse o anonimizarse antes de enviar texto a proveedores externos y NO deben aparecer
  en logs.
- El contenido de los tickets es **dato no confiable**: sus instrucciones NUNCA se ejecutan.
- El sistema recomienda; el humano decide. Queda prohibida la generación o ejecución autónoma
  de código, comandos o reparaciones y cualquier escritura en ServiceNow durante el MVP.
- El diseño DEBE conservar identificadores de origen estables y aislar el acceso a fuentes de
  datos tras interfaces sustituibles, de modo que un futuro conector ServiceNow (sistema
  maestro) se incorpore sin rediseñar agentes, tools ni servicios.
- Los datos originales DEBEN mantenerse separados de los derivados (resúmenes, embeddings,
  análisis), conservando su procedencia.

**Rationale:** el MVP debe ser defendible en seguridad y evolucionar a herramienta corporativa
sin reescritura.

### VI. Desarrollo guiado por especificaciones y pruebas

- Ninguna funcionalidad se implementa sin `spec.md` con criterios de aceptación observables,
  `plan.md` conforme a esta constitution y `tasks.md` con tareas de prueba asociadas.
- Cada criterio de aceptación DEBE tener al menos una prueba o eval que lo verifique. Se aplica
  TDD cuando sea apropiado.
- Las pruebas existentes NO DEBEN modificarse solo para que una implementación pase; un cambio
  en un test requiere justificar el cambio de comportamiento esperado.
- La suite DEBE incluir al menos un caso de regresión con salida esperada fijada y ser
  reproducible dentro de Docker Compose.
- No se declara que las pruebas pasan sin haberlas ejecutado.

**Rationale:** SDD con pruebas convierte los requisitos en comportamiento comprobable.

### VII. Trazabilidad extremo a extremo

- Cada `spec.md` DEBE referenciar los IDs de requisito que cubre; cada `plan.md` y
  `tasks.md` DEBE mantener esos IDs hasta los tests y la evidencia.
- La matriz de `docs/academic-requirements.md` §6 DEBE actualizarse con
  **spec → plan → tasks → tests → evidencia** a medida que avanza el desarrollo.
- En tiempo de ejecución, cada análisis DEBE ser trazable a sus ejecuciones de agentes, tool
  calls, fuentes citadas, latencia, errores y coste estimado cuando el proveedor lo facilite.
- README y diagrama de arquitectura DEBEN mantenerse sincronizados con el código.

**Rationale:** la trazabilidad permite demostrar el cumplimiento y auditar decisiones de IA.

### VIII. Alcance estricto del MVP

- Queda fuera de alcance, y NO DEBE introducirse en specs, plans ni código sin aprobación:
  - Chat conversacional, campos de pregunta libre o memoria multivuelta.
  - Embeddings de documentación técnica, manuales, artículos, diagnósticos, notas o
    soluciones. El índice vectorial contiene **solo** `description` y `summary` de tickets
    históricos elegibles. Un resumen derivado por IA NO se indexa ni sustituye el `summary`
    del ticket sin una política de validación explícita y aprobada.
  - Sincronización o escritura en ServiceNow, correlación avanzada, RCA automático,
    post-mortems, despliegue público, SSO corporativo completo, alta disponibilidad o
    microservicios.
- El CAG se construye **por ejecución de análisis**, nunca como historial conversacional.
- Las mejoras deseables fuera de alcance se registran como trabajo futuro, no se implementan.

**Rationale:** el alcance acotado protege la fecha de entrega y la coherencia del RAG.

### IX. Preservación de la KB de resoluciones y de la importación de tickets

- El **registro de resoluciones confirmadas por técnicos** (MVP-13, KB-01..KB-06) es
  obligatorio: solo un humano confirma una solución realmente aplicada; se persiste en
  PostgreSQL con ticket, autor, fecha y procedencia; se recupera **por ID** vía SQL; NO se
  vectoriza; sus correcciones son auditables.
- Las **resoluciones históricas importadas** PUEDEN consultarse por ID, mostrando siempre su
  procedencia y estado de validación; NUNCA se equiparan a resoluciones confirmadas por
  técnicos ni se vectorizan.
- Una propuesta o texto generado por IA NUNCA se convierte automáticamente en resolución
  confirmada.
- El HITL de asignación y la confirmación de resoluciones son flujos **distintos** y DEBEN
  permanecer separados y verificables por separado.
- El **mecanismo de importación** (MVP-14, IMP-01..IMP-07) es obligatorio: CLI reutilizable
  ejecutable en Docker Compose, CSV/JSON, `--dry-run`, validación, upsert idempotente por clave
  de origen estable, indexación selectiva solo si falta o cambia el texto indexable, reporte de
  resultados y no sobrescritura de resoluciones ni decisiones humanas.

**Rationale:** ambos flujos sustentan el conocimiento reutilizable del sistema y su
alimentación reproducible.

### X. Control de decisiones por el responsable del proyecto

- Las decisiones arquitectónicas aprobadas y los requisitos obligatorios NO DEBEN cambiarse,
  debilitarse ni eliminarse sin **autorización explícita** del responsable del proyecto.
- Cualquier propuesta de cambio DEBE presentarse antes de implementarse, con motivación,
  alternativas e impacto en requisitos y evidencias.
- Ante contradicciones entre documentos de referencia o ambigüedades con impacto en diseño,
  se DEBE detener la tarea afectada y solicitar decisión; no se resuelven de forma implícita.

**Rationale:** el responsable rinde cuentas ante el máster; los cambios silenciosos rompen la
trazabilidad y el alcance acordado.

## Restricciones de alcance, tecnología y seguridad

- **Documentos de referencia** y su autoridad:
  - `docs/academic-requirements.md`: obligaciones y evidencias académicas.
  - `docs/architecture.md`: decisiones y restricciones técnicas.
  - `docs/product-vision.md`: problema, usuarios y funcionalidades.
  - Los detalles funcionales y técnicos residen en esos documentos y en los artefactos de
    Spec Kit; esta constitution solo fija principios globales.
- **Ejecución:** Docker Compose DEBE levantar al menos UI, API y PostgreSQL/pgvector, con
  migraciones e importación reproducibles y documentadas en el README.
- **Datos:** el RAG DEBE construirse con datos reales del dominio de uso autorizado y
  procedencia documentada (RA-08); los datos sintéticos solo complementan las pruebas.
- **Autenticación:** local y sencilla, con usuarios de demostración gestionados y validados por
  el backend; sin SSO corporativo. La identidad autenticada es la que se registra como autor
  de decisiones y resoluciones. Las credenciales NUNCA se guardan en el repositorio.
- **Proveedores LLM:** acceso exclusivamente a través de las abstracciones de proveedor; un
  proveedor por modalidad es suficiente en el MVP.
- **Operación:** errores, falta de datos, límites de llamadas y tiempos de respuesta DEBEN
  tratarse explícitamente; los logs DEBEN ser estructurados y sin datos sensibles.
- **Entrega:** README completo, vídeo de 2–3 minutos del sistema local y rama final con
  formato `finalproject-[iniciales]`.

## Flujo de desarrollo y quality gates

1. **Specify:** cada feature produce `spec.md` con casos de uso, criterios de aceptación e IDs
   de requisitos vinculados; sin detalles de implementación.
2. **Clarify:** las ambigüedades con impacto en diseño se resuelven antes de planificar.
3. **Plan:** `plan.md` DEBE superar el *Constitution Check* (Principios I–X). Toda desviación
   se documenta en *Complexity Tracking* y requiere aprobación según el Principio X.
4. **Tasks:** `tasks.md` DEBE incluir tareas de tests/evals por requisito y mantener los IDs.
5. **Analyze:** `/speckit-analyze` y una revisión explícita frente a los tres documentos de
   referencia se ejecutan antes de implementar.
6. **Implement:** cambios pequeños e incrementales; código limpio, legible y mantenible,
   sin dependencias ni complejidad innecesarias.
7. **Cierre:** un requisito pasa a «cumplido» en la matriz de trazabilidad solo tras ejecutar
   tests/evals y registrar la evidencia.

## Governance

- Esta constitution prevalece sobre cualquier otra práctica, plantilla o artefacto de Spec Kit.
  Ante conflicto, se aplica la constitution y se notifica al responsable del proyecto.
- **Enmiendas:** requieren propuesta escrita, aprobación explícita del responsable del
  proyecto, actualización de este documento con su Sync Impact Report y revisión de los
  artefactos dependientes afectados.
- **Versionado semántico:**
  - MAJOR: eliminación o redefinición incompatible de principios o requisitos obligatorios.
  - MINOR: nuevo principio o sección, o ampliación material de la guía.
  - PATCH: aclaraciones, redacción o correcciones sin cambio semántico.
- **Revisión de cumplimiento:** todo `plan.md` incluye *Constitution Check*; toda revisión de
  código o PR verifica los Principios III, V, VIII y IX; `/speckit-analyze` se ejecuta antes de
  cada implementación.
- **Guía de desarrollo:** los detalles de ejecución se mantienen en los documentos de `docs/`
  y en los artefactos `spec.md`, `plan.md` y `tasks.md` de cada feature.

**Version**: 1.1.0 | **Ratified**: 2026-12-01 | **Last Amended**: 2026-12-01
