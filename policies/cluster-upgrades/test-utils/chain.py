import sys, subprocess, yaml, re, os, json
from common import H, R, W, HBIN
PLAN=R+"/upgrade-planner/cluster-upgrade-plan.yml"
ENG={"curator":R+"/upgrade-curator/cluster-curator.yml","rosa-hcp":R+"/upgrade-rosa-hcp/cluster-upgrade-rosa-hcp.yml"}
def gen(sc):
    return yaml.safe_load(subprocess.run(["python3",H+"/gen.py",sc],capture_output=True,text=True,check=True).stdout)
def run(tpl, items, now):
    fx=W+"/_chain.yml"
    yaml.safe_dump({"items":items} if isinstance(items,list) else items, open(fx,"w"))
    p=subprocess.run([HBIN,tpl,fx,now],capture_output=True,text=True)
    out=p.stdout
    if "output yaml OK" not in out:
        return None, out+p.stderr
    return (yaml.safe_load(out) or []), out
def fixture_items(sc):
    d=gen(sc)
    return d["items"] if isinstance(d,dict) and "items" in d else d
def objs(lst):
    r={}
    for o in lst or []:
        d=o["objectDefinition"]; md=d["metadata"]
        r[(d["kind"],md.get("namespace",""),md["name"],o["complianceType"])]=d.get("spec",d.get("data",{"ann":md.get("annotations"),"lbl":md.get("labels")}))
    return r
def chain(sc, now, engine="curator", iters=3):
    base=[i for i in fixture_items(sc)]
    items=list(base)
    prog={}
    emitted=None
    for n in range(iters):
        world=[i for i in base if not (i.get('kind')=='ConfigMap' and i['metadata']['name']=='cluster-upgrade-progress' and i['metadata']['namespace'] in prog)]+list(prog.values())
        plans,out=run(PLAN, world, now)
        if plans is None: return None, out, None
        pl=[o["objectDefinition"] for o in plans if o["complianceType"]=="mustonlyhave"]
        pid={p["metadata"]["namespace"]:p["data"]["planId"] for p in pl if p["kind"]=="ConfigMap"}
        for w in world:
            if w.get("kind")=="ConfigMap" and w["metadata"]["name"]=="cluster-upgrade-progress" and w.get("data",{}).get("observedPlan")=="PLANID":
                w["data"]["observedPlan"]=pid.get(w["metadata"]["namespace"],"none")
        world2=world+[p for p in pl if p["kind"]=="ConfigMap"]
        em=[]
        for eng in ([engine] if isinstance(engine,str) else engine):
            e1,out=run(ENG[eng], world2, now)
            if e1 is None: return None, out, None
            em+=e1
        newprog={}
        for o in em:
            d=o["objectDefinition"]
            if d["kind"]=="ConfigMap" and d["metadata"]["name"]=="cluster-upgrade-progress":
                newprog[d["metadata"]["namespace"]]=d
        emitted=em
        if newprog==prog: break
        prog=newprog
    return emitted, pl, prog
if __name__=="__main__":
    sc=sys.argv[1]; now=sys.argv[2] if len(sys.argv)>2 else "2026-12-01T00:00:00Z"
    em,pl,prog=chain(sc,now,engine=list(ENG))
    if em is None: print("ERROR",pl); sys.exit(1)
    for p in pl:
        if p["kind"]=="ConfigMap": print("PLAN",p["metadata"]["namespace"],p["data"]["state"],p["data"]["go"],p["data"]["reason"])
    for k,v in sorted(objs(em).items()):
        if k[2]=="cluster-upgrade-progress": print("PROG",k[1],v["phase"],v["stage"],v["observedPlan"], v.get("message","")[:230], "ws="+str(v.get("waitSince","")), "wt="+str(v.get("waitTarget","")), "os="+str(v.get("offerSince","")), "ot="+str(v.get("offerTarget",""))); continue
        print("EMIT",k,json.dumps(v))
