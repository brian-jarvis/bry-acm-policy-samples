import re,subprocess,yaml,sys
from common import R, W, HBIN
T=R+"/upgrade-curator/cluster-upgrade-pools-status.yml"
def run(conds, stage="ControlPlane", chk="true"):
    s=open(T).read()
    vals={"stage":stage,"pools":"worker","check-upgradeable":chk}
    s=re.sub(r'\{\{hub dig "data" "([\w-]+)" "" .*? hub\}\}',lambda m:vals[m.group(1)],s)
    open(W+"/ps-tpl.yml","w").write(s)
    fx={"items":[{"apiVersion":"config.openshift.io/v1","kind":"ClusterVersion","metadata":{"name":"version"},"status":{"conditions":conds}}]}
    yaml.safe_dump(fx,open(W+"/ps-fix.yml","w"))
    r=subprocess.run([HBIN,W+"/ps-tpl.yml",W+"/ps-fix.yml","2026-12-08T17:00:00Z"],capture_output=True,text=True)
    out=r.stdout+r.stderr
    return "ClusterVersion" in out, out.strip().splitlines()[-1]
C=lambda t,s:{"type":t,"status":s}
print("absent      ",run([C("Progressing","False"),C("Available","True")]))
print("True        ",run([C("Upgradeable","True")]))
print("False       ",run([C("Upgradeable","False")]))
print("False+prog  ",run([C("Upgradeable","False"),C("Progressing","True")]))
print("False chk=f ",run([C("Upgradeable","False")],chk="false"))
print("False NodeP ",run([C("Upgradeable","False")],stage="NodePools"))
