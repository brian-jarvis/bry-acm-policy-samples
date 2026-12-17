import sys, copy, datetime
from genlib import *
from chain import run, PLAN, ENG
from common import R

STATUS = R + "/upgrade-planner/cluster-upgrade-planner-status.yml"
fails = 0


def check(label, cond, extra=""):
    global fails
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  " + str(extra)))
    if not cond:
        fails += 1


def at(sec):
    return (datetime.datetime(2026, 12, 1) + datetime.timedelta(seconds=int(sec))).strftime("%Y-%m-%dT%H:%M:%SZ")


def key(o):
    md = o["metadata"]
    return (o["kind"], md.get("namespace", ""), md["name"])


def progress(ns, engine, **extra):
    d = {"engine": engine, "observedPlan": "old", "phase": "InProgress", "stage": "ControlPlane", "since": at(0)}
    d.update(extra)
    return {"apiVersion": "v1", "kind": "ConfigMap",
            "metadata": {"name": "cluster-upgrade-progress", "namespace": ns,
                         "labels": {P + "kind": "progress", P + "managed-by": "cluster-upgrade"}},
            "data": d}


def merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            merge(a[k], v)
        else:
            a[k] = v


def step(world, now, engines=("curator", "rosa-hcp")):
    cur = list(world.values())
    emitted = []
    for e in engines:
        out, raw = run(ENG[e], cur, now)
        assert out is not None, raw
        emitted += out
    new = dict(world)
    for o in emitted:
        d = copy.deepcopy(o["objectDefinition"])
        k = key(d)
        if d["kind"] not in ("ConfigMap", "ClusterCurator"):
            continue
        if o["complianceType"] == "mustnothave":
            new.pop(k, None)
        elif o["complianceType"] == "mustonlyhave" or k not in new:
            new[k] = d
        else:
            merge(new[k], d)
    return new, emitted


def alerts(world, now):
    out, raw = run(STATUS, list(world.values()), now)
    assert out is not None, raw
    return [o["objectDefinition"]["metadata"]["namespace"] for o in out
            if o["objectDefinition"].get("kind") == "ConfigMap" and "orphaned" in o["objectDefinition"].get("data", {})]


def mk(items):
    return {key(i): i for i in items}


def g(world, kind, ns, name):
    return world.get((kind, ns, name))


PROG = ("ConfigMap", "c1", "cluster-upgrade-progress")
STAGE = ("ConfigMap", "c1", "cluster-upgrade-stage")


def standalone_orphan(stage, job=None):
    items = [cm("c1", stage, "4.22.2", at(0)), progress("c1", "curator"), pol("c1")]
    items += [cc("c1", "c1", "", "4.22.2", cond="run" if job else "fin", job=job)]
    return mk(items)


# opted out in the ControlPlane stage, no job: marker first, nothing else during the grace
w = standalone_orphan("ControlPlane")
w, em = step(w, at(100))
check("orphan ControlPlane: marker written", g(w, *PROG)["data"].get("orphaned") == "true" and g(w, *PROG)["data"]["orphanSince"] == at(100), g(w, *PROG))
check("orphan ControlPlane: stage untouched in grace", g(w, *STAGE)["data"]["stage"] == "ControlPlane")
w, em = step(w, at(100 + 599))
check("orphan ControlPlane: clock kept", g(w, *PROG)["data"]["orphanSince"] == at(100))
check("orphan ControlPlane: stage untouched at 599 s", g(w, *STAGE)["data"]["stage"] == "ControlPlane")
w, em = step(w, at(100 + 600))
st = g(w, *STAGE)["data"]
check("orphan ControlPlane: released after the grace", st["stage"] == "NodePools" and st["check-upgradeable"] == "false" and st["desired"] == "4.22.2" and st["pools"] == "worker", st)
check("orphan ControlPlane: progress kept while releasing", g(w, *PROG) is not None)
w, em = step(w, at(100 + 660))
check("orphan ControlPlane: progress removed once NodePools is published", g(w, *PROG) is None)
check("orphan ControlPlane: stage kept for the pools policy", g(w, *STAGE)["data"]["stage"] == "NodePools")
w, em = step(w, at(100 + 700))
check("orphan ControlPlane: no marker is recreated", g(w, *PROG) is None, g(w, *PROG))
rel = 100 + 600
w, em = step(w, at(rel + 86399))
check("orphan ControlPlane: stage kept before a day", g(w, *STAGE) is not None)
w, em = step(w, at(rel + 86400))
check("orphan ControlPlane: stage removed after a day", g(w, *STAGE) is None)

# job still running: no release, alert after an hour
w = standalone_orphan("ControlPlane", job="j1")
w, em = step(w, at(0))
w, em = step(w, at(700))
check("orphan with a running job: stage not released", g(w, *STAGE)["data"]["stage"] == "ControlPlane")
check("orphan with a running job: message", "job ends" in g(w, *PROG)["data"]["message"], g(w, *PROG)["data"]["message"])
check("orphan with a running job: no alert before an hour", "c1" not in alerts(w, at(3599)))
check("orphan with a running job: alert after an hour", "c1" in alerts(w, at(3600)), alerts(w, at(3600)))
w = mk([i for k, i in w.items() if k[0] != "ClusterCurator"] + [cc("c1", "c1", "", "4.22.2", cond="fin")])
w, em = step(w, at(3700))
check("orphan after the job ended: released", g(w, *STAGE)["data"]["stage"] == "NodePools")

