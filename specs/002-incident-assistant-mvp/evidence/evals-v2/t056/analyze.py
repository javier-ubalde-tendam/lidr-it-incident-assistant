import json,re,collections
d=json.load(open('reports/t056/dump.json',encoding='utf8'))
rep={'luna':json.load(open('specs/002-incident-assistant-mvp/evidence/evals-v2/assistant-20261209T091456Z.json',encoding='utf8')),
     'terra':json.load(open('reports/evals/assistant-20261218T195437Z.json',encoding='utf8'))}
A={}
for k in d:
    m={(c['scenario'],c['analysis_id']):c for c in rep[k]['cases']}
    A[k]={}
    for r in d[k]:
        c=m[(r['scn'],r['aid'])]; r['case']=c['case_id']; r['exp']=c['expected']; r['pred']=c['predicted']; r['errors']=c['errors']; A[k][c['case_id']]=r
cases=sorted(A['luna'])
# 1 triage abstentions
for k in A:
    ab=collections.defaultdict(list)
    for cid,r in A[k].items():
        t=r['tr'] or {}
        for f in('category','priority','team'):
            v=t.get(f)
            if v is None or (isinstance(v,dict) and v.get('value') is None): ab[f].append(cid)
    print(k,'abstentions',{f:(len(v),v) for f,v in ab.items()})
# 2 insufficient explanations
for k in A:
    n=0;f=0;ids=[]
    for cid,r in A[k].items():
        e=(r['inv'] or {}).get('insufficient_evidence_explanation')
        if e:
            n+=1
            if 'fixture_llm_authored' in e or 'sint' in e.lower(): f+=1; ids.append(cid)
    print(k,'explanations',n,'mention fixture',f)
# 3 claims & steps/causes per case type
for k in A:
    cl=collections.Counter()
    for cid,r in A[k].items():
        inv=r['inv'] or {}
        sc='kb' if cid.startswith('kb') else 'other'
        cl[sc+'_causes']+=len(inv.get('possible_causes') or []); cl[sc+'_steps']+=len(inv.get('steps') or [])
        if sc=='other' and (inv.get('possible_causes') or inv.get('steps')): cl['other_cases_with_claims']+=1
    print(k,dict(cl))
# 4 kb_cycle imported cited
for k in A:
    out=[]
    for cid,r in A[k].items():
        if not cid.startswith('kb'):continue
        cit=[c for x in (r['inv'].get('possible_causes') or [])+(r['inv'].get('steps') or []) for c in x['citations']]
        org=collections.Counter(c.get('origin') for c in cit)
        out.append((cid,dict(org)))
    print(k,[o for o in out if o[1].get('imported')])
print('=====')
for k in A:
    n=f=0
    for cid,r in A[k].items():
        inv=r['inv'] or {}
        e=inv.get('insufficient_evidence_explanation')
        if inv.get('evidence_level')!='sufficient':
            n+=1; f+= bool(e and 'fixture_llm_authored' in e)
    print(k,'non-sufficient cases',n,'with fixture mention',f)
    print(k,'levels',collections.Counter((r['inv'] or {}).get('evidence_level') for r in A[k].values()))
for k in rep:
    kc=[c for c in rep[k]['metrics']['kb_cycle']['cases']]
    print(k,'confirmed_cited',sum(c['confirmed_cited'] for c in kc),'imported_same',[c['case_id'] for c in kc if c['imported_cited_same_precedent']], 'both delivered', sum(c.get('imported_delivered',0) or 0 for c in kc))
    j=rep[k]['judge']['claims'][0]; print(list(j))
    g=collections.Counter()
    for j in rep[k]['judge']['claims']:
        kb=j['case_id'].startswith('kb') if 'case_id' in j else None
        g[(kb,j.get('claim_id','').split(':')[1] if ':' in j.get('claim_id','') else '?',j.get('verdict'))]+=1
    print(k,sorted(g.items(),key=str))
print(rep['terra']['judge']['tokens'],rep['luna']['judge']['tokens'])
# priority changes among completed
for cid in cases:
    a,b=A['luna'][cid],A['terra'][cid]
    if a['errors']!=b['errors'] : print(cid,'luna',a['pred']['priority'],a['pred']['team'],a['pred']['category'],'| terra',b['pred']['priority'],b['pred']['team'],b['pred']['category'],'| exp',a['exp']['priority'],a['exp']['team'],a['exp']['category'])
print('#####')
for k in A:
    c=collections.Counter()
    for cid,r in A[k].items():
        inv=r['inv'] or {}; e=inv.get('insufficient_evidence_explanation')
        if e: c[(inv.get('evidence_level'),r['sit'],'fixture' if 'fixture_llm_authored' in e else 'no')]+=1
    print(k,sorted(c.items(),key=str))
t=A['terra']['noidx-017']['tr']; print(json.dumps(t,ensure_ascii=False)[:900])
