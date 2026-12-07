"""Pasada de verificación del entorno `db-dev-synthetic` (Mendeley + fixture-i2d2 + synthetic-ops-v1).

Analiza una selección de tickets con el orquestador real y resume (sin textos libres) situación de evidencia, origen de
los antecedentes entregados (por `source_system`), pasos, citas y consumo.
"""
import json
import secrets
import sys

from sqlalchemy import text

from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.tickets.views import UserRef

out = sys.argv[1]
wanted = [e for e in sys.argv[2].split(",")]
deps = build_dependencies(Settings())
assert deps.analysis_orchestrator is not None
username = "verificador.dev"
with deps.engine.connect() as c:
    uid = c.execute(text("select id from users where username=:u"), {"u": username}).scalar()
    systems = {r[0]: (r[1], r[2]) for r in c.execute(text("select id, source_system, external_id from tickets"))}
    ids = {r[0]: r[1] for r in c.execute(text("select external_id, id from tickets"))}
if uid is None:
    uid = deps.user_admin.create_user(username, "Verificador db-dev-synthetic", secrets.token_urlsafe(24))
user = UserRef(id=int(uid), display_name="Verificador db-dev-synthetic")
rows = []
for ext in wanted:
    d = deps.analysis_orchestrator.analyze(ids[ext], user)
    prec = [s for s in d.sources if s.source_kind == "precedent"]
    by_sys: dict[str, int] = {}
    for s in prec:
        by_sys[systems[s.ticket_id][0]] = by_sys.get(systems[s.ticket_id][0], 0) + 1
    res = [s for s in d.sources if s.source_kind == "resolution"]
    inv, tr = d.investigation_result or {}, d.triage_result or {}
    rows.append({
        "external_id": ext, "source_system": systems[ids[ext]][0], "status": d.status, "reason": d.status_reason,
        "evidence_situation": d.evidence_situation,
        "triage": {k: (tr.get(k) or {}).get("value") for k in ("category", "priority", "team")},
        "precedents_by_source_system": by_sys, "resolutions_delivered": len(res),
        "resolutions_cited": sum(1 for s in res if s.cited), "steps": len(inv.get("steps") or []),
        "causes": len(inv.get("possible_causes") or []), "input_tokens": d.input_tokens,
        "output_tokens": d.output_tokens, "duration_ms": d.duration_ms})
    print(ext, d.status, d.evidence_situation, by_sys, flush=True)
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
