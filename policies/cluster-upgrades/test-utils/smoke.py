import re
import subprocess
import sys

from common import H

s = open(H + "/gen.py").read()
names = set(re.findall(r'sc\s*==\s*"([^"]+)"', s))
for t in re.findall(r'sc\s+in\s+\(([^)]*)\)', s):
    names |= set(re.findall(r'"([^"]+)"', t))

bad = []
for n in sorted(names):
    r = subprocess.run([sys.executable, H + "/chain.py", n], capture_output=True, text=True)
    out = r.stdout + r.stderr
    if r.returncode or "ERROR" in out:
        bad.append((n, out[:200].replace("\n", " ")))

print(f"{len(names)} scenarios, {len(bad)} failed")
for n, o in bad:
    print("FAIL", n, o)
sys.exit(1 if bad else 0)
