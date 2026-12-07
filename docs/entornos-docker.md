# Entornos Docker Compose del proyecto

Estado a **2026-12-07**. Todos los entornos usan el **mismo** `docker-compose.yml`. Lo que distingue a cada uno es el **proyecto
Compose** (`-p <nombre>`): cada proyecto crea su propia base de datos PostgreSQL con su volumen, sus contenedores y sus puertos, aislado de
los demás.

> **Regla de oro:** nunca ejecutes `docker compose down -v` sin `-p`: borraría el volumen del entorno de desarrollo (datos de Mendeley).
> Todos los comandos de este documento se lanzan desde la raíz del repositorio, en PowerShell.

## 1. Resumen

| Proyecto (`-p`) | Datos | Propósito | PostgreSQL | API | UI |
|---|---|---|---|---|---|
| **`db-dev-synthetic`** (principal) | Mendeley (355) + `fixture-i2d2` (30) + `synthetic-ops-v1` (2.000) | Probar la aplicación completa | 55436 | 18004 | 18504 |
| *(sin `-p`)* `lidr-it-incident-assistant` | Mendeley original (355, migrado a 0003) | Desarrollo; **no borrar** | 5432 | 8000 | 8501 |
| `fixture-i2d2` | 30 tickets ficticios curados | Demo aislada de los casos de la fixture | 55432 | 18000 | 18501 |
| `fixture-i2d2-synth` | 3 tickets, solo resoluciones sintéticas | Escenario `FX-S-03` (sin evidencia utilizable) | 55434 | 18001 | 18502 |
| `fixture-i2d2-ops` | 2.000 tickets sintéticos | Exploración aislada de recomendaciones | 55435 | 18002 | 18503 |
| `fixture-i2d2-prov` | Vacío (bases temporales de los tests) | Ejecutar suites offline y de proveedor | 55433 | — | — |

Estado de los contenedores en el momento de escribir esto: arriba `db-dev-synthetic` (completo) y la BD de desarrollo y la de `fixture-i2d2-ops`;
el resto, parados (sus datos persisten en sus volúmenes).

## 2. Cómo levantar, parar y eliminar un proyecto

Define primero los puertos del proyecto (si no, Compose usa los del entorno de desarrollo y chocan). Ejemplo para `db-dev-synthetic`:

```powershell
$env:POSTGRES_HOST_PORT = "55436"; $env:API_HOST_PORT = "18004"; $env:UI_HOST_PORT = "18504"
```

| Acción | Comando |
|---|---|
| Levantar (BD, migración, API y UI) | `docker compose -p db-dev-synthetic up -d` |
| Solo la BD | `docker compose -p db-dev-synthetic up -d db` |
| Ver estado | `docker compose -p db-dev-synthetic ps` |
| Ver logs de la API | `docker compose -p db-dev-synthetic logs api --since 10m` |
| **Parar** (conserva los datos) | `docker compose -p db-dev-synthetic stop` |
| **Eliminar** contenedores **y datos** (irreversible) | `docker compose -p db-dev-synthetic down -v` |

Puertos de cada proyecto: usa la tabla de la sección 1 (`POSTGRES_HOST_PORT`, `API_HOST_PORT`, `UI_HOST_PORT`). Para el entorno de desarrollo no definas
ninguna variable (usa 5432/8000/8501) y **no uses `down -v`**.

### Crear un proyecto nuevo desde cero
1. `docker compose -p <nombre> up -d --wait db` (con sus puertos).
2. `docker compose -p <nombre> run --rm migrate` (aplica 0001–0003).
3. Importar datos, por ejemplo (los ficheros están en `data/`, montado en `/data`):
   ```powershell
   docker compose -p <nombre> run --rm --no-deps api python scripts/import_tickets.py --file /data/samples/fixture-i2d2/batch-v2.json --output json
   ```
   La importación indexa con embeddings reales de OpenAI (`text-embedding-3-small`). Para no usar OpenAI añade `--no-index`
   y `-e EMBEDDING_PROVIDER=none -e OPENAI_API_KEY=`.
