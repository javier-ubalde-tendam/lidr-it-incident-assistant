# Guion del vídeo de demostración (RA-06 / MVP-10)

> Vídeo de 2–3 minutos del sistema funcionando en local con Docker Compose (entorno de desarrollo, proyecto por defecto).
> Preparado el 2026-12-20. Los tickets se eligieron con consultas de solo lectura sobre la BD de desarrollo
> (migración 0005, 2.385 tickets). La grabación es externa al sistema.

## 0. Preparación (fuera de cámara, una sola vez)

1. **Backups ya hechos** (2026-12-20 20:03):
   - Interno: snapshot `pre-video` en el volumen de desarrollo (`.\scripts\db_snapshot.ps1 list`).
   - Externo: `data\db_backup\lidr-it-incident-assistant-pre-video-20261220200321.dump`
     (12,5 MB, SHA-256 `11D2CF30CF626B05647E19081A982299DA5DE0D51FF389CC0CDEB31FDF15EDE8`).
2. **Solo si cambias la contraseña** del usuario de demo (`demo.javi`, nombre visible «Demo Javi»). Si ya la conoces, sáltate este punto y el 3. La introduces tú, sin eco:
   ```powershell
   docker compose run --rm -it api python scripts/manage_users.py set-password --username demo.javi
   ```
3. **Solo si cambias la contraseña** (punto 2): volver a guardar los backups para que la incluyan; si no, cada restore la desharía:
   ```powershell
   .\scripts\db_snapshot.ps1 save pre-video -Force
   ```
   ```powershell
   .\scripts\db_snapshot.ps1 export pre-video
   ```
4. **Texto de la resolución** del paso 8 copiado en el portapapeles (ver el paso 8).
5. Navegador en `http://127.0.0.1:8501`, ventana a 1920×1080 o 1280×720, zoom del navegador al 110–125 % para que se lea el texto.
6. **Ensayo recomendado** antes de la toma buena: recorrer el guion completo una vez y restaurar (paso 1). Cuesta en torno a
   0,005 USD de proveedor (dos análisis) y confirma que el paso 9 cita la resolución confirmada.

## 1. Restore inicial (antes de cada toma, fuera de cámara)

```powershell
.\scripts\db_snapshot.ps1 restore pre-video
```

- Para y vuelve a arrancar `api` y `ui` (unos 10–15 s) y deja la BD exactamente como en `pre-video`; el estado anterior queda en
  el snapshot `prerestore`.
- Comprobar que todo está arriba: `docker compose ps` (`api` *healthy*, `ui` *Up*).
- Recargar el navegador. Si sigue abierta una sesión anterior, pulsar **Cerrar sesión** para empezar la toma desde la pantalla de identificación.

## 2. Tickets de la demostración

| Paso | Ticket | Qué es | Por qué |
|---|---|---|---|
| 4–8 | **SYN-00411** (en curso) | «El lector de código de barras de la caja 8 deja de responder» | Familia con 3 antecedentes cerrados e indexados con resolución (SYN-00135, SYN-00819, SYN-01107, equipo Store Systems): permite pasos citados |
| 9 | **SYN-00627** (en curso) | Mismo problema, descripción casi igual («se reinició el equipo sin efecto») | Debe recuperar SYN-00411 y citar su resolución «confirmada por técnico» |
| 10 | **1004476** (Mendeley, real) | Ticket real de help desk, en inglés | Muestra los datos reales (RA-08) con un análisis ya existente; no consume proveedor |
| Reserva 9 | SYN-00831 (en curso) | Misma familia | Si SYN-00627 no cita la confirmada |
| Familia de reserva | SYN-00551 → SYN-01307 (nuevos) | «La impresora multifunción de planta B solo imprime en blanco y negro» (antecedentes SYN-00011, SYN-01103, SYN-01319) | Si la familia principal falla en el ensayo |

Ninguno de los tickets SYN tiene análisis previos.

## 3. Guion de la toma (≈ 2:50)

Tiempos orientativos con las esperas de los análisis **acortadas en edición** (cada análisis tarda 6–18 s).

