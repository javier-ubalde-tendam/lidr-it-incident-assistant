import json, collections
E='specs/002-incident-assistant-mvp/evidence/evals-v2/'
b=json.load(open(E+'assistant-20261209T091456Z.json',encoding='utf-8'))
r=json.load(open('reports/evals/assistant-20261218T202703Z.json',encoding='utf-8'))
rv=json.load(open(E+'human-review-18ec36f5ded749e8b657430e2ebcf541.json',encoding='utf-8'))
def key(c):
    a,el,i=c['claim_id'].split(':'); return (c['case_id'],el,int(i))
B={key(c):c['verdict'] for c in b['judge']['claims']}
R={key(c):c['verdict'] for c in r['judge']['claims']}
def rate(d,f=lambda k:True):
    ks=[k for k in d if f(k)]; s=sum(d[k]=='supported' for k in ks); return f"{s}/{len(ks)}"
kb=lambda k:k[0].startswith('kb-')
print('kb_cycle base',rate(B,kb),'run',rate(R,kb)); print('resto base',rate(B,lambda k:not kb(k)),'run',rate(R,lambda k:not kb(k)))
for el in('cause','step'): print(el,'base',rate(B,lambda k:k[1]==el),'run',rate(R,lambda k:k[1]==el))
common=set(B)&set(R); print('comunes',len(common),'solo base',len(set(B)-set(R)),'solo run',len(set(R)-set(B)))
ch=collections.Counter((B[k],R[k]) for k in common); print(dict(ch))
print('cambian en comunes:',[k for k in common if B[k]!=R[k]][:40])
# T054
disc=[c for c in rv['claims'] if c['human_verdict'] and B.get(key(c))!=c['human_verdict']]
print('discrepancias T054',len(disc))
for c in disc:
    k=key(c); print(k,'juez_base',B[k],'humano',c['human_verdict'],'juez_nuevo',R.get(k,'(sin afirmación equivalente)'))
rev=[c for c in rv['claims'] if c['human_verdict']]
print('30 revisadas: presentes en nueva',sum(key(c) in R for c in rev),'humano coincide con nuevo juez',sum(R.get(key(c))==c['human_verdict'] for c in rev if key(c) in R))
# otras métricas
for n in('judge',):print(r[n]['tokens'],b[n]['tokens'])
cb={c['case_id']:c for c in b['cases']};cr={c['case_id']:c for c in r['cases']}
print('casos con cambios agentes:')
for cid in sorted(cb):
    d={f:(cb[cid]['predicted'].get(f),cr[cid]['predicted'].get(f)) for f in set(cb[cid]['predicted'])|set(cr[cid]['predicted']) if cb[cid]['predicted'].get(f)!=cr[cid]['predicted'].get(f)}
    if d or cb[cid].get('errors')!=cr[cid].get('errors'): print(cid,d,cb[cid].get('errors'),cr[cid].get('errors'))
