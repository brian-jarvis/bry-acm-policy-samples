import subprocess,yaml,re
from common import R, W, HBIN
D=R+"/upgrade-curator/"
def mcp(n,paused=False): return {"apiVersion":"machineconfiguration.openshift.io/v1","kind":"MachineConfigPool","metadata":{"name":n},"spec":{"paused":paused}}
def run(tpl,stage,pools):
    s=open(D+tpl).read()
    vals={"stage":stage,"pools":pools,"channel":"","check-upgradeable":""}
    s=re.sub(r'\{\{hub dig "data" "([\w-]+)" "" .*? hub\}\}',lambda m:vals[m.group(1)],s)
    open(W+"/pt-tpl.yml","w").write(s)
    yaml.safe_dump({"items":[mcp("master"),mcp("worker"),mcp("infra"),mcp("gpu")]},open(W+"/pt-fix.yml","w"))
    r=subprocess.run([HBIN,W+"/pt-tpl.yml",W+"/pt-fix.yml","2026-12-08T17:00:00Z"],capture_output=True,text=True)
    out=r.stdout+r.stderr
    names=re.findall(r"name: [\'\"]?(\w+)[\'\"]?\n\s+spec:\n\s+paused: (\w+)",out)
    allnames=re.findall(r"kind: MachineConfigPool\n\s+metadata:\n\s+name: [\'\"]?(\w+)[\'\"]?",out)
    return names,allnames,out.strip().splitlines()[-1]
import sys
T=[("ControlPlane","",[("worker","true"),("infra","true"),("gpu","true")]),("NodePools","",[("worker","false"),("infra","false"),("gpu","false")]),
   ("ControlPlane","worker,fake",[("worker","true")]),("ControlPlane","worker, infra",[("worker","true"),("infra","true")]),("done","",[("worker","false"),("infra","false"),("gpu","false")])]
bad=0
for tpl in ("cluster-upgrade-pools.yml","cluster-upgrade-pools-status.yml"):
    for (st,p,want) in T:
        names,allnames,last=run(tpl,st,p)
        print(tpl[-16:],st,repr(p),(names,allnames,last))
        # the status policy only expects paused pools for the released stage
        want_names = want if tpl=="cluster-upgrade-pools.yml" or st=="NodePools" else []
        if last!="# output yaml OK" or names!=want_names:
            bad+=1; print("FAIL",tpl,st,repr(p),"expected",want_names)

# The released stage expects the rollout to be finished: newest rendered MachineConfig, processed spec, every machine updated and ready
def mcpf(n,gen,cnt,cfg):
    return {"apiVersion":"machineconfiguration.openshift.io/v1","kind":"MachineConfigPool","metadata":{"name":n,"generation":gen},
            "spec":{"paused":False,"configuration":{"name":cfg}},"status":{"machineCount":cnt,"observedGeneration":gen-1,"configuration":{"name":cfg}}}
def mcf(n,ts): return {"apiVersion":"machineconfiguration.openshift.io/v1","kind":"MachineConfig","metadata":{"name":n,"creationTimestamp":ts}}
def rollout(pools,items):
    s=open(D+"cluster-upgrade-pools-status.yml").read()
    vals={"stage":"NodePools","pools":pools,"channel":"","check-upgradeable":""}
    s=re.sub(r'\{\{hub dig "data" "([\w-]+)" "" .*? hub\}\}',lambda m:vals[m.group(1)],s)
    open(W+"/pt-tpl.yml","w").write(s)
    yaml.safe_dump({"items":items},open(W+"/pt-fix.yml","w"))
    r=subprocess.run([HBIN,W+"/pt-tpl.yml",W+"/pt-fix.yml","2026-12-08T17:00:00Z"],capture_output=True,text=True)
    out=r.stdout+r.stderr
    return out,yaml.safe_load(out.split("# output")[0].replace("---",""))
old,new_,decoy="a"*32,"b"*32,"c"*32
items=[mcpf("worker",8,4,"rendered-worker-"+new_),mcpf("infra",3,3,"rendered-infra-"+new_),
       mcf("rendered-worker-"+old,"2026-12-17T22:04:12Z"),mcf("rendered-worker-"+new_,"2026-12-18T18:32:09Z"),
       mcf("rendered-worker-gpu-"+decoy,"2026-12-19T00:00:00Z"),mcf("rendered-worker-"+"d"*31,"2026-12-19T00:00:00Z"),
       mcf("rendered-infra-"+new_,"2026-12-18T18:32:08Z"),mcf("99-worker-x","2026-12-19T00:00:00Z")]
out,tpls=rollout("worker,infra",items)
exp={}
for t in tpls or []:
    d=t["objectDefinition"]
    if "observedGeneration" in d.get("status",{}): exp[d["metadata"]["name"]]=d
def check(name,gen,cnt):
    d=exp.get(name)
    return d is not None and d["spec"]=={"paused":False,"configuration":{"name":"rendered-%s-%s"%(name,new_)}} and \
        {k:v for k,v in d["status"].items() if k!="conditions"}=={"configuration":{"name":"rendered-%s-%s"%(name,new_)},"observedGeneration":gen,
        "machineCount":cnt,"updatedMachineCount":cnt,"readyMachineCount":cnt,"unavailableMachineCount":0} and \
        [(c["type"],c["status"]) for c in d["status"]["conditions"]]==[("Updated","True"),("Updating","False")]
if not (out.strip().endswith("# output yaml OK") and check("worker",8,4) and check("infra",3,3)):
    bad+=1; print("FAIL rollout expectations\n"+out)
else: print("rollout expectations: newest rendered MachineConfig, generation and machine counts ok")
print("poolt:","FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
