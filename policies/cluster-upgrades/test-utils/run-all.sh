#!/bin/bash
# Runs every harness check. Build the harness first with ./build.sh.
HERE=$(cd "$(dirname "$0")" && pwd)
cd "$HERE" || exit 1
rc=0

echo "== smoke: every gen.py scenario renders through planner and engines"
python3 smoke.py || rc=1

echo "== parity: planner plus curator engine against the previous combined policy"
parity=$(python3 parity.py)
echo "$parity" | grep -v "^OK"
echo "$parity" | tail -1 | grep -qx "bad 0" || rc=1

echo "== bad input: quotes, newlines, invalid values, invalid global controls"
python3 badinput.py || rc=1

echo "== annotation keys: planner, status policy and README agree"
python3 keys.py || rc=1

echo "== stalled stages: engines, plan state and the planner-status alert"
python3 stall.py || rc=1

echo "== orphans: opt-out cleanup, pool release and the safety-net alert"
python3 orphan.py || rc=1

echo "== replicated pools policy lookup: exact name, decoys ignored"
python3 lookup.py || rc=1

echo "== foreign ClusterCurator: blocked, adopted and reported"
python3 foreign.py || rc=1

echo "== major upgrade source minors: 4.22 and 4.23 to 5.0"
python3 major.py || rc=1

echo "== done semantics: standalone fallback, hosted and ROSA engines report Done themselves"
python3 done.py || rc=1

echo "== hosted offered gate: channel written by the policy, offered check, exemptions"
python3 hosted-offered.py || rc=1

echo "== spoke pool templates"
python3 poolt.py || rc=1
python3 pstat.py
echo "== stale upgradeType handling"
python3 stale.py

exit $rc
