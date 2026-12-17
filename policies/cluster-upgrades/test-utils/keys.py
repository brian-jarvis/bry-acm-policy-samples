import re
import sys

from common import R

readme = open(R + "/README.md").read()
planner = open(R + "/upgrade-planner/cluster-upgrade-plan.yml").read()
status = open(R + "/upgrade-planner/cluster-upgrade-planner-status.yml").read()

read = set(re.findall(r'\(printf "%s([a-z-]+)" \$p\)', planner))
hub = set(re.findall(r'\(printf "%s([a-z-]+)" \$p\) "[^"]*" \$hubMc', planner))
read -= {"automated"}
cluster_read = read - hub

listed = lambda name: set(re.findall(r'"([a-z-]+)"', re.search(r"\$" + name + r" := list (.*?) \}\}", status).group(1)))
status_cluster = listed("clusterKeys")
status_hub = listed("hubKeys")

section = readme.split("### Global controls")
doc_cluster = set(re.findall(r"^\| `([a-z-]+)` \|", section[0], re.M))
doc_hub = set(re.findall(r"^\| `([a-z-]+)` \|", section[1].split("\n#")[0], re.M))
doc_cluster -= {"cluster-upgrade-plan", "cluster-upgrade-progress", "cluster-upgrade-stage"}

bad = 0
for what, a, b in (
    ("planner reads / status cluster keys", cluster_read, status_cluster),
    ("planner reads / README cluster keys", cluster_read, doc_cluster),
    ("planner hub keys / status hub keys", hub, status_hub),
    ("planner hub keys / README global controls", hub, doc_hub),
):
    if a != b:
        bad += 1
        print("FAIL", what, "only left:", sorted(a - b), "only right:", sorted(b - a))
print("keys:", "FAILED" if bad else "ok", f"({len(cluster_read)} cluster keys, {len(hub)} hub keys)")
sys.exit(1 if bad else 0)
