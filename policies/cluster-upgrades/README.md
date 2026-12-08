#  Cluster Upgrades

Upgrades opted-in managed clusters in waves and maintenance windows. One planner policy decides when each cluster may advance, and one upgrade engine per cluster type does the work.

## Description
Each cluster declares what it wants (target version, wave, maintenance window) as annotations on its `ManagedCluster`. The policies in this directory turn that into upgrades:

| Policy directory | Role |
|---|---|
| [`upgrade-planner`](./upgrade-planner/) | Validates the contract of every opted-in cluster, applies waves, windows, holds and global controls, and publishes one **plan** ConfigMap per cluster. Also reports invalid contracts, unknown annotation keys and failed or overdue upgrades. |
| [`upgrade-curator`](./upgrade-curator/) | Engine for clusters upgraded through a `ClusterCurator`: standalone (Hive or imported) clusters and HyperShift hosted clusters. Includes the `cluster-upgrade-pools` policy that holds worker pools on standalone clusters. |
| [`upgrade-capi`](./upgrade-capi/) | Engine for ROSA hosted control plane clusters managed through Cluster API (`ROSAControlPlane` and `ROSAMachinePool`). |

An engine never reads the cluster annotations and never decides about waves. It reads the plan, does the work when the plan says `go`, and reports its progress in a **progress** ConfigMap. The planner reads that progress to decide when a cluster is done and when the next wave may start. Adding another engine (for example ARO hosted control planes) means adding another directory that follows the same plan and progress contract.

No Ansible Automation Platform is required, the policies do not use ClusterCurator hooks or `overrideJob`.

### Plan and progress contract
Both ConfigMaps live in the namespace of the cluster on the hub and use flat string keys. Each has exactly one writer.

| ConfigMap | Written by | Label `cluster-upgrade.bry-tam.io/kind` | Content |
|---|---|---|---|
| `cluster-upgrade-plan` | planner | `plan` | The validated contract (`engine`, `desired`, `intermediate`, `channel`, `pools`, `force-upgrade`, `force-two-stage`, `monitor-timeout`, `upstream`, `acknowledge-version-gates`, `capi-namespace`, `capi-cluster-name`, `wave`, `wave-group`), the `planId`, the `state` with a `reason`, `since`, `go` (`true` or `false`) and `problems` (JSON map of annotation key to message). |
| `cluster-upgrade-progress` | the engine named in the plan | `progress` | `engine`, `observedPlan` (the `planId` the engine acted on), `phase` (`Idle`, `InProgress`, `Done` or `Failed`), `stage`, `failed`, `message`, `since`. |

Plan `state` values: `Invalid`, `Held`, `Paused` (global pause, or the wave is above `max-wave`), `WaitingWindow`, `Unavailable` (cluster not `Available`), `Blocked` (a lower wave in the wave group is not done, the reason lists the clusters), `Ready` and `Done`. `go` is `true` only in `Ready`. A running upgrade is never stopped by a state change, `go` only controls whether an engine **advances** (starts a stage or a hop).

The `planId` is a hash of the contract (engine, versions, channel, pools, force flags, timeout, upstream, version gate and CAPI mapping). It does not include the window, wave or hold. A cluster counts as done only when its progress says `phase: Done` for the current `planId`. A stale `Done` left from an earlier upgrade of the same cluster can therefore not release the next wave when a new round of annotations is applied. When a cluster has no progress ConfigMap yet, the planner falls back to `ManagedClusterInfo` `status.distributionInfo.ocp.version == desired-version`.

The engines' own state (such as the standalone `cluster-upgrade-stage` ConfigMap) is internal to the engine and is documented in its directory.

### Cluster contract
Opt a cluster in with the label `cluster-upgrade.bry-tam.io/automated=true` on its `ManagedCluster`. Then set these annotations:

