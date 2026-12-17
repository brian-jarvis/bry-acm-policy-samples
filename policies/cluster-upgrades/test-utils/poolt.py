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
    names=re.findall(r"name: '?(\w+)'?\n\s+spec:\n\s+paused: (\w+)",out)
    allnames=re.findall(r"kind: MachineConfigPool\n\s+metadata:\n\s+name: '?(\w+)'?",out)
    return names,allnames,out.strip().splitlines()[-1]
for tpl in ("cluster-upgrade-pools.yml","cluster-upgrade-pools-status.yml"):
    for st,p in (("ControlPlane",""),("NodePools",""),("ControlPlane","worker,fake"),("ControlPlane","worker, infra"),("done","")):
        print(tpl[-16:],st,repr(p),run(tpl,st,p))
