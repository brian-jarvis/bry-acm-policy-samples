import sys
from chain import *

fails = 0


def check(label, cond, extra=""):
    global fails
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  " + str(extra)))
    if not cond:
        fails += 1


NOW = "2026-12-01T00:00:00Z"


def state(sc):
    em, pl, prog = chain(sc, NOW, engine=list(ENG))
    assert em is not None, pl
    return {p["metadata"]["namespace"]: p["data"] for p in pl if p["kind"] == "ConfigMap"}, prog


st, prog = state("done-sa-stale")
check("standalone: progress of an older plan, at desired, no stage ConfigMap is Done", st["m1"]["state"] == "Done", st["m1"]["state"])
check("standalone: a closed window of a done cluster does not block the next wave", st["m2"]["state"] == "Ready" and st["m2"]["go"] == "true", st["m2"])
st, prog = state("done-sa-stage")
check("standalone: a stage ConfigMap keeps the cluster not done", st["m1"]["state"] != "Done", st["m1"]["state"])
check("standalone: and the next wave stays blocked", st["m2"]["state"] == "Blocked", st["m2"]["state"])

st, prog = state("done-h-pools")
check("hosted: every NodePool at desired and no job is Done", st["h1"]["state"] == "Done" and prog["h1"]["data"]["phase"] == "Done", (st["h1"]["state"], prog["h1"]["data"]["phase"]))
st, prog = state("done-h-behind")
check("hosted: a NodePool below desired is not Done", st["h1"]["state"] != "Done" and prog["h1"]["data"]["phase"] != "Done", (st["h1"]["state"], prog["h1"]["data"]["phase"]))
st, prog = state("done-h-running")
check("hosted: a running job keeps the cluster not Done", st["h1"]["state"] != "Done" and prog["h1"]["data"]["phase"] != "Done", (st["h1"]["state"], prog["h1"]["data"]["phase"]))

st, prog = state("done-r-stale")
check("rosa: progress of an older plan that is not InProgress, everything at desired is Done", st["r1"]["state"] == "Done" and prog["r1"]["data"]["phase"] == "Done", (st["r1"]["state"], prog["r1"]["data"]["phase"]))
st, prog = state("done-r-inflight")
check("rosa: progress of an older plan that is InProgress is not Done", st["r1"]["state"] != "Done", st["r1"]["state"])
st, prog = state("done-r-behind")
check("rosa: a pool below desired is not Done", st["r1"]["state"] != "Done", st["r1"]["state"])
st, prog = state("h-eus-failed-at-target")
check("hosted: a failed ControlPlane job at the desired version (same version) is not Failed", prog["h1"]["data"]["phase"] != "Failed" and prog["h1"]["data"]["failed"] == "false", prog["h1"]["data"])
st, prog = state("h-eus-failed-hop1-at-target")
check("hosted: a failed hop 1 job at the intermediate version is not Failed", prog["h1"]["data"]["phase"] != "Failed" and prog["h1"]["data"]["failed"] == "false", prog["h1"]["data"])
st, prog = state("h-eus-failed-before-target")
check("hosted: a failed ControlPlane job before the target is still Failed", prog["h1"]["data"]["phase"] == "Failed" and prog["h1"]["data"]["failed"] == "true", prog["h1"]["data"])
sys.exit(1 if fails else 0)
