import json
import sys

from chain import chain, ENG, fixture_items, run, objs, R

NOW = "2026-12-01T00:00:00Z"
bad = []


def check(cond, what):
    if not cond:
        bad.append(what)
        print("FAIL", what)


def plans(sc, engines=None):
    em, pl, prog = chain(sc, NOW, engine=engines or list(ENG))
    if em is None:
        print("FAIL", sc, "does not render:", str(pl)[:300].replace("\n", " "))
        bad.append(sc + " render")
        return {}, [], {}
    return {p["metadata"]["namespace"]: p["data"] for p in pl if p["kind"] == "ConfigMap"}, em, prog


# Free text with quotes or newlines, and values that are not valid, must make that cluster Invalid and nothing else.
pl, em, prog = plans("bad-input")
expect = {
    "q-wg": "wave-group", "q-nl": "wave-group", "q-ch": "channel", "q-up": "upstream", "q-np": "node-pools",
    "q-ns": "capi-namespace", "q-de": "desired-version", "b-hold": "hold", "b-fu": "force-upgrade",
    "b-ts": "force-two-stage", "b-mt": "monitor-timeout", "b-mt0": "monitor-timeout", "b-wv": "wave",
}
for name, key in expect.items():
    d = pl.get(name)
    check(d is not None and d["state"] == "Invalid" and d["go"] == "false", name + " is Invalid")
    check(d is not None and key in json.loads(d["problems"]), name + " reports " + key)
for name in ("ok1", "ok-mt"):
    check(pl.get(name, {}).get("state") == "Ready" and pl[name]["go"] == "true", name + " is Ready")
check(pl["ok-mt"]["monitor-timeout"] == "90" and pl["ok-mt"]["pools"] == "worker,infra", "valid values are published unchanged")

# Provider supplied text reaches the progress message, it must survive quotes and newlines.
pl, em, prog = plans("bad-input-rosa")
check(pl.get("r1", {}).get("state") == "Ready", "r1 is Ready")
check("it's \"bad\"\nsecond line: {x}" in prog.get("r1", {}).get("data", {}).get("message", ""), "provider message is kept intact")
check("monitor-timeout" in json.loads(pl["r3"]["problems"]), "monitor-timeout is rejected for rosa-hcp")

# Global controls that cannot be read pause every plan.
for sc, word in (("hub-paused-bad", "paused must be"), ("hub-maxwave-bad", "max-wave must be")):
    pl, em, prog = plans(sc)
    check(pl["z1"]["state"] == "Paused" and pl["z1"]["go"] == "false" and word in pl["z1"]["reason"], sc + " pauses the plan")
pl, em, prog = plans("hub-ok")
check(pl["z1"]["state"] == "Ready", "valid global controls do not pause")



# The status policies must render with the same inputs and report them.
def status(sc, tpl):
    em, pl, prog = chain(sc, NOW, engine=list(ENG))
    base = [i for i in fixture_items(sc) if not (i.get("kind") == "ConfigMap" and i["metadata"]["name"] == "cluster-upgrade-progress" and i["metadata"]["namespace"] in prog)]
    world = base + list(prog.values()) + [p for p in pl if p["kind"] == "ConfigMap"]
    out, raw = run(R + tpl, world, NOW)
    check(out is not None, sc + " " + tpl + " renders")
    return json.dumps(list(objs(out).values())) if out is not None else ""


st = status("bad-input", "/upgrade-planner/cluster-upgrade-planner-status.yml")
check("<true or false required>" in st and "<positive number of minutes required>" in st, "planner-status reports the bad values")
status("bad-input-rosa", "/upgrade-curator/cluster-upgrade-curator-status.yml")
status("bad-input", "/upgrade-curator/cluster-upgrade-curator-status.yml")
check("every plan is paused" in status("hub-paused-bad", "/upgrade-planner/cluster-upgrade-planner-status.yml"), "planner-status reports an invalid paused on the hub")
check("every plan is paused" in status("hub-maxwave-bad", "/upgrade-planner/cluster-upgrade-planner-status.yml"), "planner-status reports an invalid max-wave on the hub")
check("every plan is paused" not in status("hub-ok", "/upgrade-planner/cluster-upgrade-planner-status.yml"), "planner-status is quiet for valid global controls")

print("badinput:", "FAILED" if bad else "ok")
sys.exit(1 if bad else 0)