# stage done: nothing to release, progress removed after the grace, stage after a day
w = standalone_orphan("done")
w, em = step(w, at(0))
check("orphan done: marker written", g(w, *PROG)["data"].get("orphaned") == "true")
w, em = step(w, at(600))
check("orphan done: progress removed after the grace", g(w, *PROG) is None)
check("orphan done: stage untouched", g(w, *STAGE)["data"]["stage"] == "done")

# stage Channel: nothing to release
w = standalone_orphan("Channel")
w, em = step(w, at(0))
w, em = step(w, at(600))
check("orphan Channel: not touched to NodePools", g(w, *STAGE)["data"]["stage"] == "Channel" and g(w, *PROG) is None)

# stage ConfigMap with no progress ConfigMap at all, ControlPlane: the marker is created
w = mk([cm("c1", "ControlPlane", "4.22.2", at(0)), pol("c1")])
w, em = step(w, at(0))
check("orphan stage only: marker created", g(w, *PROG) and g(w, *PROG)["data"]["orphanSince"] == at(0), g(w, *PROG))
w, em = step(w, at(600))
check("orphan stage only: released", g(w, *STAGE)["data"]["stage"] == "NodePools")

# the plan comes back inside the grace: the engine rewrites the progress and the marker is gone
ann = A(**{"desired-version": "4.22.2", "channel": "stable-4.22"})
items = mc("c1", "4.21.9", ann, channel="stable-4.22", upd=["4.22.2"]) + [cm("c1", "ControlPlane", "4.22.2", at(0)), progress("c1", "curator"), pol("c1"), cc("c1", "c1", "", "4.22.2", cond="run", job="j1")]
w = mk(items)
w, em = step(w, "2026-12-01T00:00:10Z")
check("plan returns: marker written", g(w, *PROG)["data"].get("orphaned") == "true")
plans, raw = run(PLAN, list(w.values()), "2026-12-01T00:05:00Z")
pl = [o["objectDefinition"] for o in plans if o["complianceType"] == "mustonlyhave" and o["objectDefinition"]["kind"] == "ConfigMap"]
for p in pl:
    w[key(p)] = p
w, em = step(w, "2026-12-01T00:05:00Z")
check("plan returns: marker cleared", "orphaned" not in g(w, *PROG)["data"] and g(w, *PROG)["data"]["observedPlan"], g(w, *PROG)["data"])
w, em = step(w, "2026-12-01T00:30:00Z")
check("plan returns: stage untouched", g(w, *STAGE)["data"]["stage"] == "ControlPlane")

# hosted: progress removed after the grace, the ClusterCurator stays
w = mk(hosted("h1") + [progress("h1", "curator", stage="NodePools"), cc("h1", "clusters", "NodePools", "4.22.2", cond="fin")])
w, em = step(w, at(0))
hp = ("ConfigMap", "h1", "cluster-upgrade-progress")
check("hosted orphan: marker written", g(w, *hp)["data"].get("orphaned") == "true")
w, em = step(w, at(599))
check("hosted orphan: kept in the grace", g(w, *hp) is not None)
w, em = step(w, at(600))
check("hosted orphan: progress removed", g(w, *hp) is None)
check("hosted orphan: ClusterCurator stays", g(w, "ClusterCurator", "clusters", "h1") is not None)

# rosa: progress removed after the grace
w = mk([progress("r1", "rosa-hcp", stage="Pools")])
rp = ("ConfigMap", "r1", "cluster-upgrade-progress")
w, em = step(w, at(0))
check("rosa orphan: marker written", g(w, *rp)["data"].get("orphaned") == "true" and g(w, *rp)["data"]["engine"] == "rosa-hcp")
w, em = step(w, at(599))
check("rosa orphan: kept in the grace", g(w, *rp) is not None)
check("rosa orphan: alert after an hour", "r1" in alerts(w, at(3600)))
w, em = step(w, at(600))
check("rosa orphan: progress removed", g(w, *rp) is None)

# a cluster that still has a plan is never an orphan
ann = A(**{"desired-version": "4.22.2", "channel": "stable-4.22"})
items = mc("c1", "4.22.2", ann, channel="stable-4.22", upd=[]) + [cm("c1", "done", "4.22.2", at(0)), pol("c1")]
plans, raw = run(PLAN, items, at(10))
pl = [o["objectDefinition"] for o in plans if o["complianceType"] == "mustonlyhave" and o["objectDefinition"]["kind"] == "ConfigMap"]
w = mk(items + pl)
w, em = step(w, at(20))
w, em = step(w, at(5000))
check("with a plan: no marker, stage kept", "orphaned" not in g(w, *PROG)["data"] and g(w, *STAGE) is not None, g(w, *PROG))

print("bad %d" % fails)
sys.exit(1 if fails else 0)
