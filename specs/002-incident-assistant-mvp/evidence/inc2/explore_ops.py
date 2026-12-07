"""Análisis exploratorios (T032) sobre el dataset sintético `synthetic-ops-v1` en la BD aislada.

Ejecuta el orquestador real (LLM y embeddings reales) sobre tickets abiertos de cada familia y vuelca un
resumen JSON sin textos libres de los tickets. Usuario técnico efímero con contraseña aleatoria descartada.
"""
import json
import secrets
import sys

from sqlalchemy import text

from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.tickets.views import UserRef

out = sys.argv[1]
per_family = int(sys.argv[2]) if len(sys.argv) > 2 else 1
deps = build_dependencies(Settings())
assert deps.analysis_orchestrator is not None
username = "explorador.ops"
with deps.engine.connect() as c:
    uid = c.execute(text("select id from users where username=:u"), {"u": username}).scalar()
if uid is None:
    uid = deps.user_admin.create_user(username, "Explorador sintético", secrets.token_urlsafe(24))
user = UserRef(id=int(uid), display_name="Explorador sintético")
with deps.engine.connect() as c:
    rows = c.execute(text(
        "select id, external_id from tickets where status <> 'Closed' order by id")).all()
names = ["Stock", "Pedidos", "TPV", "Pagos", "Red y VPN", "Correo y colaboración", "Identidad y accesos",
         "Despliegue", "Integración", "Logística y almacén", "Equipos y endpoint", "Datos e informes"]
fam = lambda ext: names[(int(ext.split("-")[1]) - 1) % len(names)]  # noqa: E731
chosen, seen = [], {}
for tid, ext in rows:
    f = fam(ext)
    if seen.get(f, 0) < per_family:
        seen[f] = seen.get(f, 0) + 1
        chosen.append((tid, ext, f))
results = []
for tid, ext, f in chosen:
    d = deps.analysis_orchestrator.analyze(tid, user)
    prec = [s for s in d.sources if s.source_kind == "precedent"]
    rel = [s for s in prec if s.relevance == "relevant"]
    res = [s for s in d.sources if s.source_kind == "resolution"]
    tr = d.triage_result or {}
    inv = d.investigation_result or {}
    results.append({
        "external_id": ext, "family": f, "status": d.status, "reason": d.status_reason,
        "evidence_situation": d.evidence_situation,
        "triage": {k: (tr.get(k) or {}).get("value") for k in ("category", "priority", "team")},
        "triage_category_matches_family": (tr.get("category") or {}).get("value") == f,
        "precedents_delivered": len(prec), "precedents_relevant": len(rel),
        "relevant_same_family": sum(1 for s in rel if s.historical_category == f),
        "delivered_same_family": sum(1 for s in prec if s.historical_category == f),
        "resolutions_delivered": len(res), "resolutions_cited": sum(1 for s in res if s.cited),
        "steps": len(inv.get("steps") or []), "causes": len(inv.get("possible_causes") or []),
        "uncertainties": len(tr.get("uncertainties") or []),
        "input_tokens": d.input_tokens, "output_tokens": d.output_tokens,
        "estimated_cost_usd": None if d.estimated_cost_usd is None else str(d.estimated_cost_usd),
        "duration_ms": d.duration_ms,
    })
    print(ext, d.status, d.evidence_situation, flush=True)
json.dump(results, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
