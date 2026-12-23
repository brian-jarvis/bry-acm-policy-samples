import sys
from chain import *

fails = 0


def check(label, cond, extra=""):
    global fails
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  " + str(extra)))
    if not cond:
        fails += 1


NOW = "2026-12-01T00:00:00Z"


def run_sc(sc):
    em, pl, prog = chain(sc, NOW, engine=list(ENG))
    assert em is not None, pl
    o = objs(em)
    kinds = {}
    for k, v in o.items():
        kinds.setdefault(k[0], []).append((k, v))
    return kinds, prog["h1"]["data"]


def curator(k):
    return [v for _, v in k.get("ClusterCurator", [])]


def hcs(k):
    return [v for _, v in k.get("HostedCluster", [])]


k, p = run_sc("hg-notoffered")
check("hosted: target not offered by the reported channel: no curator, no HostedCluster write", not curator(k) and not hcs(k), k.keys())
check("hosted: not offered: Idle with a message naming the offered versions", p["phase"] == "Idle" and "not offered" in p["message"] and "4.21.10" in p["message"], p)
k, p = run_sc("hg-empty")
check("hosted: no available updates reported: no curator and the message says none", not curator(k) and "offered: none" in p["message"], p)
k, p = run_sc("hg-offered")
check("hosted: offered target: curator created, no HostedCluster write", len(curator(k)) == 1 and not hcs(k), k.keys())
k, p = run_sc("hg-force")
check("hosted: force-upgrade skips the offered check", len(curator(k)) == 1 and not hcs(k), k.keys())
k, p = run_sc("hg-chan")
check("hosted: channel differs: HostedCluster channel is written, no curator", not curator(k) and len(hcs(k)) == 1 and hcs(k)[0]["channel"] == "stable-4.21", (k.keys(), hcs(k)))
check("hosted: channel differs: message says it waits for the channel", p["phase"] == "Idle" and "report channel stable-4.21" in p["message"], p)
k, p = run_sc("hg-chan-set")
check("hosted: HostedCluster already has the channel, ManagedClusterInfo lags: no write, no curator", not curator(k) and not hcs(k), k.keys())
check("hosted: and the message still waits for the channel", "report channel stable-4.21" in p["message"], p)
k, p = run_sc("hg-chan-force")
check("hosted: force-upgrade does not skip the channel", not curator(k) and len(hcs(k)) == 1, k.keys())
k, p = run_sc("hg-chan-held")
check("hosted: plan not go: the HostedCluster is not written", not curator(k) and not hcs(k), k.keys())
k, p = run_sc("hg-eus")
check("hosted EUS is exempt: curator created, HostedCluster not written", len(curator(k)) == 1 and not hcs(k), k.keys())
k, p = run_sc("hg-nodepools")
check("hosted NodePools stage is not gated", len(curator(k)) == 1 and curator(k)[0]["upgrade"].get("upgradeType") == "NodePools" and not hcs(k), (k.keys(), curator(k)))
k, p = run_sc("hg-requested")
check("hosted: a request already made by our curator is not held", p["phase"] == "InProgress" and "not offered" not in p["message"], p)

STATUS = R + "/upgrade-planner/cluster-upgrade-planner-status.yml"


def status_alerts(sc, now_late):
    em, pl, prog = chain(sc, NOW, engine=list(ENG))
    base = [i for i in fixture_items(sc) if not (i.get("kind") == "ConfigMap" and i["metadata"]["name"] == "cluster-upgrade-progress" and i["metadata"]["namespace"] in prog)]
    world = base + list(prog.values()) + [p for p in pl if p["kind"] == "ConfigMap"]
    out, raw = run(STATUS, world, now_late)
    assert out is not None, raw
    return [o["objectDefinition"]["metadata"]["namespace"] for o in out
            if o["objectDefinition"].get("kind") == "ConfigMap" and o["objectDefinition"]["metadata"]["name"] == "cluster-upgrade-progress"]


check("hosted: gate hold is not alerted before the 600 s grace", not status_alerts("hg-notoffered", "2026-12-01T00:09:59Z"))
check("hosted: gate hold is alerted by the planner-status policy at 600 s", status_alerts("hg-notoffered", "2026-12-01T00:10:00Z") == ["h1"])
check("hosted: waiting for the channel is alerted after the grace as well", status_alerts("hg-chan", "2026-12-01T00:10:00Z") == ["h1"])
check("hosted: a running upgrade is not alerted as not started", not status_alerts("hg-requested", "2026-12-01T00:30:00Z"))
check("hosted: an offered target in progress is not alerted as not started", not status_alerts("hg-offered", "2026-12-01T00:30:00Z"))

sys.exit(1 if fails else 0)