| Annotation (prefix `cluster-upgrade.bry-tam.io/`) | Required | Description |
|---|---|---|
| `engine` | no | `curator` (default) or `capi`. Selects the upgrade engine. |
| `desired-version` | yes | Target version, for example `4.21.12`. A version lower than the current version is invalid. A major upgrade is only valid from the last minor of the current major to the first minor of the next major (currently 4.22 to 5.0). It is a normal two-stage minor upgrade and needs a `channel`. Other jumps across a major, such as 4.21 to 5.0 or 4.22 to 5.1, are invalid. |
| `intermediate-version` | EUS only | Intermediate version for an EUS to EUS upgrade. Must be the current minor +1, and `desired-version` must be the intermediate minor +1. Requires the current minor to be even and an `eus-` channel. Also required when the target is more than one minor away. Not supported when the upgrade crosses a major version (there is no EUS upgrade into 5.0, and the 4.22 to 5.2 EUS path spans three releases, which ACM does not support yet). The EUS arithmetic is only checked before the intermediate hop, because the current minor changes during the upgrade. A leftover `intermediate-version` is invalid when the cluster is already on a higher minor than the intermediate version and has not reached `desired-version` (for example a z-stream after an EUS upgrade). Remove it. |
| `channel` | minor and EUS (curator engine) | Update channel, for example `stable-4.21` or `eus-4.22`. Optional for z-stream. For the `capi` engine the channel is optional and is set on the `ROSAControlPlane` before the version is requested. How the `curator` engine applies it is described in [`upgrade-curator`](./upgrade-curator/). |
| `upstream` | no | Update service URL, for a disconnected update service. `curator` engine only. |
| `wave` | no | Non-negative integer, default `1`. Gaps are fine (`10`, `20`, `30`). A wave starts only when every lower wave in the same wave group is done. |
| `wave-group` | no | Free text name, default `default`. Waves are only ordered against clusters in the same wave group, for example one group per environment or application team. Leading and trailing spaces are ignored. The engine does not matter, clusters of different engines can share a wave group. |
| `window-start` | yes | RFC3339 time when the maintenance window opens, for example `2026-12-05T22:00:00+01:00`. |
| `window-end` | yes | RFC3339 time when the window closes. Must be after `window-start`. |
| `node-pools` | no | Comma separated pool names for the two-stage flow. `curator` engine: MachineConfigPool names (standalone, default `worker`) or NodePool names (hosted, default all NodePools of the HostedCluster). `capi` engine: `ROSAMachinePool` names (default all ROSAMachinePools of the CAPI cluster). `master` is rejected. All listed pools are held and released, or upgraded, together. |
| `monitor-timeout` | no | Minutes the curator waits for an upgrade stage. Default `120`, `240` for EUS. `curator` engine only. |
| `force-upgrade` | no | `"true"` adds the `upgrade-allow-not-recommended-versions` annotation to the ClusterCurator, which only sets ClusterVersion `spec.desiredUpdate.force: true`. That skips the update graph checks and the not recommended update warnings, so it is off by default and should only be used when you accept that risk. `curator` engine only. The old key `allow-not-recommended` was renamed, it is ignored and the planner status policy reports it until it is removed. |
| `hold` | no | `"true"` skips the cluster. A held cluster does not block later waves of its wave group. |
| `force-two-stage` | no | `"true"` uses the two-stage flow for a z-stream upgrade. `curator` engine only, the `capi` engine is always two-stage. |
| `capi-namespace` | `capi` engine | Namespace of the CAPI `Cluster` of this ManagedCluster. |
| `capi-cluster-name` | no | Name of the CAPI `Cluster`. Defaults to the ManagedCluster name. |
| `acknowledge-version-gates` | no | `capi` engine only. Comma separated minors whose version gate you acknowledge, for example `4.21` or `4.21,4.22` for an EUS path. The policy sets `versionGate: Acknowledge` on the `ROSAControlPlane` only for a hop whose target minor is listed, so an acknowledgement covers one upgrade and a leftover value does nothing for the next minor. `true` is rejected. A minor above the minor of `desired-version` or a malformed entry makes the contract invalid. Without it a minor upgrade waits until somebody acknowledges the gate. |

All clusters in an eligible wave start in parallel. There is no concurrency cap, size the waves instead.

A cluster is eligible (`Ready`) when its contract is valid, it is `Available`, the maintenance window is open, it is not held, and all lower waves in its wave group are done. An invalid cluster blocks later waves of its wave group until it is fixed or held. A cluster whose `desired-version` already equals its current version counts as done, so a cluster that was left out of a later upgrade round does not hold back the others. The gate looks at the current state, it does not check that earlier waves moved to the same version.

### Global controls
Set these annotations on the hub ManagedCluster, the one ACM labels `local-cluster` (its name does not matter, prefix `cluster-upgrade.bry-tam.io/`):

| Annotation | Description |
|---|---|
| `paused` | `"true"` stops the policy from starting any new stage on any cluster. |
| `max-wave` | Integer. Waves above this number are not started, in every wave group. Raise it to release the next wave. |

## Dependencies
- `acm-placements` for the `env-bound-hub-placement` and `env-bound-nohub-placement` placements
- `cluster-health` (optional), its MachineConfigPool and node checks tolerate paused pools while an upgrade is in progress

## Details
ACM Minimal Version: 2.12 (written and designed against ACM 5)
Documentation: [Upgrading managed clusters with ClusterCurator](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/)

Notes:
  - The hub, the ManagedCluster labelled `local-cluster`, is never upgraded by these policies. It is excluded with the label selector `local-cluster!=true` in the ManagedCluster lookup, not by name.
  - Use `remediationAction: inform` on an engine policy for a dry run. The compliance message shows which objects would be changed.
  - Upgrading from the earlier single `cluster-upgrade` policy: remove the old `cluster-upgrade` and `cluster-upgrade-status` policies, the `cluster-upgrade` PolicySet and the `cluster-upgrade-binding` PlacementBinding. The curator engine keeps the `cluster-upgrade-stage` ConfigMaps, so an upgrade that is in flight continues, the planner and engine then publish their ConfigMaps on the first evaluation.
  - Cluster health policies such as `cluster-version-status` and `cluster-operator-status` report `Progressing` during an upgrade and will be NonCompliant until it is done.
