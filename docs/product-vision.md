# Visión del producto — Asistente inteligente de resolución de incidencias IT

> **Estado:** visión inicial del producto para trabajar con GitHub Spec Kit.  
> **Alcance actual:** MVP académico funcional, extensible a piloto empresarial.  
> **Documentos relacionados:** `architecture.md`, `academic-requirements.md`.

## 1. Problema que queremos resolver

Los equipos IT reciben incidencias con descripciones de calidad variable, información dispersa y antecedentes que pueden estar repartidos entre muchos tickets. Antes de investigar, un técnico necesita entender el problema, identificar el equipo responsable y averiguar si ya se resolvió algo parecido.

Este trabajo consume tiempo y depende de la experiencia de las personas. Incluso cuando la resolución está documentada, encontrarla puede resultar difícil si el nuevo ticket describe el mismo problema con otras palabras.

## 2. Visión y propuesta de valor

Crear un **asistente de apoyo al técnico**, no un sistema autónomo de resolución, que:

- Resuma una incidencia y facilite comprenderla rápidamente.
- Proponga su categorización, prioridad orientativa y equipo de soporte.
- Identifique incidencias históricas similares mediante **RAG**.
- Recupere las soluciones históricas asociadas a esos tickets desde PostgreSQL.
- Permita alimentar el repositorio de incidencias mediante una **herramienta de importación reutilizable**, para la carga inicial y la incorporación manual de nuevos lotes.
- Permita que el **técnico humano registre la resolución efectivamente aplicada** cuando soluciona una incidencia, para reutilizar ese conocimiento en posteriores investigaciones.
- Sugiera pasos de diagnóstico o resolución, indicando siempre los tickets de referencia y el grado de evidencia disponible.
- Mantenga al humano en control de las decisiones operativas.

El MVP debe ser **fácil de demostrar** y suficientemente modular para evolucionar a una herramienta que lea datos sincronizados desde **ServiceNow**, el ITSM que utiliza la empresa.

## 3. Usuarios y principales necesidades

| Usuario | Necesidad | Valor esperado |
|---|---|---|
| **Técnico de soporte / desarrollador** | Entender el ticket, buscar precedentes y documentar la solución realmente aplicada | Menos tiempo de investigación inicial y conocimiento reutilizable tras resolver. |
| **Responsable de equipo / coordinador IT** | Identificar y validar quién debería tratar la incidencia | Mejor orientación de asignación, sin perder control humano. |
| **Evaluador del máster** | Ver que el sistema integra RAG, agentes, function calling, HITL, CAG y evals | Evidencias reproducibles en código, métricas y vídeo. |

## 4. Experiencia del MVP: interfaz con acciones predefinidas

El frontend se implementará con **Streamlit**. **No habrá un chatbot ni un campo de preguntas libres**. El usuario iniciará operaciones específicas mediante controles de la interfaz.

### Caso de uso principal: analizar una incidencia

1. El técnico **selecciona o busca** una incidencia ya disponible en la copia local PostgreSQL.
2. Consulta título, descripción, estado, historial relevante y equipo actual si existe.
3. Pulsa **Analizar incidencia**.
4. El sistema construye el contexto necesario (**CAG**), ejecuta **Triage** e **Investigador** con herramientas reales y consulta el índice vectorial de tickets históricos (**RAG**).
5. La interfaz muestra:
   - Resumen del problema.
   - Categoría y prioridad sugeridas.
   - Equipo recomendado y explicación.
   - Incidencias similares con ID y extracto relevante.
   - Resoluciones históricas recuperadas por ID, cuando existan, indicando si son importadas o confirmadas por técnicos.
   - Hipótesis y pasos orientativos de investigación, con referencias a tickets.
   - Información insuficiente o incertidumbre cuando corresponda.
6. El técnico puede **aceptar, modificar o rechazar** la propuesta de asignación; el backend registra la decisión y el usuario autenticado (**HITL**). Categoría y prioridad se muestran como sugerencias informativas, sin modificación automática.
7. La decisión permanece **local en PostgreSQL**. No actualiza ServiceNow en el MVP.

### Caso de uso de preparación de datos: cargar tickets iniciales o nuevos lotes

