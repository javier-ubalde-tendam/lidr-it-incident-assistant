# Guion del vídeo de demostración (RA-06 / MVP-10)

> Vídeo de 2–3 minutos del sistema funcionando en local con Docker Compose (entorno de desarrollo, proyecto por defecto).
> Preparado el 2026-12-20 y revisado el 2026-12-26 tras el primer ensayo: la pareja de tickets se eligió con los rankings
> de recuperación de análisis ya ejecutados (consultas de solo lectura sobre la BD de desarrollo, migración 0005, 2.385 tickets).
> La grabación es externa al sistema.

## 0. Preparación (fuera de cámara, una sola vez)

1. **Backups ya hechos** (2026-12-26 15:57): `pre-video-2` = `pre-video` (2026-12-20) sin el análisis de prueba de FX-F-04,
   para que el ticket que se analiza llegue sin análisis previo.
   - Interno: snapshot `pre-video-2` en el volumen de desarrollo (`.\scripts\db_snapshot.ps1 list`).
   - Externo: `data\db_backup\default-pre-video-2-20261226155751.dump`
     (12,5 MB, SHA-256 `388A3C83D19A5E4DD64CE32E9F195B0E7618B85FE2569818762E80A4F2F35BF7`).
   - `pre-video` y su dump se conservan sin cambios.
2. **Solo si cambias la contraseña** del usuario de demo (`demo.javi`, nombre visible «Demo Javi»). Si ya la conoces, sáltate este punto y el 3. La introduces tú, sin eco:
   ```powershell
   docker compose run --rm -it api python scripts/manage_users.py set-password --username demo.javi
   ```
3. **Solo si cambias la contraseña** (punto 2): volver a guardar los backups para que la incluyan; si no, cada restore la desharía:
   ```powershell
   .\scripts\db_snapshot.ps1 save pre-video-2 -Force
   ```
   ```powershell
   .\scripts\db_snapshot.ps1 export pre-video-2
   ```
4. **Textos a pegar** a mano en un bloc de notas a la vista: la resolución del paso 9 y los dos campos de la corrección del
   paso 12 (ver debajo de la tabla del §3).
5. Navegador en `http://127.0.0.1:8501`, ventana a 1920×1080 o 1280×720, zoom del navegador al 110–125 % para que se lea el texto.
6. **Ensayo recomendado** antes de la toma buena: recorrer el guion completo una vez y volver a hacer el §1. Cuesta menos de
   0,01 USD de proveedor (tres análisis) y confirma que el paso 10 cita la resolución confirmada.
7. **Docker Desktop:** en la pestaña *Containers*, activar «Only show running containers» para que no aparezcan otros
   proyectos parados. Tener Docker Desktop visible junto al terminal para que en la toma se vean aparecer los contenedores.

## 1. Antes de cada toma (fuera de cámara): restore y contenedores fuera

```powershell
# Restaurar el backup pre-video-2. Para api y ui, restaura la BD y los vuelve a arrancar. El estado anterior queda guardado en prerestore:
.\scripts\db_snapshot.ps1 restore pre-video-2
```

```powershell
# Quitar los contenedores del asistente sin tocar los datos. OJO: NO USAR NUNCA -v, para no borrar el volumen persistente de datos
docker compose down
```

```powershell
# Comprobar que el volumen sigue ahí. Debe aparecer el volumen del proyecto lidr-it-incident-assistant
docker volume ls --filter name=lidr-it-incident-assistant
```

- El restore necesita la BD arrancada: hacerlo **antes** del `down`. Los datos restaurados y los snapshots internos viven en el
  volumen, que `down` sin `-v` conserva.
- Tras el `down`, Docker Desktop no muestra ningún contenedor del asistente. Cerrar la pestaña del navegador de la toma anterior
  (la sesión de Streamlit se pierde al parar `ui`).

## 2. Tickets de la demostración

Pareja principal: dos tickets escritos a mano (conjunto de evaluación `fixture-i2d2`) que describen **el mismo problema con
palabras distintas**, para que la búsqueda vectorial se vea como búsqueda por significado y no por texto copiado.

