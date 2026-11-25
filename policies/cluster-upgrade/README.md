#  Cluster Upgrade

Upgrades opted-in managed clusters in waves and maintenance windows by creating ClusterCurators on the hub.

## Description
The `cluster-upgrade` policy runs on the hub and creates one `ClusterCurator` per opted-in `ManagedCluster`. Each cluster declares what it wants (target version, wave, maintenance window) as annotations on its `ManagedCluster`. The policy decides when the upgrade may start and which stage runs.

The `cluster-upgrade-status` policy is the inform companion. It reports opted-in clusters that have an invalid upgrade contract, a failed upgrade, or an upgrade that did not finish inside its maintenance window.

Both standalone (Hive-provisioned or imported) and hosted (HyperShift) clusters are supported. No Ansible Automation Platform is required, the policy does not use ClusterCurator hooks or `overrideJob`.

Upgrade shapes:

| Shape | Trigger | Stages |
|---|---|---|
| z-stream | `desired-version` is in the same minor as the current version | Single stage, `upgradeType: ""`. Workers roll with the control plane. |
| minor | `desired-version` is a higher minor | Stage A `ControlPlane` (worker pools paused), then Stage B `NodePools` (pools released). |
| EUS to EUS | `intermediate-version` is set | Stage A `ControlPlane` with `intermediateUpdate` and `desiredUpdate`, then Stage B `NodePools`. |

Annotating `force-two-stage: "true"` makes a z-stream upgrade use the two stages as well.

## Dependencies
- `acm-placements` for the `env-bound-hub-placement` placement (the policy runs on the hub only)
- `cluster-health` (optional), its MachineConfigPool and node checks tolerate paused pools while an upgrade is in progress
- The `cluster-curator-controller` is part of ACM/MCE, nothing else needs to be installed

## Details
ACM Minimal Version: 2.12 (written and designed against ACM 5)
Documentation: [Upgrading managed clusters with ClusterCurator](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/)

Notes:
  - The policy only changes `ClusterCurator` objects. It never patches `ClusterVersion`, `HostedCluster`, `NodePool` or `MachineConfigPool` objects directly.
  - `local-cluster` (the hub) is never upgraded by this policy.
  - Use `remediationAction: inform` on the `cluster-upgrade` policy for a dry run. The compliance message shows which ClusterCurators would be created.

### Cluster contract
Opt a cluster in with the label `cluster-upgrade.bry-tam.io/automated=true` on its `ManagedCluster`. Then set these annotations:

| Annotation (prefix `cluster-upgrade.bry-tam.io/`) | Required | Description |
|---|---|---|
| `desired-version` | yes | Target version, for example `4.21.12`. A version lower than the current version is invalid. |
| `intermediate-version` | EUS only | Intermediate version for an EUS to EUS upgrade. Must be the current minor +1, and `desired-version` must be the intermediate minor +1. Requires the current minor to be even and an `eus-` channel. Also required when the target is more than one minor away. |
| `channel` | minor and EUS | Update channel, for example `stable-4.21` or `eus-4.22`. Optional for z-stream. It is only sent to the ClusterCurator when it differs from the cluster's current channel. The curator rejects a channel that is not in `ManagedClusterInfo` `status.distributionInfo.ocp.desired.channels` (`Provided channel is not valid`), so the cluster's update graph must advertise it. |
| `upstream` | no | Update service URL, for a disconnected update service. |
| `wave` | no | Integer, default `1`. A wave starts only when every lower wave is done. |
| `window-start` | yes | RFC3339 time when the maintenance window opens, for example `2026-12-05T22:00:00+01:00`. |
| `window-end` | yes | RFC3339 time when the window closes. Must be after `window-start`. |
| `node-pools` | no | Comma separated MachineConfigPool names (standalone) or NodePool names (hosted) for the two-stage flow. Defaults to `worker` (standalone) or all NodePools of the HostedCluster. `master` is rejected. |
| `monitor-timeout` | no | Minutes the curator waits for an upgrade stage. Default `120`, `240` for EUS. |
| `allow-not-recommended` | no | `"true"` adds the `upgrade-allow-not-recommended-versions` annotation to the ClusterCurator. |
| `hold` | no | `"true"` skips the cluster. A held cluster does not block later waves. |
| `force-two-stage` | no | `"true"` uses the two-stage flow for a z-stream upgrade. |

