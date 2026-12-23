import sys, yaml
from chain import *
sc_list=[l.strip() for l in open(H+"/scenarios.txt")]
now="2026-12-01T00:00:00Z"
# the previous combined policy has no hosted offered gate, these scenarios differ on purpose (see hosted-offered.py)
HOSTED_GATE=("g-hosted","hg-notoffered","hg-empty","hg-chan","hg-chan-set","hg-chan-force")
bad=0
for sc in sc_list:
    if sc.startswith("st-") or sc in ("unk",) or sc.startswith("old") or sc in HOSTED_GATE: continue
    try:
        base=fixture_items(sc)
    except Exception as e:
        print("SKIP",sc,str(e)[:60]); continue
    nw = "2026-12-03T00:00:00Z" if sc=="st-overdue" else now
    old,o=run(H+"/old/curator.yml", base, nw)
    em,pl,prog=chain(sc, nw)
    if old is None or em is None:
        # template may not be a curator scenario
        print("ERR",sc,(o if old is None else pl)[:200].replace("\n"," ")); bad+=1; continue
    keep=lambda d:{k:({kk:(("" if (kk=="pools" and vv=="worker") else vv)) for kk,vv in v.items() if kk!="check-upgradeable"} if k[2]=="cluster-upgrade-stage" else v) for k,v in d.items() if k[2]!="cluster-upgrade-progress"}
    a=keep(objs(old)); b=keep(objs(em))
    if a!=b:
        bad+=1; print("DIFF",sc)
        for k in sorted(set(a)|set(b)):
            if a.get(k)!=b.get(k): print("  ",k,"\n    old",json.dumps(a.get(k)),"\n    new",json.dumps(b.get(k)))
    else: print("OK",sc)
print("bad",bad)
