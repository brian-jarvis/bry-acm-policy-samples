#  Cluster upgrade test utilities

  - Local harness used to test the cluster upgrade policy templates without a hub. It is the harness described in [TESTING.md](../TESTING.md).
  - It renders each policy template with Go `text/template` and sprig, a fake `lookup` over fixture objects and a fixed `now`.
  - It proves the template logic and that the rendered YAML is valid. It does **not** prove anything about the real ACM template engine, `lookup` RBAC, evaluation timing or controller behaviour. Those need a live hub.

##  Requirements

  - `python3` with `PyYAML`
  - `podman`, used once by `build.sh` to compile the Go renderer, no local Go toolchain is needed

##  Usage

```
./build.sh      # builds hbin into the work directory
./run-all.sh    # runs every check
```

  - Generated files (`hbin`, fixtures, rendered output) go to `$HARNESS_WORK`, default `${TMPDIR:-/tmp}/cluster-upgrades-harness`, so nothing is written into the repo.
  - To render one template against one scenario: `./render.sh ../upgrade-planner/cluster-upgrade-plan.yml basic [now]`
  - To run the planner and the engines together for one scenario: `python3 chain.py <scenario> [now]`

##  Files

| File | Purpose |
|---|---|
| `main.go`, `go.mod`, `go.sum` | The renderer. Takes a template, a fixture file and a `now`, prints the rendered objects and checks the output is valid YAML |
| `gen.py` | Fixture generator, about 152 named scenarios (planner, curator, hosted, ROSA HCP, status policies) |
| `genlib.py` | The fixture helpers from `gen.py` as a library, used by `stale.py` |
| `chain.py` | Runs the planner, feeds the plan to the engines and iterates progress ConfigMaps, like the controller loop |
| `chainst.py` | Runs the status policies on top of a `chain.py` scenario |
| `smoke.py` | Runs every `gen.py` scenario through `chain.py` and fails on any render or YAML error |
| `parity.py`, `old/`, `scenarios.txt` | Checks the planner plus curator engine render the same objects as the previous combined policy. `old/` is a frozen copy of that policy |
| `poolt.py`, `pstat.py` | Spoke templates for the pool pause and the pool status, with `master`, `worker`, `infra` and `gpu` pools. `poolt.py` also asserts that the released stage expects the newest rendered `MachineConfig` of each pool (decoys with a longer name or another pool prefix are ignored), the pool generation and the machine counts, and that every node of a released pool must run that config with state `Done` (pool membership by rendered config name, nodes of other pools and nodes without annotations are ignored) |
| `lookup.py` | The replicated pools policy lookup: asserts the curator and status engines identify the policy by its name suffix and by holding the ConfigurationPolicy `cluster-upgrade-pools-hold`, without labels. The fixture pools policy comes from `bry-tam-policies-dev` while the hub policies are in the prod namespace. Asserts that a policy of the same name with other content is ignored (`sa-A-decoy*`) and that two pools policies must all be Compliant (`sa-A-dual*`) |
| `foreign.py` | A ClusterCurator the policy did not create (`foreign-*`): install, other spec keys, running job, hosted; asserts it is not adopted, not changed, not deleted, that no stage ConfigMap is published, that the progress message names it and that the status policy reports it. Empty and `upgrade` only curators are still adopted |
| `stale.py` | A stale `upgradeType` on an existing ClusterCurator |
| `badinput.py` | Quotes, newlines and invalid values in annotations, provider messages with quotes and invalid global controls. Asserts that the bad cluster is `Invalid` or paused, the rest keeps working and the status policies render |
| `stall.py` | Stage boundaries (control plane to node pools, EUS hop 1 to hop 2) with a held plan or a closed window. Asserts the engines report `stalled`, that a running stage is never stalled, and the planner-status alert at 299 s and 300 s |
| `orphan.py` | Clusters without a plan: grace periods (600 s, 3600 s alert, 86400 s stage removal), pool release through the `NodePools` stage, running job wait, plan returning, hosted and ROSA. Asserts the world after each step |
| `done.py` | Done semantics (`done-sa-*`, `done-h-*`, `done-r-*`): a standalone cluster at the desired version with older progress and no stage ConfigMap is Done and does not block the next wave, a stage ConfigMap keeps it not done; hosted is Done when every NodePool is at target and no job runs; ROSA is Done when everything is at target and the other plan progress is not InProgress |
| `major.py` | The major upgrade source minors (`major` scenario, `a1` to `a13`): 4.22 and 4.23 to 5.0 are accepted, 4.21, 4.20, 4.24 to 5.0 and 4.22 or 4.23 to 5.1 are invalid with a `desired-version` problem |
| `keys.py` | Asserts the annotation keys the planner reads, the status policy key lists and the README tables match |
| `common.py` | Paths shared by the scripts |
| `render.sh`, `build.sh`, `run-all.sh` | Entry points |

##  Limits

  - `smoke.py`, `parity.py`, `badinput.py`, `stall.py`, `orphan.py`, `done.py`, `major.py`, `keys.py` and `poolt.py` assert; `pstat.py` and `stale.py` print results that have to be read, they do not fail on a wrong result yet.
  - The hub-template functions (`{{hub ... hub}}`) are replaced with fixed values by the scripts, they are not rendered by the harness.
  - `chain.py` approximates the controllers, it does not model evaluation delays.
