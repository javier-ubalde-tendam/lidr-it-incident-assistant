"""Compara offline-1 y offline-2: mismos nodeid, mismo resultado y mismo mapa requisito->tests.
Ignora duraciones y marcas de tiempo. Uso: python compare_offline.py <dir1> <dir2>"""
import json, sys, xml.etree.ElementTree as ET
from pathlib import Path

def junit(d):
    out = {}
    for tc in ET.parse(Path(d) / "junit.xml").getroot().iter("testcase"):
        nid = f'{tc.get("classname")}::{tc.get("name")}'
        r = "passed"
        for c in tc:
            if c.tag in ("failure", "error"): r = "failed"; break
            if c.tag == "skipped": r = "skipped"
        out[nid] = r
    return out

def trace(d):
    t = json.loads((Path(d) / "traceability.json").read_text(encoding="utf-8"))
    return ({k: sorted((e["test"], e["outcome"]) for e in v) for k, v in t["requirements"].items()},
            sorted(t["tests_without_requirement"]))

a, b = sys.argv[1:3]
ja, jb, (ra, wa), (rb, wb) = junit(a), junit(b), trace(a), trace(b)
ok = True
def rep(label, cond, extra=""):
    global ok; ok &= cond; print(f"{'OK  ' if cond else 'DIFF'} {label} {extra}")
rep("mismos nodeid (junit)", set(ja) == set(jb), f"({len(ja)} vs {len(jb)})")
diff = {n: (ja[n], jb[n]) for n in ja.keys() & jb.keys() if ja[n] != jb[n]}
rep("mismo resultado por nodeid", not diff, str(diff) if diff else "")
rep("mismo mapa requisito->tests+resultado", ra == rb, f"({len(ra)} requisitos)")
rep("mismos tests sin requisito", wa == wb, f"({len(wa)})")
from collections import Counter
print("resultados offline-1:", dict(Counter(ja.values())), "| offline-2:", dict(Counter(jb.values())))
print("fallos:", sorted(n for n, r in ja.items() if r == "failed"), sorted(n for n, r in jb.items() if r == "failed"))
print("RESULTADO:", "IDENTICOS" if ok else "DIFERENCIAS")
sys.exit(0 if ok else 1)
