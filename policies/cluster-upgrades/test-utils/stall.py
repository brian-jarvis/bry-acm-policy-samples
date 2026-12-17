import sys, json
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


def tick(items, now, prog):
    world = [i for i in items if not (i.get("kind") == "ConfigMap" and i["metadata"]["name"] == "cluster-upgrade-progress")] + list(prog.values())
    plans, out = run(PLAN, world, now)
    assert plans is not None, out
    pl = [o["objectDefinition"] for o in plans if o["complianceType"] == "mustonlyhave" and o["objectDefinition"]["kind"] == "ConfigMap"]
    world2 = world + pl
    emitted = []
    for eng in ENG:
        e, out = run(ENG[eng], world2, now)
        assert e is not None, out
        emitted += e
    newprog = {}
    for o in emitted:
        d = o["objectDefinition"]
        if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "cluster-upgrade-progress":
            newprog[d["metadata"]["namespace"]] = d
    world3 = [i for i in world2 if not (i.get("kind") == "ConfigMap" and i["metadata"]["name"] == "cluster-upgrade-progress")] + list(newprog.values())
    st, out = run(STATUS, world3, now)
    assert st is not None, out
    alerts = [o["objectDefinition"]["metadata"]["namespace"] for o in st
              if o["objectDefinition"].get("kind") == "ConfigMap" and "stalled" in o["objectDefinition"].get("data", {})]
    state = {p["metadata"]["namespace"]: p["data"] for p in pl}
    return newprog, alerts, state, emitted


def seed(*nss):
    return {ns: {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "cluster-upgrade-progress", "namespace": ns},
                 "data": {"engine": "x", "observedPlan": "old", "phase": "InProgress", "stage": "", "since": "2026-11-30T00:00:00Z"}} for ns in nss}


