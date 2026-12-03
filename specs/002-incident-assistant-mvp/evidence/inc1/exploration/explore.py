"""Recorrido exploratorio I1-C sobre la API real y los 355 tickets de Mendeley (solo lectura).

Se ejecuta en el contenedor `ui-test` con `AppTest` y el cliente HTTP real (sin simulaciones).
Imprime solo contadores; no imprime contraseñas, tokens ni textos de tickets.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "/app/tests")
from fake_api import visible_text  # noqa: E402
from incident_ui.api_client import ApiClient, TicketFilters  # noqa: E402
from incident_ui.config import load_settings  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

USERNAME = "inc1c.exploracion"
PASSWORD = Path("/reports/inc1-c/env/.explore-secret").read_text()
APP = "/app/src/incident_ui/app.py"
TECHNICAL = re.compile(r"\b(None|null|NaN|undefined)\b")
results: dict[str, object] = {}
problems: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    results[name] = {"ok": ok, "detail": detail}
    if not ok:
        problems.append(f"{name}: {detail}")


def new_app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=30).run()


def login_app(app: AppTest) -> AppTest:
    app.text_input(key="login_username").input(USERNAME)
    app.text_input(key="login_password").input(PASSWORD)
    app.button(key="login_submit").click()
    return app.run()


# 1. Login
app = new_app()
app.text_input(key="login_username").input(USERNAME)
app.text_input(key="login_password").input("contrasena-incorrecta-1")
app.button(key="login_submit").click()
app.run()
check("login_wrong_generic", [e.value for e in app.error] == ["Credenciales no válidas."], [e.value for e in app.error])
app = login_app(app)
check("login_ok_sidebar_name", "Exploracion I1-C" in visible_text(app) and not app.exception)

# 2. Listado y paginación
text = visible_text(app)
total = int(re.search(r"(\d+) incidencias", text).group(1))  # type: ignore[union-attr]
check("list_total_355", total == 355, total)
check("list_page_label", "Página 1 de 15" in text)
seen: set[str] = set()
pages = 0
while True:
    pages += 1
    ids = {b.key for b in app.button if str(b.key).startswith("open_")}
    seen |= ids
    next_button = app.button(key="page_next")
    if next_button.disabled:
        break
    next_button.click()
    app.run()
check("pagination_pages", pages == 15, pages)
check("pagination_distinct_tickets", len(seen) == 355, len(seen))

# 3. Catálogo y filtros con valores existentes
client = ApiClient(load_settings())
token = client.login(USERNAME, PASSWORD).access_token
catalog = client.catalog(token)
check(
    "catalog_values",
    True,
    {
        "categories": [(e.value, e.ticket_count) for e in catalog.categories],
        "priorities": [(e.value, e.ticket_count) for e in catalog.priorities],
        "teams": [(e.value, e.ticket_count) for e in catalog.teams],
    },
)
app = new_app()
app = login_app(app)
check("catalog_teams_empty_disabled", not catalog.teams and app.selectbox(key="filter_team").disabled)
check("catalog_teams_caption", "Sin valores en el catálogo" in visible_text(app))
mismatches = []
for field, entries in (("category", catalog.categories), ("priority", catalog.priorities)):
    for entry in entries:
        app = new_app()
        app = login_app(app)
        app.selectbox(key=f"filter_{field}").select(entry.value)
        app.button(key="filter_submit").click()
        app.run()
        shown = int(re.search(r"(\d+) incidencias?", visible_text(app)).group(1))  # type: ignore[union-attr]
        if shown != entry.ticket_count:
            mismatches.append((field, entry.value, shown, entry.ticket_count))
check("filters_match_catalog_counts", not mismatches, mismatches)

app = new_app()
app = login_app(app)
app.selectbox(key="filter_status").select("closed")
app.button(key="filter_submit").click()
app.run()
check("filter_status_closed", "355 incidencias" in visible_text(app))
app = new_app()
app = login_app(app)
app.selectbox(key="filter_status").select("new")
app.button(key="filter_submit").click()
app.run()
check("filter_status_new_empty", "No hay incidencias que coincidan" in visible_text(app))
app.button(key="filter_clear").click()
app.run()
check("filter_clear_restores", "355 incidencias" in visible_text(app))
app.selectbox(key="filter_has_analysis").select(True)
app.button(key="filter_submit").click()
app.run()
check("filter_has_analysis_true_empty", "No hay incidencias que coincidan" in visible_text(app))
app.button(key="filter_clear").click()
app.run()
sample = client.list_tickets(token, TicketFilters(), page=1, page_size=1).items[0]
app.text_input(key="filter_q").input(sample.external_id)
app.button(key="filter_submit").click()
app.run()
check("search_by_external_id", "1 incidencia" in visible_text(app) and sample.external_id in visible_text(app))

# 4. Detalle de los 355 tickets
all_ids = []
page_no = 1
while True:
    page = client.list_tickets(token, TicketFilters(), page=page_no, page_size=100)
    all_ids += [i.id for i in page.items]
    if page_no * 100 >= page.total:
        break
    page_no += 1
stats: Counter[str] = Counter()
bad: list[str] = []
for ticket_id in all_ids:
    detail = client.get_ticket(token, ticket_id)
    app = new_app()
    app = login_app(app)
    app.session_state["selected_ticket_id"] = ticket_id
    app.run()
    rendered = visible_text(app)
    if app.exception:
        bad.append(f"{ticket_id}: exception")
        continue
    headers = [h.value for h in app.subheader]
    if headers != ["Datos originales", "Resoluciones históricas", "Resultados de IA", "Decisión humana"]:
        bad.append(f"{ticket_id}: headers {headers}")
    raw = " ".join(
        [detail.ticket.short_description, detail.ticket.description, detail.ticket.summary or ""]
        + [e.content for e in detail.history]
        + [r.solution_text + (r.diagnosis or "") + (r.steps_text or "") for r in detail.resolutions]
    )
    if len(TECHNICAL.findall(rendered)) > len(TECHNICAL.findall(raw)):
        bad.append(f"{ticket_id}: texto técnico None/null")
    stats["tickets"] += 1
    stats["with_resolution"] += bool(detail.resolutions)
    stats["without_resolution"] += not detail.resolutions
    stats["imported_warning"] += len(app.warning)
    stats["confirmed_by_technician_shown"] += len(app.success)
    stats["history_truncated"] += detail.history_truncated
    stats["with_ph_markers"] += any("ph_*" in c.value for c in app.caption)
    stats["no_summary_message"] += "Este ticket no tiene resumen" in rendered
    stats["no_team_unavailable"] += "No disponible" in rendered
    stats["errors_shown"] += len(app.error)
check("detail_all_tickets_render", not bad and stats["tickets"] == 355, bad[:10])
check("detail_stats", True, dict(stats))
check("detail_resolution_split", stats["with_resolution"] == 303 and stats["without_resolution"] == 52)
check("detail_imported_warnings_303", stats["imported_warning"] == 303)
check("detail_no_confirmed_shown", stats["confirmed_by_technician_shown"] == 0)

# 5. Selección real por botón y vuelta
app = new_app()
app = login_app(app)
app.button(key="open_" + str(all_ids[0])).click()
app.run()
check("click_opens_detail", app.session_state["selected_ticket_id"] == all_ids[0] and not app.exception)
app.button(key="detail_back").click()
app.run()
check("back_to_list", "selected_ticket_id" not in app.session_state)

# 6. Logout
session_token = app.session_state["auth_session"].token
app.sidebar.button(key="logout").click()
app.run()
check("logout_returns_to_login", app.text_input(key="login_username") is not None)
try:
    client.catalog(session_token)
    check("logout_token_revoked", False, "el token sigue válido")
except Exception as exc:  # noqa: BLE001
    check("logout_token_revoked", type(exc).__name__ == "NotAuthenticated", type(exc).__name__)

print(json.dumps(results, indent=1, ensure_ascii=False, default=str))
print("PROBLEMAS:", problems or "ninguno")
Path("/reports/inc1-c/env/exploration-summary.json").write_text(
    json.dumps({"results": results, "problems": problems}, indent=1, ensure_ascii=False, default=str),
    encoding="utf-8",
)
sys.exit(1 if problems else 0)