| Paso | Ticket | Descripción (resumida) | Papel en la demo |
|---|---|---|---|
| 3c–8, 10, 13 | **FX-F-04** (en curso) | «Al desplegar la nueva versión del servicio de pedidos, el paso de verificación falla indicando un problema con el certificado del servicio. No se ha publicado nada en producción…» | **El único ticket que se analiza**, tres veces: sin resolución en FX-F-02 (paso 5), con su resolución registrada (paso 10) y con la resolución corregida (paso 13) |
| 3b, 9, 12 | **FX-F-02** (cerrado) | «Tras desplegar una nueva versión del servicio de pedidos, los clientes de la aplicación reciben errores de certificado caducado. El despliegue terminó sin errores…» | **No se analiza nunca.** Ticket histórico ya indexado: lo encuentra la búsqueda vectorial al analizar FX-F-04, en los dos análisis. No tiene ninguna resolución; el técnico registra la suya en el paso 9 y la corrige en el 12 (con la marca «Demo LIDR») |
| 11 | **1004476** (Mendeley, real) | Ticket real de help desk, en inglés | Muestra los datos reales (RA-08) con un análisis ya existente; no consume proveedor |
| Reserva | FX-A-01 → SYN-00421 | Diferencias de stock entre tienda y almacén tras la sincronización nocturna (redacciones distintas) | Si la pareja principal falla en el ensayo; SYN-00421 no tiene resolución |

**Cómo leer la pareja:** FX-F-04 es el problema nuevo que se analiza; FX-F-02 es el caso antiguo que el análisis
encuentra. FX-F-02 aparece como antecedente **en todos los análisis** (pasos 6, 10 y 13); lo que cambia entre ellos no es el
antecedente sino su resolución: en el paso 9 se le registra una resolución confirmada y en el paso 12 se corrige. Por eso el
primer análisis no sugiere pasos, el segundo sí y el tercero usa ya la versión corregida.

**Por qué esta pareja es fiable** (análisis de prueba sobre FX-F-04 del 2026-12-07, presente en `pre-video` y retirado de `pre-video-2`;
el orden de los antecedentes depende solo del texto de los tickets, no de ese análisis):

- FX-F-02 salió **n.º 1** de los antecedentes con similitud **0,786**; el siguiente, FX-F-01 (otro despliegue, pero con un
  bloqueo de base de datos), con 0,674. La consulta es el texto del ticket, que no cambia, así que el orden se repite.
- El análisis terminó con FX-F-02 «relevante», situación `relevant_without_resolutions`, **0 pasos sugeridos** y equipo
  propuesto válido (Integration Platform), en 7,5 s. Es exactamente el «antes» que se enseña en la toma.
- FX-F-02 no tiene resoluciones: la que se registra en el paso 9 es la única, y el «después» del paso 10 solo puede venir de ella.

Lo que **no** está garantizado: que el Investigador cite la resolución en los pasos lo decide el modelo (riesgo conocido
US5-AS7). Sí está garantizado que FX-F-02 aparece primero y que su resolución confirmada se entrega al Investigador.

## 3. Guion de la toma (≈ 3:55)

Tiempos orientativos con las esperas de los análisis **acortadas en edición** (cada análisis tarda 6–18 s). Antes de cada
búsqueda nueva, comprobar que los desplegables de la búsqueda anterior están en «Todos»/«Todas» (los filtros se combinan).

