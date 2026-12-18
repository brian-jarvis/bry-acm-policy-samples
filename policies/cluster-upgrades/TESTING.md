#  Cluster Upgrades: Test Record

Record of every scenario exercised against the `cluster-upgrades` policies (planner, curator engine, ROSA HCP engine), written to support the pre-merge review.

## Description

Two kinds of evidence exist and they are not equal:

- **Live** runs on real clusters in the lab. These are the only evidence for how ACM, the ClusterCurator controller, HyperShift, CAPA and OCM actually behave.
- **Harness** runs of the policy templates in a local Go harness (Go `text/template` plus sprig, with a fake `lookup` over fixture objects and a fixed `now`). They prove the template logic and that the rendered YAML is valid. They do **not** prove anything about the real ACM template engine, `lookup` RBAC, evaluation timing, or controller behaviour.

Every behaviour that depends on a controller (curator job, HyperShift, CAPA/OCM) was only accepted after a live run. Where a scenario is harness-only that is stated.

The standalone default for `node-pools` was `worker` during the live runs and is now every MachineConfigPool except `master`. The `bry` runs set the pools explicitly and `faye` has only a `worker` pool, so no live run exercised the new default. It was verified in the harness only (`poolt.py`, spoke templates with `master`, `worker`, `infra` and `gpu` pools).

The ROSA HCP engine was named `capi` (annotation `engine: capi`, policy `cluster-upgrade-capi`) during the live runs and was renamed to `rosa-hcp` afterwards. The rename changed names only. It was verified in the harness, not on a live cluster, and the value `capi` is now rejected as an invalid engine.

## Dependencies

  - Lab hub: OCP 4.22.19, ACM 5.0.0, MCE 5.0.0 (the 5.0 and 2.17 curator controllers have the same upgrade logic for the paths used here, 5.0 adds robustness fixes for panics, so the hub is a close but not exact stand-in for ACM 2.17)
  - Hub `config-policy-controller` (wildcard ClusterRole upstream)
  - For the ROSA HCP engine: MCE `cluster-api` and `cluster-api-provider-aws` components enabled, ROSA HCP cluster imported with its CAPI objects on the hub

## Details

ACM Minimal Version: see Version Support in the [overview](./README.md). Only ACM 5.0 was tested.

Documentation: [Cluster Upgrades](README.md)

---