1. Un responsable autorizado coloca un archivo CSV o JSON de tickets en el entorno de ejecución.
2. Ejecuta el **script de importación del proyecto** desde Docker Compose; puede validar el archivo sin guardar cambios mediante `--dry-run`.
3. El sistema valida los datos, normaliza campos y aplica protección de datos antes de enviar contenido a un proveedor externo.
4. Inserta tickets nuevos y actualiza tickets previamente cargados a partir de una **clave de origen estable**, evitando duplicados. Conserva las resoluciones humanas confirmadas y no transforma recomendaciones de IA en soluciones validadas.
5. Genera o actualiza embeddings **solo** de la descripción y el resumen de tickets históricos elegibles, y únicamente si faltan o cambian esos textos.
6. Devuelve un resumen de tickets creados, actualizados, sin cambios e inválidos, más los embeddings generados. Puede utilizarse el mismo script para nuevas cargas cuando se desee.

Este caso de uso **no requiere pantalla específica en Streamlit**, chat ni integración con ServiceNow; sí requiere un comando documentado en el README y pruebas de reimportación idempotente.

### Caso de uso complementario: registrar y reutilizar una resolución

1. Un **técnico humano** resuelve una incidencia y selecciona la acción fija **Registrar resolución** en Streamlit.
2. Introduce la **solución aplicada realmente**, y opcionalmente el diagnóstico/causa, los pasos efectuados y referencias relevantes; el ticket queda identificado y el autor es el usuario autenticado.
3. FastAPI valida los campos y el usuario autenticado, y guarda la resolución **confirmada por el técnico** en PostgreSQL, con fecha y trazabilidad. Una recomendación del agente o un borrador de IA **no** se publica automáticamente como resolución conocida.
4. El ticket queda elegible como **incidencia histórica resuelta** para futuras búsquedas y la indexación se coordina desde el proceso de ingesta. Si aún no está indexado, se generan embeddings exclusivamente de su descripción y resumen; si el índice existe y estos textos no cambian, no se recalculan por guardar la solución.
5. En una nueva investigación, el RAG encuentra ese ticket por la similitud de **descripción/resumen** y el Agente Investigador recupera su resolución confirmada por **ID** desde SQL.
6. Toda esta operación es **local** para el MVP: no actualiza ServiceNow. La sincronización de futuras resoluciones con la herramienta corporativa se diseñará en una fase posterior.

Otras operaciones fijas de la interfaz pueden ser **Consultar ticket** y **Ver análisis anterior**, si ayudan a la demostración. La opción de generar informes/post-mortems completos queda para una fase posterior.

## 5. Funcionalidades priorizadas

| ID | Funcionalidad | Prioridad MVP | Criterio observable |
|---|---|---|---|
| **FV-01** | Consultar incidentes e historial | **Imprescindible** | Selección de ticket y visualización de los datos persistidos. |
| **FV-02** | Resumen y clasificación IA | **Imprescindible** | Resultado estructurado con resumen, categoría y prioridad sugerida. |
| **FV-03** | Proponer equipo de asignación | **Imprescindible** | Equipo sugerido y justificación basada en información autorizada. |
| **FV-04** | Buscar tickets históricos similares | **Imprescindible** | Retrieval vectorial por descripción/resumen y retorno de IDs. |
| **FV-05** | Recuperar soluciones de tickets similares | **Imprescindible** | Consulta SQL por ID; enlace/identificador de fuente visible, con procedencia (importada o confirmada por técnico) y estado de validación. |
| **FV-06** | Soporte de resolución guiado | **Imprescindible** | Pasos recomendados con respaldo en casos históricos y límites declarados. |
| **FV-07** | Validar propuestas (HITL) | **Imprescindible** | Aprobar/modificar/rechazar la asignación propuesta y persistir la decisión con el usuario autenticado; categoría y prioridad informativas. |
| **FV-08** | Importar datos de incidencias | **Imprescindible** | Carga reproducible CSV/JSON y generación de embeddings permitidos. |
| **FV-09** | Evaluar y auditar la IA | **Imprescindible** | Tests, dataset de evaluación, métricas, regresión y trazas de tools. |
| **FV-10** | Contenerización y demostración | **Imprescindible** | Docker Compose operativo que permita grabar el vídeo de 2–3 minutos (la grabación es un entregable externo al sistema). |
| **FV-11** | Registrar una resolución técnica y reutilizarla como KB | **Imprescindible** | Formulario de resolución confirmada por humano; persistencia, autoría y fecha; disponible por ID para investigaciones posteriores. |
| **FV-12** | CLI de carga inicial e incremental | **Imprescindible** | Script reutilizable en Docker Compose, `--dry-run`, upsert idempotente, reportes y actualización selectiva de embeddings; sin necesidad de UI. |

