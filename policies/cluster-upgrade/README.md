#  Cluster Upgrade

Upgrades opted-in managed clusters in waves and maintenance windows by creating ClusterCurators on the hub.

## Description
The `cluster-upgrade` policy runs on the hub and creates one `ClusterCurator` per opted-in `ManagedCluster`. Each cluster declares what it wants (target version, wave, maintenance window) as annotations on its `ManagedCluster`. The policy decides when the upgrade may start and which stage runs.

The `cluster-upgrade-pools` policy runs on the managed clusters. For standalone clusters it holds the worker MachineConfigPools while the control plane upgrades, releases them afterwards, and restores the update channel. This is what gives standalone clusters a two-stage upgrade on every ACM/MCE version (see [Version support](#version-support)).

The `cluster-upgrade-status` policy is the inform companion. It reports opted-in clusters that have an invalid upgrade contract, a failed upgrade, or an upgrade that did not finish inside its maintenance window. It also reports unknown `cluster-upgrade.bry-tam.io/` annotation and label keys on any ManagedCluster, because a mistyped key is otherwise ignored without any message.

Both standalone (Hive-provisioned or imported) and hosted (HyperShift) clusters are supported. No Ansible Automation Platform is required, the policy does not use ClusterCurator hooks or `overrideJob`.

Upgrade shapes:

| Shape | Trigger | Stages |
|---|---|---|
| z-stream | `desired-version` is in the same minor as the current version | Single stage. Workers roll with the control plane. |
| minor | `desired-version` is a higher minor | `ControlPlane` stage: control plane upgrade with the worker pools paused. `NodePools` stage: pools released. |
| EUS to EUS | `intermediate-version` is set | `ControlPlane` stage: control plane upgrade through the intermediate version to the desired version, pools paused. `NodePools` stage: pools released and the EUS channel restored. |

Annotating `force-two-stage: "true"` makes a z-stream upgrade use the two stages as well.

### Version support
The ClusterCurator `upgradeType` and `nodePoolNames` fields pause and release MachineConfigPools on standalone clusters only in MCE/ACM 5.1 and later. They are ignored for standalone clusters in ACM 2.17 and MCE/ACM 5.0, where the EUS to EUS path also never pauses pools and always ends on `stable-<minor>`.

To behave the same on every version, the policy does not use them for standalone clusters:

  - The ClusterCurator only upgrades the control plane. It never carries `upgradeType` or `nodePoolNames` for a standalone cluster.
  - The hub policy publishes the stage of each two-stage standalone cluster in a ConfigMap, `cluster-upgrade-stage`, in the cluster namespace on the hub.
  - The `cluster-upgrade-pools` policy reads that ConfigMap with hub templates and sets the channel (`Channel` stage), pauses the pools (`ControlPlane` stage), or releases them and restores the channel (`NodePools` stage). The stage names are the ClusterCurator `upgradeType` values of ACM 5.1.

Hosted clusters use the native ClusterCurator `ControlPlane` and `NodePools` upgrade types. The hosted curator has no EUS path (`intermediateUpdate` would run the standalone Hive code), so a hosted EUS upgrade is done as two `ControlPlane` hops followed by one `NodePools` stage.

## Dependencies
- `acm-placements` for the `env-bound-hub-placement` (hub policies) and `env-bound-nohub-placement` (`cluster-upgrade-pools`) placements
- `cluster-health` (optional), its MachineConfigPool and node checks tolerate paused pools while an upgrade is in progress
- The `cluster-curator-controller` is part of ACM/MCE, nothing else needs to be installed

## Details
ACM Minimal Version: 2.12 (written and designed against ACM 5)
Documentation: [Upgrading managed clusters with ClusterCurator](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/)

Notes:
  - The hub policy only changes `ClusterCurator` objects and the `cluster-upgrade-stage` ConfigMaps. Only the `cluster-upgrade-pools` policy touches `MachineConfigPool` objects, and the `ClusterVersion` channel, on the managed clusters.
  - `local-cluster` (the hub) is never upgraded by this policy.
  - `cluster-upgrade-pools` needs a hub `ServiceAccount` with read access to ConfigMaps (`hub-template-auth/`). It is deployed with the policy.
  - Use `remediationAction: inform` on the `cluster-upgrade` policy for a dry run. The compliance message shows which ClusterCurators would be created.

### Cluster contract
Opt a cluster in with the label `cluster-upgrade.bry-tam.io/automated=true` on its `ManagedCluster`. Then set these annotations:

| Annotation (prefix `cluster-upgrade.bry-tam.io/`) | Required | Description |
|---|---|---|
| `desired-version` | yes | Target version, for example `4.21.12`. A version lower than the current version is invalid. |
| `intermediate-version` | EUS only | Intermediate version for an EUS to EUS upgrade. Must be the current minor +1, and `desired-version` must be the intermediate minor +1. Requires the current minor to be even and an `eus-` channel. Also required when the target is more than one minor away. The `cluster-upgrade` policy enforces these rules, a cluster that breaks them is never acted on. The EUS arithmetic is only checked before the intermediate hop, because the current minor changes during the upgrade. A leftover `intermediate-version` is invalid when the cluster is already on a higher minor than the intermediate version and has not reached `desired-version` (for example a z-stream after an EUS upgrade). Remove it, the curator controller rejects such a request. |
| `channel` | minor and EUS | Update channel, for example `stable-4.21` or `eus-4.22`. Optional for z-stream. Also the channel restored after a standalone two-stage upgrade. For a standalone cluster the `cluster-upgrade-pools` policy sets it on the cluster `ClusterVersion` (`Channel` stage) before the curator is created, and the standalone curator never carries a `channel`. A hosted cluster still gets it through the ClusterCurator, only when it differs from the current channel; the curator rejects a channel that is not in `ManagedClusterInfo` `status.distributionInfo.ocp.desired.channels` (`Provided channel is not valid`). |
| `upstream` | no | Update service URL, for a disconnected update service. |
| `wave` | no | Non-negative integer, default `1`. Gaps are fine (`10`, `20`, `30`). A wave starts only when every lower wave in the same wave group is done. |
| `wave-group` | no | Free text name, default `default`. Waves are only ordered against clusters in the same wave group, for example one group per environment or application team. Leading and trailing spaces are ignored. |
| `window-start` | yes | RFC3339 time when the maintenance window opens, for example `2026-12-05T22:00:00+01:00`. |
| `window-end` | yes | RFC3339 time when the window closes. Must be after `window-start`. |
| `node-pools` | no | Comma separated MachineConfigPool names (standalone) or NodePool names (hosted) for the two-stage flow. Defaults to `worker` (standalone) or all NodePools of the HostedCluster. `master` is rejected. All listed pools are held and released together. |
| `monitor-timeout` | no | Minutes the curator waits for an upgrade stage. Default `120`, `240` for EUS. |
| `force-upgrade` | no | `"true"` adds the `upgrade-allow-not-recommended-versions` annotation to the ClusterCurator, which only sets ClusterVersion `spec.desiredUpdate.force: true`. That skips the update graph checks and the not recommended update warnings, so it is off by default and should only be used when you accept that risk. The old key `allow-not-recommended` was renamed, it is ignored and `cluster-upgrade-status` reports it until it is removed. When `force-upgrade` is off and an existing curator still carries the annotation, the curator is recreated before the next upgrade. |
| `hold` | no | `"true"` skips the cluster. A held cluster does not block later waves of its wave group. |
| `force-two-stage` | no | `"true"` uses the two-stage flow for a z-stream upgrade. |

All clusters in an eligible wave start in parallel. There is no concurrency cap, size the waves instead.

A cluster is eligible when its contract is valid (including the `intermediate-version` and `channel` rules above), it is `Available`, the maintenance window is open, it is not held, and all lower waves in its wave group are done. An invalid cluster blocks later waves of its wave group until it is fixed or held. A cluster whose `desired-version` already equals its current version counts as done, so a cluster that was left out of a later upgrade round does not hold back the others. The gate looks at the current state, it does not check that earlier waves moved to the same version.

### Global controls
Set these annotations on the `local-cluster` ManagedCluster (prefix `cluster-upgrade.bry-tam.io/`):

| Annotation | Description |
|---|---|
| `paused` | `"true"` stops the policy from starting any new stage on any cluster. |
| `max-wave` | Integer. Waves above this number are not started, in every wave group. Raise it to release the next wave. |

## Implementation Details
- **cluster-upgrade / cluster-upgrade-curator**: a `ConfigurationPolicy` with `object-templates-raw` that is evaluated on the hub. The templates run on the managed side of the policy framework (the hub is `local-cluster`) so that `now` can be used for the window check. The ManagedClusters, ManagedClusterInfos, HostedClusters, NodePools, ClusterCurators and curator Jobs are read with `lookup`.
  - The ClusterCurator is named after the cluster. For standalone clusters it lives in the cluster namespace, for hosted clusters in the HostedCluster namespace (a ClusterCurator for a HostedCluster must have the HostedCluster name and namespace).
  - The ClusterCurator is created with `musthave` because the controller writes `spec.curatorJob`. It carries the label `cluster-upgrade.bry-tam.io/managed-by: cluster-upgrade`.
  - Control plane done is `ManagedClusterInfo` `status.distributionInfo.ocp.version == desired-version`. The controller clears `spec.curatorJob` when a job ends, pass or fail, so job progress is read from the `clustercurator-job` condition: `status True` + `Job_has_finished` is finished, `status True` + `Job_failed` is failed, `status False` (or a set `spec.curatorJob`) is running.
  - **Standalone channel and offered gate** (z-stream, minor): when `channel` differs from the channel in `ManagedClusterInfo`, the hub publishes the `Channel` stage and `cluster-upgrade-pools` sets the `ClusterVersion` channel. The curator is only created when the channel matches and `desired-version` is listed in `ManagedClusterInfo` `status.distributionInfo.ocp.availableUpdates`, the curator rejects a version the channel does not offer (`Provided version is not valid`). A minor upgrade stays in the `Channel` stage, with the pools not yet paused, until the gate opens. `force-upgrade: "true"` skips the offered check but not the channel. EUS (`intermediate-version` set) skips both, the EUS curator path ignores the channel and the update graph. Hosted clusters skip both. A target that is only a conditional (not recommended) update is never listed, use `force-upgrade` or the cluster stays waiting until the overdue finding appears.
  - **Standalone two-stage**: the stage is remembered in the `cluster-upgrade-stage` ConfigMap (`data`: `stage` `Channel`, `ControlPlane`, `NodePools` or `done`, `desired`, `pools`, `channel`, `since`).
    - The `ControlPlane` stage is published first. The curator is created only when the ConfigMap has been at that stage for 60 seconds and the replicated `cluster-upgrade-pools` policy of the cluster is `Compliant`, so the pools are paused before `ClusterVersion` is touched.
    - When the control plane is at the desired version and no curator job is running (finished, or never started because the controller skips a cluster that is already at the desired version), the `NodePools` stage is published and the curator is no longer emitted.
    - When the `NodePools` stage is 60 seconds old and the `cluster-upgrade-pools` policy is `Compliant` again (pools released and `Updated`), `done` is published. The status policy expects `done` for a cluster that is past its window.
    - The standalone EUS curator carries `intermediateUpdate` and `desiredUpdate` and a longer `monitorTimeout`. It is not reset between the two stages, because the standalone `NodePools` stage has no curator.
    - A curator the policy created is deleted (`mustnothave`) and recreated on the next evaluation when the controller would reject an in-place change, because `intermediateUpdate` cannot be modified. This happens when the `intermediate-version` differs from the one on the curator, when the curator has an `intermediateUpdate` and `desired-version` changed (for example a z-stream after an EUS upgrade), or when the curator carries the force annotation but `force-upgrade` is no longer set and no job is running.
  - **Hosted two-stage**: the existing ClusterCurator remembers which stage ran (`ControlPlane` then `NodePools`). The policy never sends `intermediateUpdate` for a hosted cluster. For EUS (`intermediate-version` set) the `ControlPlane` stage has two hops using the same curator: hop 1 sets `desiredUpdate` to the intermediate version, and once the control plane runs the intermediate version and the hop 1 job has ended, hop 2 changes `desiredUpdate` to `desired-version`. The `NodePools` stage then moves all node pools to the desired version in one step, they skip the intermediate release. A curator that still carries an `intermediateUpdate` from an older run is deleted (`mustnothave`) and recreated on the next evaluation.
  - A job already running is not stopped when the window closes. The curator Job continues. The window only controls when a stage is started.
- **cluster-upgrade-pools / cluster-upgrade-pools-hold**: an enforce `ConfigurationPolicy` on the managed clusters. The stage, pools and channel are read from the hub ConfigMap with hub templates (`hubTemplateOptions.serviceAccountName`). The `ControlPlane` stage sets `spec.paused: true` on each listed `MachineConfigPool`. The `Channel` stage only sets the `ClusterVersion` `spec.channel` to the `channel` annotation. The `NodePools` stage sets `spec.paused: false` and sets the `ClusterVersion` `spec.channel` to the `channel` annotation. This restores the EUS channel because the ACM 2.17 and 5.0 EUS path sets `stable-<minor>` on its last hop. No stage or `done` means no objects, so the policy is Compliant. `master` is never touched.
  - A listed pool that does not exist on the cluster is skipped by the hold manifest, so a typo never creates a `MachineConfigPool`.
- **cluster-upgrade-pools / cluster-upgrade-pools-released**: the same policy also holds an inform manifest. In the `ControlPlane` and `NodePools` stages it expects every listed pool to exist, a missing pool makes the policy NonCompliant. In the `NodePools` stage it also expects the pools unpaused and `Updated=True`, `Updating=False`. The hub policy reads the compliance of the replicated policy as the signal that the pool rollout has finished. A missing pool keeps the policy NonCompliant, so the hub never starts the curator and the cluster fails safe.
- **cluster-upgrade-status / cluster-upgrade-status-eval**: an inform `ConfigurationPolicy`. It emits `musthave` expectations that cannot be met, so the NonCompliant message points at the broken annotation, an unknown key under the prefix (every ManagedCluster is checked, held or not opted in clusters too; the hub accepts only `paused` and `max-wave`, other clusters only the per-cluster keys and the `automated` label), the failed ClusterCurator (expects the `clustercurator-job` condition reason `Job_has_finished`, found `Job_failed`), or the overdue cluster. For a standalone cluster that has waited in the `ControlPlane` stage for more than 10 minutes while the replicated `cluster-upgrade-pools` policy is not `Compliant`, it expects that policy to be `Compliant`, which surfaces a bad `node-pools` list or a pools policy that is not applying. It repeats the derivation logic of `cluster-curator.yml`, keep the two files in sync.

### Limitations and things to verify
  - A failed or stuck ClusterCurator is not retried by this policy, because identical specs do nothing. Change the spec (for example, bump `monitor-timeout`) or delete the curator after fixing the cause.
  - An existing ClusterCurator named after the cluster, such as the Hive install curator, is adopted and updated by this policy.
  - The `config-policy-controller` needs permission to read and write ClusterCurators and, for hosted clusters, to read HostedClusters, NodePools and Jobs. Grant it with a `ClusterRole` if the lookups return nothing.
  - Cluster health policies such as `cluster-version-status` and `cluster-operator-status` report `Progressing` during an upgrade and will be NonCompliant until it is done. `cluster-health-eval` tolerates paused pools only while `ClusterVersion` is progressing, so the time between the `ControlPlane` and `NodePools` stages (pools still paused, nothing progressing) and the `NodePools` stage rollout show as NonCompliant. That is intended, it means a cluster is waiting for pool release.
  - The 60 second gates and the window check depend on periodic evaluation. The policy sets `evaluationInterval` to 1 minute when compliant. Stage changes are therefore not instant.
  - The EUS path of ACM 2.17 and MCE/ACM 5.0 sets `force: true` with an `ocp-release:<version>-multi` image, ignores `force-upgrade` (it always forces), needs registry access to `quay.io`, and requires continuous minors (current+1, current+2). It does not work for a disconnected cluster.
  - A standalone cluster with an older, pre-existing ClusterCurator that has `upgradeType` set (from a previous version of this policy) keeps that field. Delete the curator to clear it.
  - The template logic was tested with a local template harness, not the ACM engine. Verify these against a live hub: the hub `ServiceAccount` can read ConfigMaps and Policies through `lookup`, the replicated policy status is current when read, the MachineConfigPool `Updated` condition right after unpause, a `ConfigurationPolicy` with no objects is Compliant, the `ManagedClusterInfo` `availableUpdates` and `channel` refresh time after the `ClusterVersion` channel is changed (the gate waits for it), the stale finished condition right after the hosted `ControlPlane` to `NodePools` change, the hosted EUS hops (changing `desiredUpdate` on the finished curator starts a new job, and HyperShift allows the node pools to stay two minor versions behind the control plane during the hops).