| # | Tiempo | Acción en pantalla | Qué enseñar |
|---|---|---|---|
| 1 | 0:00–0:07 | Pantalla de título (en edición) | Texto inicial (§4) |
| D1 | 0:07–0:17 | `docker compose up -d --build --wait` | en Docker Desktop aparecen `db`, `migrate`, `api` y `ui`Instalación y arranque con Docker Compose: imágenes construidas, migraciones aplicadas por `migrate` (termina en *Exited (0)*) y servicios con healthcheck |
| D2 | 0:17–0:22 | `docker compose ps` | Servicios en marcha: `api` *healthy*, `ui` *Up* (`migrate` no sale porque ya terminó; con `-a` se vería *Exited (0)*) |
| D3 | 0:22–0:27 | `Invoke-RestMethod http://127.0.0.1:8000/health` | La API responde `database: ok`, `migration: up_to_date`, `revision: 0005` |
| 2 | 0:27–0:34 | Abrir `http://127.0.0.1:8501` usuario `demo.javi` | Acceso autenticado; API y UI solo en `127.0.0.1` |
| 3a | 0:34–0:42 | **Buscar** con texto `despliegue` → **96 tickets** en varias páginas | Búsqueda por texto en identificador y título |
| 3b | 0:42–0:52 | Sin borrar texto `despliegue`: **Estado** = «Cerrado» y **Prioridad** = «Highest» **16 tickets** entre ellos **FX-F-02** «Certificado caducado en el servicio de pedidos tras el despliegue» | Filtros combinados por campo (estado, prioridad; también categoría, equipo y análisis). El número entre paréntesis de cada opción es el total del catálogo, no el del filtro |
| 3c | 0:52–1:00 | **Limpiar filtros** → escribir `FX-F-04` en **Buscar** → **Aplicar filtros** (1 ticket) → **Ver detalle** | Búsqueda por identificador de la incidencia a analizar |
| 4 | 1:00–1:06 | Recorrer «Datos originales» de FX-F-04 | Ficha del ticket; datos de origen sin modificar; aún sin categoría, prioridad ni equipo |
| 5 | 1:06–1:16 | En «Resultados de IA», **Analizar incidencia**; esperar (cortar en edición) | Una sola acción lanza el workflow de dos agentes |
| 6 | 1:16–1:36 | Recorrer **Triage** (resumen, categoría, prioridad, equipo propuesto) e **Investigador** (antecedente FX-F-02 con su similitud, posibles causas, **sin pasos sugeridos**) | RAG: encuentra el caso cerrado FX-F-02 aunque esté redactado de otra forma; como FX-F-02 aún no tiene ninguna resolución, no hay solución con evidencia y el asistente no inventa pasos |
| 7 | 1:36–1:44 | Abrir **Traza técnica del análisis** | Function calling real: herramientas llamadas, tokens, coste y duración |
| 8 | 1:44–1:52 | «Decisión humana»: **Aprobar el equipo propuesto** → **Registrar decisión** | Human-in-the-Loop: el técnico decide; no se escribe en ningún sistema externo |
| 9 | 1:52–2:12 | **‹ Volver al listado** → **Buscar** `FX-F-02` → **Aplicar filtros** → **Ver detalle** → «Resolución confirmada por el técnico»: pegar el texto en **Solución aplicada (obligatoria)** → **Registrar resolución** | El técnico documenta cómo se resolvió el caso anterior; entra en la base de conocimiento |
| 10 | 2:12–2:42 | **‹ Volver al listado** → **Buscar** `FX-F-04` → **Aplicar filtros** → **Ver detalle** → **Analizar incidencia** → **Pasos sugeridos** con «Citas» y «Resoluciones históricas utilizadas» | Mismo ticket, mismo antecedente: FX-F-02 vuelve a salir como en el paso 6, pero ahora **con su resolución confirmada por técnico** (paso 9). El Investigador propone pasos citándola: el sistema aprende de lo registrado |
| 11 | 2:42–3:00 | **‹ Volver al listado** → **Buscar** `1004476` → **Aplicar filtros** → **Ver detalle** → resultado del análisis existente | Ticket **real** (Mendeley, CC BY 4.0): antecedentes reales recuperados; sin pasos porque sus resoluciones son sintéticas sin revisar (guardarraíl de evidencia) |
| 12 | 3:00–3:28 | **‹ Volver al listado** → **Buscar** `FX-F-02` → **Aplicar filtros** → **Ver detalle** → abrir **Corregir la resolución** → pegar el texto en **Diagnóstico o causa (opcional)** y en **Motivo de la corrección (obligatorio)** → **Registrar corrección** → abrir **Historial de versiones (2)** | La resolución se corrige sin perder la anterior: versión 2 vigente, versión 1 «sustituida», cada una con su autor y el motivo |
| 13 | 3:28–3:48 | **‹ Volver al listado** → **Buscar** `FX-F-04` → **Aplicar filtros** → **Ver detalle** → **Analizar incidencia** → «Resoluciones históricas utilizadas» (y, si la recoge, **Pasos sugeridos**) | El nuevo análisis usa la **versión 2** de la resolución de FX-F-02: se ve «Demo LIDR» en el texto recuperado. La versión sustituida queda en el historial, pero no se reutiliza |
| 14 | 3:48–3:55 | **Cerrar sesión**; pantalla final (en edición) | Texto final (§4) |

**Texto para el paso 9** (Solución aplicada):

> La imagen desplegada incluía una cadena de certificados intermedia caducada. Se sustituyó por la cadena vigente del gestor de secretos, se reinició el servicio y se verificó la conexión desde la aplicación.

**Textos para el paso 12** (se añade el diagnóstico e incluir la marca **«Demo LIDR»** en los textos corregidos, también en
**Solución aplicada**, para que el paso 13 muestre de forma visible que se recupera la versión nueva):

- Solución aplicada: el texto del paso 9 con «Demo LIDR» añadido (por ejemplo, al final: `(Demo LIDR)`).
- Diagnóstico o causa: `Demo LIDR. La revisión previa al despliegue solo comprobaba el certificado final, no la cadena intermedia empaquetada en la imagen.`
- Motivo de la corrección: `Demo LIDR. Se añade el diagnóstico de la causa raíz tras la revisión posterior.`

