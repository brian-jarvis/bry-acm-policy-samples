import yaml,subprocess,sys,re
from genlib import *
from common import R, W, HBIN
D=R+"/upgrade-curator/"
def plan(name, state="Ready", go="true", desired="4.22.22", **kw):
    data={"engine":"curator","state":state,"go":go,"desired":desired,"planId":"p1"}
    data.update(kw)
    return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-plan","namespace":name,"labels":{P+"kind":"plan"}},"data":data}
def run(tpl, items):
    yaml.safe_dump({"items":items},open(W+"/st-fix.yml","w"))
    r=subprocess.run([HBIN,D+tpl,W+"/st-fix.yml","2026-12-08T17:00:00Z"],capture_output=True,text=True)
    return r.stdout+r.stderr
def info(name,cur="4.22.21"):
    return {"apiVersion":"internal.open-cluster-management.io/v1beta1","kind":"ManagedClusterInfo","metadata":{"name":name,"namespace":name},"status":{"distributionInfo":{"ocp":{"version":cur,"availableUpdates":["4.22.22"],"channel":"stable-4.22"}}}}
for label,cuopts in [("stale ControlPlane, not ours",dict(utype="ControlPlane",ours=False,cond="fin")),
                     ("stale, ours, running",dict(utype="ControlPlane",ours=True,cond="run")),
                     ("no upgradeType",dict(utype="",ours=False,cond="fin")),
                     ]:
    items=[plan("f1"),info("f1"),cc("f1","f1",cuopts["utype"],"4.22.20",ours=cuopts["ours"],cond=cuopts["cond"])]
    print("=====",label)
    for t in ["cluster-curator.yml","cluster-upgrade-curator-status.yml"]:
        o=run(t,items)
        print("--",t)
        print("\n".join(l for l in o.splitlines() if re.search(r"message|ClusterCurator|upgradeType|mustnothave|musthave|OUTPUT|error|stage:|phase|OK",l)))
print("===== minor two-stage, stale")
items=[plan("f1",desired="4.22.2"),info("f1","4.21.9"),cc("f1","f1","ControlPlane","4.21.8",ours=False,cond="fin")]
o=run("cluster-curator.yml",items)
print("\n".join(l for l in o.splitlines() if re.search(r"name: cluster-upgrade|stage:|phase|kind:|message|complianceType",l)))
print("===== done at target, stale")
items=[plan("f1",desired="4.22.22"),info("f1","4.22.22"),cc("f1","f1","ControlPlane","4.22.22",ours=True,cond="fin")]
o=run("cluster-curator.yml",items)
print("\n".join(l for l in o.splitlines() if re.search(r"stage:|phase|kind:|message|complianceType",l)))