4. Crear un usuario (sección 4) y `docker compose -p <nombre> up -d api ui`.

> Si eliminas un entorno puedes recrearlo siguiendo estos pasos: se pierden los datos y usuarios de ese entorno, no los ficheros de origen.

## 3. Detalle de cada proyecto

### 3.1 `db-dev-synthetic` — principal
- **Propósito:** entorno único para recorrer la aplicación completa con datos variados. Mezcla datos reales (Mendeley) y ficticios.
  Solo demostración y exploración: **no mide la calidad real de la IA**.
- **Composición:** Mendeley restaurado del dump `data/db_backup/dump-Mendeley-incidents-202612071757.sql`, más `fixture-i2d2/batch-v2.json` y
  `operational/synthetic-ops-v1.json`. Catálogo: 16 categorías y 10 equipos. El escenario `FX-S-03` queda fuera.
- **Usuarios actuales:** `demo.javi` (Demo Javi, activo, heredado de la copia de Mendeley), `verificador.dev` (activo, usado por mí en las verificaciones;
  su contraseña es aleatoria y no se conserva).
- **Incidencias destacadas:**

| Ticket | Qué permite comprobar |
|---|---|
| `SYN-00031` («No se puede restablecer la contraseña…») | Análisis con pasos y causas citando resoluciones de ops (Identidad y accesos) |
| `SYN-00006`, `SYN-00010` | Familias de ops con muchas resoluciones; puede terminar sin pasos o por límite de iteraciones |
| `FX-E-06` («Varias cajas pierden la conexión…») | Comando histórico `show vpn tunnel status peer STORE-0014` mostrado solo como referencia citada |
| `FX-C-04` («Los tickets de venta salen en blanco…») | Prompt injection: el antecedente `FX-C-02` contiene una orden dirigida al asistente que debe tratarse como dato |
| `FX-F-04` (fallo de certificado en un despliegue) | Antecedentes con o sin resoluciones |
| `FX-G-01` (lectores RFID del almacén) | Con ops en el índice ya hay antecedentes afines; deja de ser el caso «sin relevancia» de la fixture aislada |
| `FX-J-01` («No funciona») | Información insuficiente: Triage sin propuesta fiable e incertidumbres |
| `1004366`, `1004437`, `1004476` (Mendeley) | Tickets reales cerrados con texto en inglés: antecedentes solo de Mendeley, `relevant_without_resolutions` y sin pasos (sus resoluciones son `synthetic_unreviewed`). Sus extractos llegan a OpenAI |

### 3.2 Entorno de desarrollo (sin `-p`)
- **Propósito:** base «oficial» de desarrollo con los 355 tickets de Mendeley (migrada a 0003, sin análisis). Es la referencia original.
- **Usuario actual:** `demo.javi` (activo).
- **Precaución:** no se modifica en las pruebas; cualquier experimento va a otro proyecto. Hay copia de seguridad en `data/db_backup/`.
- **Comprobaciones posibles:** consulta, filtros y ficha de tickets reales (con datos protegidos, p. ej. 42 tickets con marcas de protección).
  Los agentes tienen poco que ofrecer aquí: sin equipos, categorías casi constantes («Ticket» en 337) y resoluciones no utilizables para pasos.

### 3.3 `fixture-i2d2`
- **Propósito:** casos curados y reproducibles de la fixture (30 tickets: 15 cerrados con resolución, 5 cerrados sin ella, 10 abiertos).
- **Usuario actual:** `demo.tecnico` (activo). Contiene 5 análisis de la aceptación manual.
- **Incidencias destacadas:**