Si falta tiempo para quedar cerca de 3:00: dejar en los pasos D1–D3 solo lo imprescindible (el `up` con la espera cortada y el `ps`), quitar el paso 7, acortar el 11 o hacer el 3b con un solo filtro (Estado «Cerrado»: 68
tickets). En `pre-video-2`, FX-F-04 llega **sin análisis** («Sin análisis» en el listado): el primer análisis es el del paso 5.

## 4. Textos para la edición

**Texto inicial (pantalla de título, 6–8 s):**

> **Asistente de incidencias IT**
> Analiza un ticket con dos agentes de IA: el **Triage** propone categoría, prioridad y equipo; el **Investigador** busca incidencias
> similares (RAG sobre tickets históricos, incluidos tickets reales) y sugiere pasos citando sus fuentes.
> El técnico decide siempre (Human-in-the-Loop) y sus resoluciones alimentan la base de conocimiento.
> FastAPI · Streamlit · PostgreSQL + pgvector · OpenAI · Docker Compose.

**Rótulos por paso** (una o dos líneas, en la parte inferior):

| # | Rótulo |
|---|---|
| D1 | Instalación y arranque con un solo comando: Docker Compose construye las imágenes, aplica las migraciones y levanta los servicios. |
| D2 | Cuatro servicios: base de datos PostgreSQL + pgvector, migraciones, API FastAPI e interfaz Streamlit. |
| D3 | La API comprueba la base de datos y la versión del esquema. |
| 2 | Acceso con usuario local. API e interfaz solo en 127.0.0.1. |
| 3a | Búsqueda por texto en identificador y título: sin IA, sin coste. |
| 3b | Filtros combinados por estado y prioridad (también categoría, equipo y análisis). |
| 3c | Búsqueda directa por identificador del ticket que vamos a analizar. |
| 4 | Ficha del ticket con sus datos originales, que el sistema nunca modifica. |
| 5 | «Analizar incidencia»: un orquestador determinista ejecuta dos agentes en secuencia. |
| 6a | Triage: propone categoría, prioridad y equipo, validados contra el catálogo. |
| 6b | Investigador: la búsqueda vectorial encuentra un caso parecido redactado con otras palabras. |
| 6c | Ese caso no tiene una solución documentada: el asistente no inventa pasos. |
| 7 | Traza: herramientas llamadas por los agentes (function calling), tokens, coste y tiempo. |
| 8 | El técnico aprueba, modifica o rechaza la asignación. La decisión queda registrada con su autor. |
| 9 | El técnico registra cómo se resolvió el caso anterior: entra en la base de conocimiento. |
| 10 | Mismo ticket, mismo caso parecido; pero ahora ese caso tiene una solución «confirmada por técnico» y el asistente sugiere pasos citándola. |
| 11 | Datos reales: tickets de help desk de Mendeley Data (CC BY 4.0). Sin soluciones validadas, el asistente no inventa pasos. |
| 12 | Corregir una resolución crea una versión nueva: la anterior se conserva con su autor y el motivo del cambio. |
| 13 | El siguiente análisis ya usa la versión corregida (marca «Demo LIDR»): la base de conocimiento se mantiene al día. |

**Texto final (3–4 s):**

> Evaluado con métricas objetivas, juez LLM con revisión humana y regresión fijada.
> Código, arquitectura y evidencias en el repositorio (README).

## 5. Riesgos y plan B

| Riesgo | Plan B |
|---|---|
| El primer análisis de FX-F-04 ya propone pasos (otro antecedente con resolución importada) | Sigue sirviendo: en el paso 10 se compara qué cambia al aparecer la resolución confirmada de FX-F-02 |
| El paso 10 no cita la resolución confirmada (riesgo de priorización conocido, US5-AS7) | Enseñar en «Resoluciones históricas utilizadas» o en la traza que la recuperó; o restore y repetir; o la pareja de reserva |
| El Triage no da una propuesta de equipo válida (no se puede aprobar) | Mostrar el aviso y pasar a la resolución; o repetir la toma |
| Análisis lento (> 20 s) | Cortar la espera en edición; el plazo máximo es 120 s |
| Error de proveedor (OpenAI) | El análisis queda `failed` con su motivo; restore y repetir |
| La sesión caduca durante la toma | Volver a acceder; el restore no afecta |

Después de grabar, restaurar `pre-video-2` si se quiere dejar la BD como estaba, o guardar el estado resultante con otro nombre.
