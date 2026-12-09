# Diagnóstico de solo lectura (no es parte del arnés): invoca human_review.show con un informe
# filtrado a la fila kb-031, para comprobar que los datos persistidos permiten consultar la afirmación.
import contextlib, io, json
from pathlib import Path
from evals.assistant import human_review as hr
rep = json.loads(Path("/reports/evals/assistant-20261209T073944Z.json").read_text(encoding="utf-8"))
print("casos con analysis_id=1:", [c["case_id"] for c in rep["cases"] if c["analysis_id"] == 1])
print("claim_ids del juez:", [c["claim_id"] for c in rep["judge"]["claims"]])
rep["cases"] = [c for c in rep["cases"] if c["case_id"] == "kb-031"]
for cid in ("1:cause:0", "1:step:0"):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = hr.show(rep, cid)
    out = buf.getvalue()
    print(cid, "exit", code, "| líneas", len(out.splitlines()), "| evidencias", out.count("--- Evidencia citada"))