**Importante:** «Imprescindible» significa **compromiso propio del MVP**, no que cada fila represente una exigencia independiente del enunciado académico.

## 6. Reglas del comportamiento de IA

- Existen **dos agentes especializados**: Triage (comprender, clasificar, proponer asignación) e Investigador (recuperar precedentes y proponer pasos). Un orquestador coordina el flujo.
- Los agentes utilizan **function calling real** —ambos, Triage e Investigador— a través de herramientas autorizadas del backend; no tienen acceso libre a SQL o al sistema operativo.
- El RAG indexa **únicamente descripción y resumen de incidencias históricas**. Los diagnósticos, resoluciones y notas pueden estar en PostgreSQL **sin embeddings**, para consultas por ID.
- La incidencia nueva o seleccionada se utiliza como **consulta** para buscar antecedentes; evitar devolver la propia incidencia como resultado similar.
- **No inventar** detalles que no existan en las fuentes. Mostrar la falta de evidencia si no se encuentran resoluciones relevantes.
- La **KB del MVP** está formada por incidencias con resoluciones relacionales: las **confirmadas por técnicos** en la aplicación y las **históricas importadas**, siempre con procedencia y estado de validación diferenciados. El agente puede proponer pasos, pero **nunca convertir sus recomendaciones en soluciones confirmadas** por sí mismo ni presentar una resolución importada como confirmada.
- El resumen generado por Triage es un **resultado del análisis**: no sustituye ni indexa automáticamente el `summary` del ticket.
- El contexto CAG es **por análisis del ticket**, no un historial conversacional; se incluye únicamente lo necesario.
- Toda asignación es **propuesta**, nunca acción automática sobre ServiceNow. El humano toma la decisión final.
- No generar ni ejecutar código de reparación. Si un ticket antiguo contiene comandos o código, pueden mostrarse como referencias históricas, no ejecutarse.

## 7. Datos y fuentes

### Modelo inicial

- Incidencias históricas: ID, título, descripción, resumen si existe, estado, categoría, prioridad, fechas, equipo.
- Historial y notas de trabajo autorizadas.
- Diagnóstico y resolución histórica importada, cuando estén documentados, con procedencia y estado de validación propios (no equivalen a resoluciones confirmadas por técnicos).
- Resoluciones nuevas registradas por el técnico: ticket asociado, texto de solución, diagnóstico/pasos opcionales, identificador del responsable, momento de confirmación y procedencia humana.
- Catálogo de equipos de soporte.

**Fuente para el MVP:** CSV/JSON u otra fuente del dominio IT de uso autorizado. **Pendiente crítico:** identificar un dataset real, suficiente y jurídicamente utilizable para la demostración académica. Los tickets inventados pueden utilizarse en tests, pero el proyecto académico exige datos reales del dominio.

### Estrategia de embeddings

- Generar vectores exclusivamente de `description` y `summary` de tickets históricos, por unidad lógica y con fragmentación adicional cuando la longitud lo exija.
- Consultar pgvector para obtener IDs de tickets similares.
- Hacer un lookup relacional por ID de las **resoluciones** (confirmadas por técnicos o importadas, diferenciadas por procedencia); **no** indexar el texto de la solución en embeddings.
- Al registrar una resolución, hacerla recuperable como conocimiento del ticket resuelto: validar su persistencia y elegibilidad en búsquedas posteriores, generando el embedding de descripción/resumen solo si falta o cambió el contenido indexable.
- Los resúmenes derivados por IA (incluido el de Triage) no sustituyen el `summary` del ticket ni se indexan sin una **política explícita de validación**; si se adopta, conservar su procedencia.
- Proteger/anonimizar la información sensible antes de usar APIs LLM/embeddings externas.

### Evolución empresarial

ServiceNow será el **sistema maestro**. En una segunda fase se integrará una sincronización que proyecte tickets autorizados en PostgreSQL para que las consultas del asistente funcionen contra su almacén local. La sincronización real, gestión completa de permisos corporativos y escritura en ServiceNow **no** forman parte del MVP.

