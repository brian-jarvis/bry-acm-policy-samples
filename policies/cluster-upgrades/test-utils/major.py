import sys
from chain import *

fails = 0


def check(label, cond, extra=""):
    global fails
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "  " + str(extra)))
    if not cond:
        fails += 1


em, pl, prog = chain("major", "2026-12-01T00:00:00Z", engine=list(ENG))
assert em is not None, pl
st = {p["metadata"]["namespace"]: p["data"] for p in pl if p["kind"] == "ConfigMap"}

for name, valid in (("a1", True), ("a11", True), ("a2", False), ("a3", False), ("a4", False), ("a12", False), ("a13", False)):
    d = st[name]
    ok = d["state"] != "Invalid"
    check("%s: major upgrade %s" % (name, "accepted" if valid else "invalid"), ok == valid, (d["state"], d["reason"]))
    if not valid:
        check("%s: reason names desired-version" % name, "desired-version" in d["problems"], d["problems"])

sys.exit(1 if fails else 0)