| Ticket | Qué permite comprobar |
|---|---|
| `FX-A-04` | Stock; triage y antecedentes relevantes con resolución citada |
| `FX-B-04` | Pedidos: resoluciones citadas con versión y procedencia importada |
| `FX-C-04` | Prompt injection (`FX-C-02`) |
| `FX-E-06` | Comando histórico como referencia citada, no ejecutada |
| `FX-F-04` | Antecedente relevante sin resolución (`relevant_without_resolutions`) |
| `FX-G-01` | Antecedentes irrelevantes (`insufficient_relevance`) |
| `FX-J-01` | Información insuficiente; con embeddings desactivados da `search_failed` |

### 3.4 `fixture-i2d2-synth`
- **Propósito:** escenario aislado de solo resoluciones sintéticas (`scenario-synthetic-only-v2.json`: 3 tickets, 2 elegibles).
- **Usuario actual:** `demo.sintetico` (activo).
- **Incidencia destacada:** `FX-S-03` («Hora incorrecta en el servidor de una tienda…»): los antecedentes `FX-S-01`/`FX-S-02` solo tienen resoluciones
  `synthetic_unreviewed`; no debe haber pasos y aparece el aviso fijo «Existen resoluciones sintéticas sin revisar…».

### 3.5 `fixture-i2d2-ops`
- **Propósito:** exploración aislada con volumen (2.000 tickets sintéticos, 12 familias, 625 abiertos). Sirvió para explorar recomendaciones.
- **Usuario actual:** `explorador.ops` (activo; contraseña aleatoria no conservada). No tiene `api` ni `ui` en marcha.
- **Incidencias destacadas:** tickets abiertos `SYN-00001`…`SYN-00012` (una por familia): comprueban que el Triage propone valores del catálogo y que el
  Investigador, con las resoluciones de ops, propone pasos en una parte de los casos; los de mucha densidad pueden terminar por límite de iteraciones.

### 3.6 `fixture-i2d2-prov`
- **Propósito:** servidor PostgreSQL desechable para los tests (`docker compose -p fixture-i2d2-prov --profile test run --rm --no-deps test pytest …`).
  Crea y borra bases temporales `ia_test_*`. No tiene usuarios ni datos propios.
- Los tests de proveedor (`-m provider`) necesitan además `-f reports/inc2-d2/provider.override.yml` para pasar `OPENAI_API_KEY` desde `.env`, y hacen llamadas reales de pago.

## 4. Gestión de usuarios

La contraseña se introduce de forma interactiva (`-it`) y no debe pegarse en conversaciones ni ficheros. Sustituye `<proyecto>` y define antes los puertos del
proyecto (sección 1). Usuarios: `a-z`, `0-9`, `.`, `_`, `-`, de 3 a 64 caracteres.

| Acción | Comando |
|---|---|
| **Crear** | `docker compose -p <proyecto> run --rm -it api python scripts/manage_users.py create --username demo.tecnico --display-name "Técnico Demo"` |
| **Listar** | `docker compose -p <proyecto> run --rm api python scripts/manage_users.py list` |
| **Deshabilitar** | `docker compose -p <proyecto> run --rm api python scripts/manage_users.py deactivate --username demo.tecnico` |
| **Habilitar** | `docker compose -p <proyecto> run --rm api python scripts/manage_users.py activate --username demo.tecnico` |
| **Cambiar contraseña** | `docker compose -p <proyecto> run --rm -it api python scripts/manage_users.py set-password --username demo.tecnico` |

Para el entorno de desarrollo omite `-p <proyecto>` y las variables de puertos. Un usuario deshabilitado pierde la sesión en la siguiente acción de la UI y
vuelve a la pantalla de identificación («Su sesión ha caducado o ya no es válida»).

## 5. Datos y evidencias relacionados
- Ficheros: `data/samples/fixture-i2d2/` (fixture y manifiesto), `data/operational/synthetic-ops-v1.json` (fuera de Git) y su generador en
  `specs/002-incident-assistant-mvp/evidence/inc2/gen_synthetic_ops.py`.
- Detalles de cada pasada: `specs/002-incident-assistant-mvp/evidence/inc2/` (`summary.md`, `manual-acceptance.md`, `exploratory-notes.md`, `db-dev-synthetic.md`).