def at(sec):
    return "2026-12-01T00:%02d:%02dZ" % (sec // 60, sec % 60)


def standalone(extra, now_late=None):
    ann = A(**{"desired-version": "4.22.2", "channel": "stable-4.22"})
    ann.update(extra)
    return (mc("c1", "4.22.2", ann, channel="stable-4.22", upd=[])
            + [cm("c1", "ControlPlane", "4.22.2", "2026-11-30T23:00:00Z"), cc("c1", "c1", "", "4.22.2", cond="fin"), pol("c1")])


def timing(label, items, ns, state_expect, now0=0, late=None):
    prog = seed(ns)
    p, al, st, em = tick(items, at(now0), prog)
    check(label + ": stalled true", p[ns]["data"]["stalled"] == "true", p[ns]["data"])
    check(label + ": state " + state_expect, st[ns]["state"] == state_expect, st[ns]["state"])
    check(label + ": stalledSince set", p[ns]["data"]["stalledSince"] == at(now0), p[ns]["data"]["stalledSince"])
    check(label + ": message names plan state", state_expect in p[ns]["data"]["message"], p[ns]["data"]["message"])
    check(label + ": no alert at 0 s", ns not in al)
    prog = p
    p, al, st, em = tick(items, at(now0 + 299), prog)
    check(label + ": no alert at 299 s", ns not in al)
    check(label + ": stalledSince kept", p[ns]["data"]["stalledSince"] == at(now0), p[ns]["data"]["stalledSince"])
    p, al, st, em = tick(items, at(now0 + 300), p)
    check(label + ": alert at 300 s", ns in al, al)
    return p


# standalone, plan held
timing("standalone held", standalone({"hold": "true"}), "c1", "Held")
# standalone, window closed
items = standalone({})
prog = seed("c1")
p, al, st, em = tick(items, "2026-12-02T01:00:00Z", prog)
check("standalone window closed: stalled", p["c1"]["data"]["stalled"] == "true", p["c1"]["data"])
check("standalone window closed: state", st["c1"]["state"] == "WaitingWindow")
p, al, st, em = tick(items, "2026-12-02T01:05:00Z", p)
check("standalone window closed: alert after grace", "c1" in al, al)
# the stage ConfigMap is never published by a stalled plan that does not say go
check("standalone window closed: no NodePools stage published", not [o for o in em if o["objectDefinition"]["metadata"]["name"] == "cluster-upgrade-stage"])

# standalone, plan Ready: the stage is published, stall is transient and clears when the stage is NodePools
items = standalone({})
p, al, st, em = tick(items, at(0), seed("c1"))
stage = [o["objectDefinition"] for o in em if o["objectDefinition"]["metadata"]["name"] == "cluster-upgrade-stage"]
check("standalone ready: NodePools published", stage and stage[0]["data"]["stage"] == "NodePools", stage)
items = [i for i in items if i["metadata"]["name"] != "cluster-upgrade-stage"] + [cm("c1", "NodePools", "4.22.2", at(0))]
p, al, st, em = tick(items, at(10), p)
check("standalone ready: stalled cleared once NodePools is published", p["c1"]["data"]["stalled"] == "false" and p["c1"]["data"]["stalledSince"] == "", p["c1"]["data"])

# a running ControlPlane stage is never stalled, even when the plan is held
ann = A(**{"desired-version": "4.22.2", "channel": "stable-4.22", "hold": "true"})
items = (mc("c2", "4.21.9", ann, channel="stable-4.22", upd=["4.22.2"])
         + [cm("c2", "ControlPlane", "4.22.2", "2026-11-30T23:00:00Z"), cc("c2", "c2", "", "4.22.2", cond="run", job="j1"), pol("c2")])
p, al, st, em = tick(items, at(0), seed("c2"))
check("standalone running ControlPlane with hold: not stalled", p["c2"]["data"]["stalled"] == "false", p["c2"]["data"])

# not started at all: cluster at the desired version, hold, no stage published
items = mc("c3", "4.22.2", A(**{"desired-version": "4.22.2", "channel": "stable-4.22", "hold": "true", "force-two-stage": "true"}), channel="stable-4.22", upd=[]) + [pol("c3")]
p, al, st, em = tick(items, at(0), seed("c3"))
check("standalone never started: not stalled", p["c3"]["data"]["stalled"] == "false", p["c3"]["data"])

# hosted, control plane stage finished, hold
ann = A(**{"desired-version": "4.22.2", "channel": "stable-4.22", "hold": "true"})
items = mc("h1", "4.22.2", ann, channel="stable-4.22", upd=[]) + hosted("h1") + [cc("h1", "clusters", "ControlPlane", "4.22.2", cond="fin")]
timing("hosted held", items, "h1", "Held")
# hosted EUS hop 1 finished, hop 2 not requested, window closed
ann = A(**EUS)
items = mc("h1", "4.21.12", ann, channel="eus-4.22", upd=[]) + hosted("h1") + [cc("h1", "clusters", "ControlPlane", "4.21.12", cond="fin")]
p, al, st, em = tick(items, "2026-12-02T01:00:00Z", seed("h1"))
check("hosted EUS hop boundary: stalled", p["h1"]["data"]["stalled"] == "true", p["h1"]["data"])
check("hosted EUS hop boundary: message", "hop 2" in p["h1"]["data"]["message"], p["h1"]["data"]["message"])
# hosted EUS hop 1 running: not stalled
items = mc("h1", "4.20.45", ann, channel="eus-4.22", upd=[]) + hosted("h1") + [cc("h1", "clusters", "ControlPlane", "4.21.12", cond="run", job="j1")]
p, al, st, em = tick(items, "2026-12-02T01:00:00Z", seed("h1"))
check("hosted EUS hop 1 running: not stalled", p["h1"]["data"]["stalled"] == "false", p["h1"]["data"])

# hosted, plan Ready: NodePools curator is requested and stall clears
ann = A(**{"desired-version": "4.22.2", "channel": "stable-4.22"})
items = mc("h1", "4.22.2", ann, channel="stable-4.22", upd=[]) + hosted("h1") + [cc("h1", "clusters", "ControlPlane", "4.22.2", cond="fin")]
p, al, st, em = tick(items, at(0), seed("h1"))
cur = [o["objectDefinition"] for o in em if o["objectDefinition"]["kind"] == "ClusterCurator"]
check("hosted ready: NodePools curator requested", cur and cur[0]["spec"]["upgrade"]["upgradeType"] == "NodePools", cur)

# rosa, control plane done, pools behind
N = "ns-r1"
def rosa_world(cpver, upgrading, extra, poolver="4.20.10"):
    ann = {"desired-version": "4.20.12", "channel": "stable-4.20"}
    ann.update(extra)
    return capi("r1", cpver, ann, rosa("r1", N, "4.20.12", cpver, "stable-4.20", ["4.20.12"], upgrading=upgrading), [rpool("pool-a", N, "r1", poolver)])

for label, extra, now in (("rosa held", {"hold": "true"}, at(0)), ("rosa window closed", {}, "2026-12-02T01:00:00Z")):
    p, al, st, em = tick(rosa_world("4.20.10", True, extra), now, seed("r1"))
    check(label + ": ControlPlane running, not stalled", p["r1"]["data"]["stalled"] == "false" and p["r1"]["data"]["stage"] == "ControlPlane", p["r1"]["data"])
    p, al, st, em = tick(rosa_world("4.20.12", False, extra), now, p)
    check(label + ": stalled between control plane and pools", p["r1"]["data"]["stalled"] == "true" and p["r1"]["data"]["stage"] == "Pools", p["r1"]["data"])
    check(label + ": stalledPools", p["r1"]["data"]["stalledPools"] == "pool-a", p["r1"]["data"]["stalledPools"])
    first = p["r1"]["data"]["stalledSince"]
    p2, al, st, em = tick(rosa_world("4.20.12", False, extra), now[:-3] + "59Z" if now == at(0) else "2026-12-02T01:00:59Z", p)
    check(label + ": no alert before the grace", "r1" not in al, al)
    p2, al, st, em = tick(rosa_world("4.20.12", False, extra), at(300) if now == at(0) else "2026-12-02T01:05:00Z", p)
    check(label + ": alert after the grace", "r1" in al, al)
    check(label + ": stalledSince kept", p2["r1"]["data"]["stalledSince"] == first, p2["r1"]["data"]["stalledSince"])

# rosa, pool already upgrading: not stalled
p, al, st, em = tick(rosa_world("4.20.10", True, {"hold": "true"}), at(0), seed("r1"))
w = capi("r1", "4.20.12", {"desired-version": "4.20.12", "channel": "stable-4.20", "hold": "true"}, rosa("r1", N, "4.20.12", "4.20.12", "stable-4.20", [], upgrading=False), [rpool("pool-a", N, "r1", "4.20.12", upgrading=True)])
p, al, st, em = tick(w, at(10), p)
check("rosa pool upgrading: not stalled", p["r1"]["data"]["stalled"] == "false", p["r1"]["data"])

# rosa EUS, hop 1 reached, hop 2 not requested
eus = {"desired-version": "4.22.30", "intermediate-version": "4.21.12", "channel": "eus-4.22", "hold": "true"}
def eus_world(cpver, spec, upgrading):
    return capi("r1", cpver, eus, rosa("r1", N, spec, cpver, "eus-4.22", ["4.21.12", "4.22.30"], upgrading=upgrading), [])
p, al, st, em = tick(eus_world("4.20.45", "4.21.12", True), at(0), seed("r1"))
p, al, st, em = tick(eus_world("4.21.12", "4.21.12", False), at(10), p)
check("rosa EUS hop boundary: stalled", p["r1"]["data"]["stalled"] == "true", p["r1"]["data"])
check("rosa EUS hop boundary: message", "hop 2" in p["r1"]["data"]["message"], p["r1"]["data"]["message"])

print("bad %d" % fails)
sys.exit(1 if fails else 0)
