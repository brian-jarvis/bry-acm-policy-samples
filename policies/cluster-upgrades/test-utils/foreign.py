import sys
from chain import *

fails = 0


def check(label, cond, extra=""):
    global fails
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  " + str(extra)))
    if not cond:
        fails += 1


NOW = "2026-12-01T00:00:00Z"


def run_sc(sc, now=NOW):
    em, pl, prog = chain(sc, now, engine=list(ENG))
    assert em is not None, pl
    base = [i for i in fixture_items(sc) if not (i.get("kind") == "ConfigMap" and i["metadata"]["name"] == "cluster-upgrade-progress" and i["metadata"]["namespace"] in prog)]
    world = base + list(prog.values()) + [p for p in pl if p["kind"] == "ConfigMap"]
    out, raw = run(R + "/upgrade-curator/cluster-upgrade-curator-status.yml", world, now)
    assert out is not None, raw
    return objs(em), objs(out), prog


def kinds(o, kind):
    return [k for k in o if k[0] == kind]


for sc, ns in (("foreign-install", "m1"), ("foreign-other-keys", "m1"), ("foreign-running", "m1"), ("foreign-hosted", "h1")):
    eng, st, prog = run_sc(sc)
    msg = prog[ns]["data"]["message"]
    check(sc + ": no ClusterCurator emitted", not kinds(eng, "ClusterCurator"), kinds(eng, "ClusterCurator"))
    check(sc + ": no stage ConfigMap emitted", not [k for k in eng if k[2] == "cluster-upgrade-stage"])
    check(sc + ": progress Idle with message", prog[ns]["data"]["phase"] == "Idle" and "not created by cluster-upgrade" in msg, (prog[ns]["data"]["phase"], msg))
    cur = kinds(st, "ClusterCurator")
    check(sc + ": status expects the managed-by label (musthave, never mustnothave)", len(cur) == 1 and cur[0][3] == "musthave" and st[cur[0]]["lbl"] == {"cluster-upgrade.bry-tam.io/managed-by": "cluster-upgrade"}, cur)

for sc, ns in (("foreign-empty", "m1"), ("foreign-upgrade-only", "m1"), ("foreign-ours-install", "m1"), ("foreign-hosted-empty", "h1")):
    eng, st, prog = run_sc(sc)
    check(sc + ": adopted, no foreign message", "not created by cluster-upgrade" not in prog[ns]["data"]["message"], prog[ns]["data"]["message"])
    check(sc + ": status reports no curator", not kinds(st, "ClusterCurator"), kinds(st, "ClusterCurator"))
    check(sc + ": engine continues (curator or stage published)", bool(kinds(eng, "ClusterCurator")) or any(k[2] == "cluster-upgrade-stage" for k in eng))

eng, st, prog = run_sc("foreign-install")
check("foreign curator is never deleted", not [k for k in eng if k[0] == "ClusterCurator" and k[3] == "mustnothave"])
sys.exit(1 if fails else 0)
