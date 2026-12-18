"""Cobertura de 002: FR, SC y escenarios US con >=1 test `req` en `passed` (offline-1 + provider + frontend).
Los IDs se leen de las definiciones de spec.md. skipped/not_run/failed no acreditan."""
import json, re, collections
S = "specs/002-incident-assistant-mvp/"; F = S + "evidence/final/"
spec = open(S + "spec.md", encoding="utf-8").read()
fr = re.findall(r"^- \*\*(FR-\d{3}[a-z]?)\*\*", spec, re.M)
sc = re.findall(r"^- \*\*(SC-\d{3})\*\*", spec, re.M)
us = []
for m in re.finditer(r"^### User Story (\d) .*?(?=^### User Story|^## )", spec, re.M | re.S):
    block = m.group(0).split("**Acceptance Scenarios**:")[-1]
    n = len(re.findall(r"^\d+\. \*\*Given", block, re.M))
    us += [f"US{m.group(1)}-AS{i}" for i in range(1, n + 1)]
UNPREFIXED_002_FILES = ("tests.acceptance.test_us4_hitl", "tests/acceptance/test_us4_hitl")
req = collections.defaultdict(list)
def load(path, label):
    for k, v in json.load(open(F + path, encoding="utf-8"))["requirements"].items():
        for e in v: req[k.removeprefix("002:")].append((label, e["outcome"]))
load("offline-1/traceability.json", "offline"); load("provider/traceability.json", "provider")
load("frontend/traceability-frontend.json", "frontend")
# Los tags sin prefijo "002:" pertenecen a 001; solo se cuentan los "002:".
raw = {}
for path, label in (("offline-1/traceability.json","offline"),("provider/traceability.json","provider"),("frontend/traceability-frontend.json","frontend")):
    for k, v in json.load(open(F + path, encoding="utf-8"))["requirements"].items():
        if k.startswith("002:"):
            for e in v: raw.setdefault(k[4:], []).append((label, e["outcome"]))
        elif re.fullmatch(r"(US\d-AS\d+|SC-\d{3})", k):
            # Etiqueta sin prefijo: ambigua con 001. Solo se acepta en el fichero de 002 que la usa.
            for e in v:
                if e["test"].startswith(UNPREFIXED_002_FILES):
                    raw.setdefault(k, []).append((label, e["outcome"]))
def row(i):
    r = raw.get(i, [])
    p = [x for x in r if x[1] == "passed"]
    by = collections.Counter(l for l, _ in p)
    other = collections.Counter(o for _, o in r if o != "passed")
    return i, len(p), dict(by), dict(other)
out = []; gaps = []
for title, ids in (("FR", fr), ("SC", sc), ("SC-012 (subapartado a, informativo)", ["SC-012a"]), ("Escenarios US", us)):
    out.append(f"\n### {title} ({len(ids)})\n\n| ID | tests passed | por suite | no acreditan |\n|---|---|---|---|")
    for i in ids:
        i, n, by, other = row(i)
        out.append(f"| {i} | {n} | {by or '—'} | {other or '—'} |")
        if n == 0 and title != "SC-012 (subapartado a, informativo)": gaps.append(i)
out.append(f"\n**Sin test `req` en passed ({len(gaps)}):** {', '.join(gaps) or 'ninguno'}")
open(F + "coverage-table.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print(len(fr), len(sc), len(us)); print("gaps:", gaps)
