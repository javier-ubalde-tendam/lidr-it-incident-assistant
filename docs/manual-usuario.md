# Manual de usuario — Asistente de incidencias IT

Resumen ejecutivo para técnicos y responsables. Describe qué hace la aplicación y cómo se usa, sin detalles técnicos.

## 1. Para qué sirve

El asistente ayuda a un técnico de soporte IT a **resolver incidencias más rápido y con más criterio**. Analiza una incidencia, propone a quién asignarla y qué hacer, y se apoya en casos y soluciones anteriores de la propia organización. **La decisión final siempre es del técnico.**

## 2. Qué ofrece

| Función | Qué hace por usted |
|---|---|
| **Consulta de incidencias** | Lista y filtra las incidencias; muestra el detalle completo de cada una. |
| **Triage asistido (IA)** | Propone categoría, prioridad y equipo responsable para la incidencia. |
| **Investigación con evidencias** | Busca incidencias similares y soluciones históricas; propone causas posibles y pasos de diagnóstico, **citando de dónde sale cada una**. |
| **Aviso de evidencia insuficiente** | Si no hay antecedentes fiables, lo dice en lugar de inventar una respuesta. |
| **Revisión y decisión (HITL)** | El técnico **aprueba, modifica o rechaza** la propuesta de asignación. Queda registrado quién decidió, cuándo y qué se propuso. |
| **Registro de resoluciones** | El técnico anota la solución realmente aplicada; esta pasa a ser conocimiento reutilizable para futuros casos. |
| **Trazabilidad** | Cada análisis guarda qué se consultó, qué se propuso y con qué coste, sin exponer datos sensibles. |

## 3. Recorrido típico (5 pasos)

1. **Entrar** con su usuario.
2. **Elegir una incidencia** de la lista (puede filtrar por estado, categoría, etc.).
3. **Pulsar «Analizar»**: en unos instantes verá la propuesta de triage, las incidencias similares y las soluciones históricas con sus citas.
4. **Decidir** sobre la asignación: aprobar, modificar o rechazar. Los datos originales de la incidencia nunca se alteran.
5. **Registrar la resolución** una vez resuelta: alimenta la base de conocimiento.

## 4. Cómo interpretar lo que muestra

- **Citas**: cada causa o paso apunta a una incidencia o resolución concreta que puede abrir y comprobar.
- **Procedencia de las soluciones**: se distingue entre una solución **confirmada por un técnico** y una **importada sin validar**. Trate estas últimas como orientación, no como verdad.
- **Evidencia suficiente / insuficiente**: indica cuánta confianza merece la propuesta.
- **La IA propone, usted decide**: ninguna propuesta se aplica sin su aprobación.

## 5. Garantías de seguridad y control

- Acceso solo con sesión válida.
- La IA no modifica incidencias ni toma decisiones por su cuenta.
- Los datos personales y credenciales se protegen antes de enviar texto al proveedor de IA.
- Todo queda auditado: autor, momento y contenido de cada decisión.

## 6. Limitaciones actuales

- Es un **MVP**: pensado para demostrar el flujo completo, con datos sintéticos de evaluación.
- La calidad de la propuesta depende del conocimiento acumulado: con pocos antecedentes, el asistente avisará de que la evidencia es insuficiente.
- Las soluciones importadas no validadas deben contrastarse antes de aplicarlas.
