import sys
from chain import *

fails = 0


def check(label, cond, extra=""):
    global fails
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  " + str(extra)))
    if not cond:
        fails += 1


NOW = "2026-12-01T00:00:00Z"
REAL = "bry-tam-policies-dev.cluster-upgrade-pools"


def engine(sc):
    em, pl, prog = chain(sc, NOW, engine=list(ENG))
    assert em is not None, pl
    return objs(em)


def curator_status(sc):
    em, pl, prog = chain(sc, NOW, engine=list(ENG))
    base = [i for i in fixture_items(sc) if not (i.get("kind") == "ConfigMap" and i["metadata"]["name"] == "cluster-upgrade-progress" and i["metadata"]["namespace"] in prog)]
    world = base + list(prog.values()) + [p for p in pl if p["kind"] == "ConfigMap"]
    out, raw = run(R + "/upgrade-curator/cluster-upgrade-curator-status.yml", world, NOW)
    assert out is not None, raw
    return objs(out)


def has_curator(o):
    return any(k[0] == "ClusterCurator" for k in o)


check("real pools policy Compliant: curator created", has_curator(engine("sa-A-ready")))
check("real policy NonCompliant: no curator", not has_curator(engine("sa-A-nopol")))
check("only a Compliant policy of the same name with other content: no curator", not has_curator(engine("sa-A-decoy")))
check("real Compliant, same-name decoy with other content NonCompliant: curator created", has_curator(engine("sa-A-decoy-real")))
check("pools policies from two environments, one NonCompliant: no curator", not has_curator(engine("sa-A-dual")))
check("pools policies from two environments, both Compliant: curator created", has_curator(engine("sa-A-dual-ok")))
for sc in ("sa-A-stuck", "sa-A-decoy-stuck"):
    pols = [k for k in curator_status(sc) if k[0] == "Policy"]
    check(sc + ": status expects the replicated pools policy of dev (a decoy of the same name is not used)", [k[2] for k in pols] == [REAL], pols)
sys.exit(1 if fails else 0)