## 8. Requisitos no funcionales de partida

- Arquitectura modular con Streamlit, FastAPI y PostgreSQL + pgvector.
- Despliegue local reproducible con Docker Compose y secretos fuera de control de versiones.
- Respuestas trazables a IDs de tickets y a ejecuciones de agentes/tools.
- Trazabilidad de las resoluciones humanas registradas y separación explícita entre **solución realmente aplicada** y **propuesta de IA**.
- Tratamiento explícito de errores, falta de datos, límites de llamadas al LLM y tiempos de respuesta.
- Separar datos originales de derivados (resúmenes, embeddings, análisis).
- Diseño preparado para incorporar control de acceso corporativo antes de utilizar información sensible en producción. En el MVP, autenticación local sencilla con usuarios de demostración validada por el backend, sin SSO.
- No prometer disponibilidad empresarial, rendimiento o seguridad de producción con el MVP académico.

## 9. Qué queda deliberadamente fuera del MVP

- Chat conversacional y memoria multivuelta.
- Vectorización de manuales, artículos de conocimiento, diagnósticos o soluciones.
- Integración de API de ServiceNow, sincronización incremental o cambios de ticket en ServiceNow.
- Correlación temporal de incidencias, detección avanzada de picos y RCA automático.
- Generación de post-mortems e informes avanzados de resolución.
- Automatización de reparaciones, ejecución de scripts y cambios de código.
- Despliegue público, SSO corporativo y escalabilidad de producción.

Estas funcionalidades podrán priorizarse más adelante con sus propias especificaciones Spec Kit, manteniendo el foco académico actual.

## 10. Criterios de éxito del MVP

Consideraremos la solución lista para entregar cuando:

- Se pueda ejecutar un **script de importación** desde Docker para carga inicial y nuevos lotes, sin duplicados al reimportar y con reporte de errores.
- El técnico pueda seleccionar un ticket y obtener un análisis completo y comprensible con Streamlit.
- Los agentes utilicen herramientas **reales**, no llamadas simuladas, y exista evidencia de la orquestación.
- RAG recupere antecedentes desde embeddings de descripción/resumen y el sistema consulte sus resoluciones relacionales por ID.
- Las referencias sean rastreables y el sistema trate correctamente la falta de evidencia.
- El humano pueda validar la asignación y el sistema guarde su decisión.
- El técnico pueda **registrar una solución confirmada** y se demuestre que otra incidencia posterior puede recuperar ese caso por RAG + consulta SQL.
- La suite de evaluación ofrezca resultados reproducibles y al menos una prueba de regresión.
- Docker Compose arranque el sistema de forma documentada y pueda grabarse un vídeo de **2–3 minutos** mostrando el funcionamiento.
- Se cumplan los requisitos y condiciones de entrega de `academic-requirements.md`.

## 11. Decisiones abiertas para abordar en SDD

Estas cuestiones **no impiden comenzar** con Spec Kit, pero el plan técnico debe resolverlas explícitamente:

- Identificar y documentar el dataset real autorizado de incidencias.
- Elegir proveedor y modelos de generación y embeddings según coste, tratamiento de datos y compatibilidad.
- Definir estructura exacta de CSV/JSON, clave estable de origen, criterio de ticket histórico elegible, campos de resumen/solución y parámetros concretos de `scripts/import_tickets.py`.
- Elegir tecnología concreta de agentes (p. ej., implementación nativa de tool calling o framework específico), sin sobreingeniería.
- Definir categorías, prioridades y catálogo de equipos para la evaluación.
- Acordar esquema de resultados de los agentes, criterios de validación y presentación en Streamlit.
- Concretar el contrato de registro de resolución, los campos mínimos, la autoría local y la política de correcciones auditadas.
- Concretar tamaño y composición de los datasets de evaluación con etiquetas de referencia.

## 12. Forma de trabajo con Spec Kit

Este documento establece **qué problema resolvemos y para quién**. `academic-requirements.md` define **qué debemos acreditar** y `architecture.md` define **las restricciones y estructura técnica iniciales**.

Durante `specify`, formular casos de uso y criterios de aceptación; durante `plan`, cerrar tecnologías y contratos; durante `tasks`, introducir verificaciones; y antes de implementar, comprobar la coherencia entre los tres documentos y los artefactos generados.
