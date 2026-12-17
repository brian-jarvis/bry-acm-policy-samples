import sys
from chain import *
sc=sys.argv[1]; now=sys.argv[2] if len(sys.argv)>2 else "2026-12-01T00:00:00Z"
em,pl,prog=chain(sc,now,engine=list(ENG))
base=[i for i in fixture_items(sc) if not (i.get('kind')=='ConfigMap' and i['metadata']['name']=='cluster-upgrade-progress' and i['metadata']['namespace'] in prog)]
world=base+list(prog.values())+[p for p in pl if p["kind"]=="ConfigMap"]
for name,t in (("PLANNER-STATUS",R+"/upgrade-planner/cluster-upgrade-planner-status.yml"),("CURATOR-STATUS",R+"/upgrade-curator/cluster-upgrade-curator-status.yml")):
    out,raw=run(t,world,now)
    if out is None: print(name,"ERROR",raw[:500]); continue
    print(name)
    for k,v in sorted(objs(out).items()): print("  ",k,json.dumps(v))