All clusters in an eligible wave start in parallel. There is no concurrency cap, size the waves instead.

A cluster is eligible when its contract is valid, it is `Available`, the maintenance window is open, it is not held, and all lower waves are done. An invalid cluster blocks later waves until it is fixed or held.

### Global controls
Set these annotations on the `local-cluster` ManagedCluster (prefix `cluster-upgrade.bry-tam.io/`):

| Annotation | Description |
|---|---|
| `paused` | `"true"` stops the policy from starting any new stage on any cluster. |
| `max-wave` | Integer. Waves above this number are not started. Raise it to release the next wave. |

## Implementation Details
- **cluster-upgrade / cluster-upgrade-curator**: a `ConfigurationPolicy` with `object-templates-raw` that is evaluated on the hub. The templates run on the managed side of the policy framework (the hub is `local-cluster`) so that `now` can be used for the window check. The ManagedClusters, ManagedClusterInfos, HostedClusters, NodePools, ClusterCurators and curator Jobs are read with `lookup`.
  - The ClusterCurator is named after the cluster. For standalone clusters it lives in the cluster namespace, for hosted clusters in the HostedCluster namespace (a ClusterCurator for a HostedCluster must have the HostedCluster name and namespace).
  - The ClusterCurator is created with `musthave` because the controller writes `spec.curatorJob`. It carries the label `cluster-upgrade.bry-tam.io/managed-by: cluster-upgrade`.
  - The stage is derived from the cluster state. Control plane done is `ManagedClusterInfo` `status.distributionInfo.ocp.version == desired-version`. The existing ClusterCurator remembers which stage ran. The controller clears `spec.curatorJob` when a job ends, pass or fail, so job progress is read from the `clustercurator-job` condition: `status True` + `Job_has_finished` is finished, `status True` + `Job_failed` is failed, `status False` (or a set `spec.curatorJob`) is running. Stage B is finished when the Stage B curator exists and that condition is finished. While the Stage A job is running the policy waits before it moves to Stage B.
  - A ClusterCurator does not allow `intermediateUpdate` to be changed or removed. When the intermediate version changes, or EUS Stage A is done and Stage B needs it removed, the policy deletes the curator it created (`mustnothave`) and recreates it on the next evaluation.
  - A job already running is not stopped when the window closes. The curator Job continues. The window only controls when a stage is started.
- **cluster-upgrade-status / cluster-upgrade-status-eval**: an inform `ConfigurationPolicy`. It emits `musthave` expectations that cannot be met, so the NonCompliant message points at the broken annotation, the failed ClusterCurator (expects the `clustercurator-job` condition reason `Job_has_finished`, found `Job_failed`), or the overdue cluster. It repeats the derivation logic of `cluster-curator.yml`, keep the two files in sync.

### Limitations and things to verify
  - A failed or stuck ClusterCurator is not retried by this policy, because identical specs do nothing. Change the spec (for example, bump `monitor-timeout`) or delete the curator after fixing the cause.
  - An existing ClusterCurator named after the cluster, such as the Hive install curator, is adopted and updated by this policy.
  - The `config-policy-controller` needs permission to read and write ClusterCurators and, for hosted clusters, to read HostedClusters, NodePools and Jobs. Grant it with a `ClusterRole` if the lookups return nothing.
  - Cluster health policies such as `cluster-version-status` and `cluster-operator-status` report `Progressing` during an upgrade and will be NonCompliant until it is done.
  - The template logic was tested with a local template harness. Verify these against a live ACM 5 hub: the stale finished condition right after the Stage A to Stage B spec change (the controller relaunches within seconds), removing `intermediateUpdate` in the reset, the ClusterCurator status conditions, the evaluation interval for the window check, and the hosted `intermediateUpdate` flow.