Notes:

  - Two lab clusters share similar names: **bry** is the standalone (Hive) cluster, **bray** is the HyperShift hosted cluster.
  - Times are UTC. Durations are from watcher logs and are approximate.
  - Test results below were produced by the policy revisions current at the time. Defects found are listed in the [defect log](#defects-found-by-testing) with the fix that followed.

## Test Environments

| Cluster | Type | Notes |
|---|---|---|
| hub (`local-cluster`) | OCP 4.22.19, ACM 5.0.0 | Runs planner and engine policies; excluded from upgrades |
| bry | Standalone, Hive, AWS | Rebuilt once during testing; MCPs `worker` and `infra` |
| faye | Standalone, Hive, AWS us-east-2 | Provisioned at 4.19.12, upgraded through 4.22.24 to 5.0.3; MCP `worker` only |
| bray | HyperShift hosted (HostedCluster `clusters/bray`), AWS ap-southeast-1 | 3 NodePools; deleted after the 5.0.1 test |
| nanc | ROSA HCP via CAPI (ns `ns-rosa-hcp`) | 3 ROSAMachinePools; torn down during the EUS probe |
| ginger | ROSA HCP via CAPI (ns `ns-rosa-hcp`) | 3 ROSAMachinePools |
| wookie | ROSA HCP via CAPI (ns `ns-rosa-hcp`, ROSAControlPlane `wookie-cp`) | 3 ROSAMachinePools; started at 4.20.41 |

## Live Scenarios

### Standalone (Hive) clusters: curator engine

| ID | Cluster | Scenario | Result | Findings |
|---|---|---|---|---|
| L1 | bry | z-stream 4.20.12 to 4.20.20, single stage | Passed after fix, about 98 minutes | First attempt failed in the curator `upgrade-cluster` step with `Provided channel is not valid` because the cluster had no `desired.channels` in ManagedClusterInfo. The policy only sent `channel` when it differed from the current channel, so this was fixed by never sending a matching channel. Failure was invisible to the policies (both Compliant). Job lookup via `spec.curatorJob` was wrong because the controller clears it on finish; replaced with condition-based tracking |
| L2 | bry | Forced two-stage z-stream to 4.20.25 using the curator's native `upgradeType` | Failed as a design | MCE 5.0 / ACM 2.17 curators ignore `upgradeType` on standalone clusters (pause/unpause exists only on `main`, `backplane-5.1`, `backplane-5.2`). Caused the redesign to a version-agnostic model: curator upgrades the control plane only, a hub policy publishes the stage in ConfigMap `cluster-upgrade-stage`, and a spoke policy `cluster-upgrade-pools` pauses and unpauses pools |
| L3 | bry | New design, target equal to current version (4.20.25) | Passed after fix | The curator launches no job when the cluster is already at the desired version, so stage never advanced. Policy now treats control plane at desired version and no running job as finished. Verified ControlPlane, NodePools, then `done`, pool unpaused, channel restored |
| L4 | bry | Bad `node-pools` entry (`worker, infra, fake`) | Passed after fix | OCP admission policy `custom-machine-config-pool-selector` blocked creating the missing pool, stalling the ControlPlane stage silently. Fixed: hold manifest only pauses pools that exist, inform manifest reports missing pools, status policy flags a stage stuck for more than 10 minutes. Verified the hub status policy went NonCompliant 11 minutes after the stage was published and the curator was not emitted |
| L5 | bry | Two-stage 4.20.25 to 4.20.27, pools `worker` and `infra` | Passed | Control plane rolled about 93 minutes with both pools paused; stage flipped to NodePools, pools unpaused and rolled; `done` about 20 minutes later. Compliance stayed as designed; `cluster-health-eval` was NonCompliant for part of the run |
| L6 | faye | Provisioning, import and policy baseline | Passed | Joined about 45 minutes after creation. Only `alert-clusterrole-unused`, `coredns-secret`, `ocp-lifecycle-exporter` were non-compliant, all also non-compliant on bry. TLS in the original kubeconfig broke once `apiserver-certificate` applied |
| L7 | faye | z-stream 4.19.12 to 4.19.35 (hop required: no 4.19.12 to 4.20 edge exists) | Passed, about 92 minutes | Single stage confirmed: no ConfigMap, no pool pause. `cluster-health-eval` NonCompliant for the whole rollout (see known issues) |
| L8 | faye | Minor 4.19.35 to 4.20.27, two-stage by itself (no force flag) | Passed, about 96 minutes | ConfigMap `ControlPlane` published 14:36, worker paused, curator created 36 seconds later, control plane about 70 minutes with master never paused, `NodePools` stage about 9 minutes after the curator finished, `done` 16:12 |
| L9 | faye (wave 1), bry (wave 2) | EUS 4.20.27 to 4.21.41 to 4.22.21, channel `eus-4.22`, wave group `ocp422` | Passed | Wave order respected (bry waited for faye `done`). Curator carried `intermediateUpdate`, `desiredUpdate`, timeout 240, no `upgradeType`. Pools paused across both hops, unpaused in NodePools stage. ClusterVersion channel restored to `eus-4.22` (curator hard-codes `stable-<minor>` on the final hop). A direct 4.20.27 to 4.22.21 jump happened once because of a typo in the annotation key (see D5) |
| L10 | faye (wave 1), bry (wave 2) | z-stream 4.22.21 to 4.22.22 wave test | Passed | bry curator was reset and recreated 74 seconds after faye reached the target. Old EUS curator was reset (`mustnothave`) and recreated as a plain z-stream curator. faye done 19:18, bry done 20:29 |
| L11 | faye | z-stream with channel change `eus-4.22` to `fast-4.22`, 4.22.22 to 4.22.24 | Failed, then passed after fix | First run: curator failed `Provided version is not valid` because the curator checks the target against `availableUpdates` before applying the channel and the old channel offered nothing. Fix: policy sets the channel first and waits for the target to appear in `availableUpdates`. Rerun: Channel stage 19:58, curator 20:01, about 68 minutes |
| L25 | faye (wave 10) | Major 4.22.24 to 5.0.3 on `fast-5.0`, standalone two-stage, released after wookie (L24) | Failed, then passed after fix (D15) | The `ControlPlane` stage was published 16:58 with the worker pool paused, but the curator was held because the replicated `cluster-upgrade-pools` policy stayed NonCompliant: the pre-flight expected `ClusterVersion` `Upgradeable=True` and the CVO omits the condition when nothing blocks. `cluster-upgrade-curator-status` went NonCompliant at 17:08 (stage stuck for more than 10 minutes). After the fix: curator created about 17:32 (`desiredUpdate` 5.0.3, no `channel` or `upgradeType`), ClusterVersion 5.0.3 Completed 18:36 with master never paused, `NodePools` stage 18:38 (pool unpaused, channel restored to `fast-5.0`), pool Updated 18:52, `done` 18:52, plan Done 18:54. About 1 hour 20 minutes for the control plane and 20 minutes for the pool. First live major upgrade through the standalone two-stage flow; end state 6 nodes Ready, all upgrade policies Compliant |

### Hosted (HyperShift) clusters: curator engine

| ID | Cluster | Scenario | Result | Findings |
|---|---|---|---|---|
| L12 | bray | Channel unset, set from the ACM console | Understood, not a policy defect | Hosted ClusterVersion channel is owned by HyperShift; the correct knob is `HostedCluster.spec.channel`. The console creates a channel-only ClusterCurator that relaunches repeatedly. Propagation takes 3 to 4 minutes. Policy-created curators always carry `desiredUpdate`, so they do not loop when done |
| L13 | bray | z-stream 4.20.12 to 4.20.27, single stage | Passed, about 26 minutes | Curator patched the HostedCluster and all NodePools at once. Brief `MultipleErrors` made the status policy flap for about 2 minutes |
| L14 | bray | EUS 4.20.27 to 4.21.41 to 4.22.21 (policy-driven) | Passed, about 85 minutes | Hosted curators have no EUS support (`intermediateUpdate` runs the standalone EUS code and does nothing on HyperShift). Policy now runs two ControlPlane hops by changing `desiredUpdate` on one curator, then a NodePools stage. NodePools went 4.20.27 to 4.22.21 in one step. About six extra curator jobs launched at the hop handover and all succeeded. Console showed NodePools "Updating to 4.21.41" during hop 1 which is a console display quirk, not a real rollout |
| L15 | faye (wave 1, standalone), bray (wave 10, hosted) | z-stream mix: faye 4.22.22 to 4.22.24, bray 4.22.21 to 4.22.22 with `force-two-stage` | Passed | bray untouched until faye done; curator updated 23 seconds after faye reached the target. Hosted two-stage: ControlPlane then NodePools, about 45 minutes. Proves waves across standalone and hosted clusters |
| L16 | bray | Major upgrade 4.22.22 to 5.0.1 (two-stage) | Passed after fix | HyperShift refused the release image because `ClusterVersionUpgradeable=False` (cloud-credential in Manual mode without the `upgradeable-to` annotation) and the curator relaunched every about 40 seconds with no error. After the annotation was added: control plane about 8 minutes, then NodePools stage, finished 16:44. Led to the Upgradeable pre-flight checks |

### ROSA HCP clusters: ROSA HCP engine (Cluster API)

| ID | Cluster | Scenario | Result | Findings |
|---|---|---|---|---|
| L17 | nanc | z-stream 4.19.55 to 4.19.57 on `fast-4.19` | Failed, then passed after fix | CAPA validates the version against `spec.channelGroup` (still `stable`), logged only in `capa-controller-manager`, ROSAControlPlane conditions stayed `upgraded`. Fix: the engine sets `channelGroup` from the channel prefix and detects an upgrade not started after 15 minutes. Rerun: control plane started about 30 minutes after the request, pools upgraded serially, done 19:53 |
| L18 | nanc | Minor 4.19.57 to 4.20.48 with version gate acknowledgement `4.20` | Passed, about 75 minutes | Channel then ControlPlane then Pools stages; `versionGate: Acknowledge` set only for the hop that needs it and reset to `WaitForAcknowledge` by the provider after success; OCM scheduling about 10 minutes plus start delay |
| L19 | nanc | EUS probe, 4.20.48 with `eus-4.22` | Inconclusive | CAPA webhook rejected `spec.channel: eus-4.22` because OCM offered nanc at 4.20.48 only candidate/fast channels. The policy held silently (NonCompliant policy message only). Cluster was then torn down. Led to the offered-gate progress message and 30-minute Failed |
| L20 | ginger | EUS 4.20.41 to 4.21.44 to 4.22.24 via `eus-4.22` | Blocked | First, the OCM offline token in `rosa-creds-secret` had expired so CAPA failed every reconcile (policy waited at the offered gate with no message). After the token was refreshed and the CAPA pod restarted, OCM still listed only 4.20.x on `eus-4.22` (the ROSA graph has no 4.21 releases in `eus-4.22`). The policy correctly refused to request a version that is not offered. Real ROSA EUS hop sequencing was not exercised |
| L21 | ginger | Simulated two-stage: 4.20.41 to 4.21.44 (control plane only, `hold` to stop the pools stage) then 4.22.24 | Passed | Hop 1: channel `stable-4.21`, gate acknowledged, scheduled then started about 20 minutes later, done 20:18. Hop 2 (annotations changed, hold removed): 4.22.24 offered 5 minutes after channel change, scheduled 20:51, started 21:02, control plane done 21:20, Pools stage 21:23, all three pools went 4.20.41 to 4.22.24 (CAPA and OCM accepted two minors of skew), pools replaced 21:39 to 21:50, Done 21:52 |
| L24 | wookie (wave 1, ROSA), faye (wave 10, standalone) | Minor 4.20.41 to 4.21.40 on `stable-4.21` with acknowledgement `4.21`; first with an unoffered target (4.21.69), then the real one; faye waits in the same wave group | Passed | Phase 1: 30 minutes after the unoffered target was set the progress ConfigMap went `Failed` (15:37) with a message listing the available upgrades, and the planner status policy went NonCompliant; faye stayed `Blocked` (`waiting for a lower wave in wave-group ocp422: wookie`) with nothing published. Phase 2 (target set back to 4.21.40): progress recovered from `Failed`, control plane started about 20 minutes after the request with `versionGate: Acknowledge`, ClusterVersion Completed 16:18, gate reset to `WaitForAcknowledge`, Pools stage 16:23, pools scheduled 16:31, started 16:32, replaced 16:45 to 16:56 (nodes v1.34.9), progress Done 16:56, plan Done 16:57, about 2 hours 20 minutes in total. faye was released about 35 seconds after wookie reached Done. `status.availableUpgrades` was refreshed by CAPA about 10 minutes after the channel change. `force-two-stage` was not used, the planner rejects it for the `rosa-hcp` engine (then named `capi`, the engine is always two-stage) |

### Platform behaviour and supporting policies

| ID | Scenario | Result | Findings |
|---|---|---|---|
| L22 | Hub config-policy-controller starvation | Fixed | Three role-cleanup policies saturated the controller (2 workers, 30 QPS), delaying interval-based policies by minutes (34 minutes for one stage flip). Removed the cleanup policies. Hub transitions now take about 1 to 3 minutes. Added `acm-policy-controller-alerts` and a Perses dashboard; alert expressions and PromQL were tested against the hub Prometheus, the dashboard was confirmed to populate |
| L23 | `cluster-health` changes during upgrades | Verified | Paused or lagging non-master pools and nodes tolerated while ClusterVersion is Progressing or history is Partial; empty `spec.desiredUpdate.version` handled. `cluster-health-eval` still goes NonCompliant (see known issues) |

## Harness Scenarios

152 fixture scenarios live in the harness (`gen.py`). Behaviours covered:

| Area | Scenarios | What is checked |
|---|---|---|
| Contract validation | `bry-typo`, `eus-fixed`, `eus-midhop`, `eus-atdesired`, `eus-stale`, `minor-nochan`, `minor-ok`, `major`, `st-bad`, `pl-engine-bad` | Intermediate requires an `eus-*` channel; EUS arithmetic only while the current minor is below the intermediate; stale intermediate marked invalid; jump over one minor needs an intermediate; major upgrade only from the last minors (4.22, 4.23) to the next major `.0` (`major.py`: 4.22 and 4.23 to 5.0 accepted, 4.21, 4.20, 4.24 to 5.0 and 4.22 or 4.23 to 5.1 invalid); engine-specific annotation rules |
| Unknown keys and force | `unk`, `force-on`, `force-off`, `stale-force`, `stale-force-running`, `force-kept` | Unknown annotation and label keys flagged; stale force annotation triggers curator reset |
| Planner states | `basic`, `paused`, `maxwave`, `hold` cases in `waves` | Invalid, Held, Paused, WaitingWindow, Unavailable, Blocked, Ready, Done; `go` true only when Ready |
| Waves and groups | `waves`, `waves-done`, `wg`, `wg-done`, `sa-wave`, `cap-waves` | Lower wave blocks higher wave in the same group only; groups independent |
| Race with stale state | `pl-stale`, `pl-stale2`, `pl-failed`, `pl-failed2`, `pl-twostage`, `pl-twostage-done` | `planId` and `observedPlan` stop a stale Done from releasing a later wave; failed engine blocks later waves |
| Standalone stages | `sa-*` (z, A/B ready and young, no policy, at version, curator live, done, next round, EUS) | 60 second age gates, replicated pools policy Compliant requirement, publishing `ControlPlane`, `NodePools`, `done`; the released-stage pool expectations are asserted by `poolt.py` |
| Channel and offered gate | `chan`, `chan2`, `g-*` | Channel set first, curator not created until the target is offered, `force-upgrade` skips the gate, EUS exempt |
| Hosted | `hosted`, `h-*`, `h-eus-*` | Hosted curator namespace and pools, EUS hop 1, hop 2, NodePools, legacy intermediate curator reset |
| Upgradeable pre-flight | `hu-false`, `hu-true`, `hu-running`, `hu-z`, `hu-partial`, `sa-A-stuck*`, `pstat.py` | Hosted curator not created while `ClusterVersionUpgradeable` is False; standalone check via stage ConfigMap; the spoke expectation is emitted only for `Upgradeable=False` in the `ControlPlane` stage while the cluster is not progressing |
| Replicated pools policy lookup | `sa-A-decoy`, `sa-A-decoy-real`, `sa-A-decoy-stuck`, `sa-A-dual`, `sa-A-dual-ok`, `lookup.py` | The engines identify the replicated policy in the cluster namespace by its name suffix `.cluster-upgrade-pools` and by holding the ConfigurationPolicy `cluster-upgrade-pools-hold`, whatever environment (root namespace) it comes from and without labels; a same-named policy with other content is ignored, every matching policy must be Compliant (harness only) |
| Foreign ClusterCurator | `foreign-*`, `foreign.py` | A curator not created by the policy that carries other work (install, other spec keys, running job) is not adopted, changed or deleted, no stage ConfigMap is published, the progress message names it and the status policy is NonCompliant; empty and `upgrade` only curators are adopted (harness only) |
| Stale `upgradeType` | `stale.py` (stale curator not ours, ours and running, no `upgradeType`, minor two-stage, done at target) | A standalone curator with `upgradeType` set and no job running emits no curator, keeps the stage at `Channel` so pools are not paused, puts the reason in the progress `message` and makes `cluster-upgrade-curator-status` emit a `mustnothave`; a running or finished-at-target curator is left alone |
| Stalled stages | `stall.py` (standalone, hosted and ROSA with a hold or a closed window after the control plane stage, hosted and ROSA EUS hop boundary, running stage, never started) | Engines report `stalled`, `stalledSince` and `stalledPools` whatever the plan state is; a running stage or an upgrade that never started is not stalled; `stalledSince` is kept across evaluations; the planner-status alert is absent at 299 s, present at 300 s and also fires for a `Held` plan. Not tested live |
| Orphans (opt-out) | `orphan.py` (standalone ControlPlane with and without a running job, `done`, `Channel`, stage-only, plan returning in the grace period, hosted, ROSA, cluster with a plan) | Nothing happens before 600 s; after that the pools are released through a `NodePools` stage and the progress ConfigMap is removed; a running job delays the release and the planner-status alert fires at 3600 s; the released stage ConfigMap is removed after 86400 s; hosted and ROSA only lose the progress ConfigMap. Not tested live |
| Hub detection | `hub-renamed`, `paused`, `maxwave`, `unk` | The hub is found by the `local-cluster` label, not by name: a hub named differently is skipped and still carries the `paused` and `max-wave` controls |
| Status policies | `st-fail`, `st-overdue`, `sa-st-overdue`, `chainst` runs | Failed curator, `upgradeFailed`, overdue after the window, stuck stage, engine failure |
| ROSA HCP engine | `cap-*` (about 40 scenarios) | Channel first, offered gate, hop ordering, version gate by minor list, EUS hops, pool stage, pool settle delay, missing pools or mapping or CRDs, failed condition, channelGroup, stuck and not-offered detection |
| Bad input | `bad-input`, `bad-input-rosa`, `hub-paused-bad`, `hub-maxwave-bad`, `hub-ok`, `badinput.py` | Quotes, double quotes and newlines in free text annotations, invalid booleans (`True`, `yes`), non-numeric `wave`, `monitor-timeout` and `max-wave`, provider failure messages with quotes. The bad cluster is `Invalid` with a problem on the annotation, other clusters still get a plan, an invalid `paused` or `max-wave` on the hub pauses every plan, the status policies render and report it. Rendered YAML is checked, so a value that breaks the policy fails the run |
| Annotation keys | `keys.py` | The keys read by the planner, listed by the status policy and documented in the README are the same set |
| Parity | `parity.py` over 83 scenarios | The planner plus curator engine renders the same curator and stage objects as the previous combined policy (`bad 0`) |

## Defects Found by Testing

| ID | Symptom | Root cause | Fix |
|---|---|---|---|
| D1 | Failed curator, both policies Compliant | Failure not surfaced; channel sent although cluster lacks `desired.channels` | Channel only sent when different; condition-based job tracking; failed curator finding |
| D2 | Standalone pools never paused | MCE 5.0 / 2.17 curators ignore `upgradeType` on standalone | Version-agnostic pools policy and ConfigMap stage |
| D3 | Stage stuck when already at target | Curator launches no job at desired version | Treat control plane at target with no running job as finished |
| D4 | Bad pool name stalls silently | Admission policy blocks creating the pool | Lookup guard, missing-pool finding, stuck-stage finding |
| D5 | Direct 4.20.27 to 4.22.21 jump started | Typo in the annotation key was ignored and the engine did not validate EUS rules | Validation in the engine and status policy; unknown keys flagged |
| D6 | All health checks NonCompliant | `spec.desiredUpdate.version` empty | Health templates fall back to `status.desired.version` |
| D7 | `Provided version is not valid` | Target checked before channel applied | Channel first, wait for offered |
| D8 | Stage flips delayed up to 34 minutes | Hub controller starvation | Removed expensive policies; alerts and dashboard |
| D9 | Hosted EUS did nothing | Hosted curator has no EUS path | Policy-driven two-hop ControlPlane then NodePools |
| D10 | Hosted 5.0.1 upgrade looped | `ClusterVersionUpgradeable=False` blocks HyperShift | Pre-flight gate and finding |
| D11 | Stale leftover `intermediate-version` would fail the curator | Validation skipped after the cluster passed the intermediate | Marked invalid |
| D12 | Race: later wave could start on stale Done | Done computed from state not tied to the contract | Planner `planId` and engine `observedPlan` |
| D13 | ROSA upgrade never requested | CAPA validates against `spec.channelGroup` | Engine sets `channelGroup`; stuck detection after 15 minutes |
| D14 | Silent hold when OCM does not offer the target | Offered gate had no message | Progress message and Failed after 30 minutes (verified live in L24) |
| D15 | Standalone minor/major upgrade never started, no visible reason | Pre-flight expected `ClusterVersion` `Upgradeable=True`, but the CVO omits the condition when nothing blocks the upgrade, so the pools policy stayed NonCompliant and the curator was held | Expectation is emitted only when `Upgradeable=False`; progress message names the pools policy as the blocker (found and verified live in L25) |
| D16 | One cluster with a quote in a free text annotation (`wave-group`, `channel`, `upstream`, `node-pools`) or a provider failure message with a quote could stop the planner or the ROSA engine policy from rendering for every cluster | Values were written into single quoted YAML scalars unescaped | Values are written with `toJson`, and the planner validates the format of every free text annotation (found in review, harness only, not yet verified live) |
| D17 | `hold: "True"`, `force-upgrade: "yes"` and a mistyped hub `paused` were silently treated as false, so a hold or a pause did not hold | Boolean annotations were compared with `"true"` only | The planner requires `true` or `false`, an invalid per cluster value makes the contract `Invalid`, an invalid hub control pauses every plan (found in review, harness only, not yet verified live) |

## Not Tested

| Gap | State |
|---|---|
| ROSA EUS with a real intermediate hop | Not possible with the current OCM graph; harness only, plus the simulated two-stage in L21 |
| A ROSA cluster in a later wave than a standalone or hosted cluster | Harness only (`cap-waves`); live, the ROSA cluster was wave 1 (L24) |
| `force-two-stage` on a ROSA cluster | Rejected as invalid by the planner (harness `pl-engine-bad`); not exercised live |
| `paused` and `max-wave` annotations, window closed, overdue finding, unknown-key findings, default `node-pools` | Harness only; not exercised on a live hub (`hold` was used live, `node-pools` was always set) |
| Native standalone `upgradeType` on MCE 5.1 or later | Not tested (lab hub is 5.0); policy never sends it so it should not interfere |
| ARO HCP | Not implemented (CRDs exist only in the preview CAPZ component and have no upgrade logic) |
| Disconnected clusters | Not tested |
| Any ACM or MCE version other than 5.0 | Not tested; the Version Support table in the overview comes from reading release branch source only |
| Migration from the old `cluster-upgrade` policy names | Not tested; the old policies, PolicySet and PlacementBinding must be removed |
| Hub ServiceAccount `ClusterRole` limited to ConfigMap `cluster-upgrade-stage` (`resourceNames`, `get`, `list`, `watch`) | Not run. The dependency watches client implements a lookup by name as a list and watch with a `metadata.name` field selector, read from the source (v0.10.2). To check on a recreated lab hub with `oc auth can-i --as=system:serviceaccount:bry-tam-policies:cluster-upgrade-hub-serviceaccount`: configmaps `cluster-upgrade-stage` in a cluster namespace allowed, other ConfigMaps and Secrets denied, then confirm the `cluster-upgrade-pools` policy still evaluates |
| Replicated pools policy found by name suffix and `spec.policy-templates` content, with the hub policies (prod) and the pools policy (dev) from different environments and `copyPolicyMetadata: false` | Not run live. Name format `<root namespace>.cluster-upgrade-pools`, the label stripping and the unchanged `spec` are read from `governance-policy-propagator` source (`replication.go`); the generated policy template names were checked with the PolicyGenerator. Check on a recreated lab with `oc get policy -n <cluster> -o yaml`: the replicated pools policy must list `cluster-upgrade-pools-hold` in `spec.policy-templates` |
| Foreign ClusterCurator on a live hub | Not run |
| ROSA engine under its final name `rosa-hcp` | Not run live; every live ROSA run used the earlier name `capi` (annotation `engine: capi`, policy `cluster-upgrade-capi`), the rename was checked with the harness only |
| Done semantics for a cluster already at the desired version (standalone with older progress and no stage ConfigMap, hosted with every NodePool at target, ROSA with everything at target) | Harness only (`done.py`); not run live |
| Major upgrade from 4.23 to 5.0 | Harness only (`major.py`); live runs covered 4.22 to 5.0 (L25) |
| Retry of a failed upgrade through the policy | Deferred (review item 3.4); the manual reset runbook in `upgrade-curator/README.md` is the supported way and was not run live |
| Hosted ClusterCurator deleted after the `ControlPlane` stage | Harness only; NodePools behind `desired-version` request the `NodePools` stage again |
| Many clusters in one wave | Not tested; no concurrency cap exists by design |
| Released-stage pool rollout check (newest rendered `MachineConfig`, `observedGeneration`, machine counts, per-node current/desired config and state `Done`) | Harness only (`poolt.py`) and rendered against the live `bry` MCPs, `MachineConfig`s and nodes after run 2. Live runs 1 and 2 of the z-stream test (4.20.50 and 4.20.51) showed `done` published 1 to 2 minutes after the release while infra and workers rolled for another 20 to 25 minutes, even with the pool-level check deployed (the released policy reported Compliant the second the pools were unpaused, cause not found). The per-node check is the added guard. Not yet run live |

## Known Issues Observed

  - `cluster-health-eval` goes NonCompliant during upgrades: the `cluster-version-status` and `cluster-operator-status` templates flag Progressing, and between pausing pools and the start of the rollout (and after the control plane completes until pools settle) the gap is flagged.
  - `cluster-health-eval` is permanently NonCompliant on hosted clusters because the `node-status` template fails on nodes without the `machineconfiguration.openshift.io` annotations.
  - The status policy flaps NonCompliant for about 1 to 2 minutes when the cluster reports `MultipleErrors` at upgrade start.
  - Hosted curators relaunch short jobs when the curator spec changes, and run indefinitely if HyperShift is blocked.
  - ROSA upgrades are scheduled by OCM at least 6 minutes after the request and ACM never shows their status; only the CAPI conditions and the progress ConfigMap carry state, and a ROSA pools stage that is running but never finishes is not detected. A stage boundary that is not continued (control plane done, pools or EUS hop 2 not started) is reported as `stalled`, harness only.
  - ROSAControlPlane `status.availableUpgrades` can lag up to about 10 minutes behind a channel change, so the offered gate waits that long before requesting the version.
  - The ROSA offline token in `rosa-creds-secret` expires; CAPA then fails silently from the ACM point of view.