| # | Tiempo | Acción en pantalla | Qué enseñar |
|---|---|---|---|
| 1 | 0:00–0:08 | Pantalla de título (en edición) | Texto inicial (§4) |
| 2 | 0:08–0:18 | Identificación: «Nombre de usuario» `demo.javi`, «Contraseña», **Acceder** | Acceso autenticado; API y UI solo en `127.0.0.1` |
| 3 | 0:18–0:32 | Listado «Incidencias»: escribir `caja 8` en **Buscar** y pulsar **Aplicar filtros** | Consulta y filtros sin IA; tickets abiertos y cerrados del mismo problema |
| 4 | 0:32–0:42 | **Ver detalle** en SYN-00411; recorrer «Datos originales» | Ficha del ticket; datos de origen sin modificar |
| 5 | 0:42–1:05 | En «Resultados de IA», **Analizar incidencia**; esperar (cortar en edición) | Una sola acción lanza el workflow de dos agentes |
| 6 | 1:05–1:30 | Recorrer **Triage** (resumen, categoría, prioridad, equipo propuesto) e **Investigador** (antecedentes recuperados SYN-00135/00819/01107 con similitud, posibles causas, **Pasos sugeridos** con «Citas», «Resoluciones históricas utilizadas» con procedencia «importada») | RAG con fuentes citadas; procedencia y estado de validación visibles |
| 7 | 1:30–1:40 | Abrir **Traza técnica del análisis** | Function calling real: herramientas llamadas, tokens, coste y duración |
| 8a | 1:40–1:50 | «Decisión humana»: **Aprobar el equipo propuesto** → **Registrar decisión** | Human-in-the-Loop: el técnico decide; no se escribe en ningún sistema externo |
| 8b | 1:50–2:05 | «Resolución confirmada por el técnico»: pegar el texto en **Solución aplicada (obligatoria)** → **Registrar resolución** | La resolución real pasa a la base de conocimiento y el ticket se reindexa |
| 9 | 2:05–2:35 | **‹ Volver al listado** → **Ver detalle** en SYN-00627 → **Analizar incidencia** → «Resoluciones históricas utilizadas» y citas | Aparece SYN-00411 con su resolución **confirmada por técnico**: el sistema aprende de la resolución registrada |
| 10 | 2:35–2:52 | **‹ Volver al listado** → **Buscar** `1004476` → **Ver detalle** → resultado del análisis existente | Ticket **real** (Mendeley, CC BY 4.0): antecedentes reales recuperados; sin pasos porque sus resoluciones son sintéticas sin revisar (guardarraíl de evidencia) |
| 11 | 2:52–3:00 | **Cerrar sesión**; pantalla final (en edición) | Texto final (§4) |

**Texto para el paso 8b** (copiar en el portapapeles antes de grabar):

> El cable USB del lector de la caja 8 estaba dañado. Se sustituyó por uno nuevo, se cargó el perfil estándar de TPV de tienda y la venta de prueba fue correcta.

Si falta tiempo, se puede quitar el paso 7 o acortar el 10. Opcional, si sobra: en SYN-00627, **Modificar el equipo** con
observaciones (obligatorias), para enseñar que la propuesta se puede corregir.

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
| 2 | Acceso con usuario local. Todo corre en local con Docker Compose. |
| 3 | Consulta y filtros de tickets: sin IA, sin coste. |
| 4 | Ficha del ticket con sus datos originales, que el sistema nunca modifica. |
| 5 | «Analizar incidencia»: un orquestador determinista ejecuta dos agentes en secuencia. |
| 6a | Triage: propone categoría, prioridad y equipo, validados contra el catálogo. |
| 6b | Investigador: recupera incidencias similares por búsqueda vectorial y sugiere pasos con citas. |
| 6c | Cada solución citada muestra su procedencia y si un técnico la ha validado. |
| 7 | Traza: herramientas llamadas por los agentes (function calling), tokens, coste y tiempo. |
| 8a | El técnico aprueba, modifica o rechaza la asignación. La decisión queda registrada con su autor. |
| 8b | El técnico registra la solución aplicada: entra en la base de conocimiento. |
| 9 | Un ticket parecido ya recupera esa solución como «confirmada por técnico». |
| 10 | Datos reales: tickets de help desk de Mendeley Data (CC BY 4.0). Sin soluciones validadas, el asistente no inventa pasos. |

**Texto final (3–4 s):**

> Evaluado con métricas objetivas, juez LLM con revisión humana y regresión fijada.
> Código, arquitectura y evidencias en el repositorio (README).

## 5. Riesgos y plan B

| Riesgo | Plan B |
|---|---|
| El análisis de SYN-00411 termina sin pasos sugeridos | Repetir tras el restore o usar la familia de reserva (SYN-00551) |
| SYN-00627 no cita la resolución confirmada (riesgo de priorización conocido, US5-AS7) | Restore y repetir; o usar SYN-00831; o la familia de reserva |
| El Triage no da una propuesta de equipo válida (no se puede aprobar) | Mostrar el aviso y pasar a la resolución; o repetir la toma |
| Análisis lento (> 20 s) | Cortar la espera en edición; el plazo máximo es 120 s |
| Error de proveedor (OpenAI) | El análisis queda `failed` con su motivo; restore y repetir |
| La sesión caduca durante la toma | Volver a acceder; el restore no afecta |

Después de grabar, restaurar `pre-video` si se quiere dejar la BD como estaba, o guardar el estado resultante con otro nombre.
