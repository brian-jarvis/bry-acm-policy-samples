#  Cluster Upgrade Curator Engine

Upgrades clusters through a hub `ClusterCurator`, for the plans published by the cluster upgrade planner.

## Description
The `cluster-upgrade-curator` policy runs on the hub. It reads the `cluster-upgrade-plan` ConfigMaps whose `engine` is `curator` (the default engine), and for each plan that is `Ready` it creates or updates the `ClusterCurator` of the cluster. Waves, windows, holds and the validation of the contract belong to the [planner](../upgrade-planner/), see the [contract](../README.md#cluster-contract). The engine reports its progress in the `cluster-upgrade-progress` ConfigMap, whether or not the plan says `go`.

The `cluster-upgrade-pools` policy runs on the managed clusters. For standalone clusters it holds the worker MachineConfigPools while the control plane upgrades, releases them afterwards, and sets and restores the update channel. This is what gives standalone clusters a two-stage upgrade on every ACM/MCE version (see [Version support](#version-support)).

The `cluster-upgrade-curator-status` policy is the inform companion. It reports clusters where the hub reports the upgrade as failed, and standalone clusters that wait in the `ControlPlane` stage for the node pools policy.

Both standalone (Hive-provisioned or imported) and hosted (HyperShift) clusters are supported.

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
- `upgrade-planner`, which publishes the plans this engine acts on
- `acm-placements` for the `env-bound-hub-placement` (hub policies) and `env-bound-nohub-placement` (`cluster-upgrade-pools`) placements
- `cluster-health` (optional), its MachineConfigPool and node checks tolerate paused pools while an upgrade is in progress
- The `cluster-curator-controller` is part of ACM/MCE, nothing else needs to be installed

## Details
ACM Minimal Version: 2.12 (written and designed against ACM 5)
Documentation: [Upgrading managed clusters with ClusterCurator](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/)

Notes:
  - The hub policy only changes `ClusterCurator` objects, the `cluster-upgrade-stage` ConfigMaps and the `cluster-upgrade-progress` ConfigMaps. Only the `cluster-upgrade-pools` policy touches `MachineConfigPool` objects, and the `ClusterVersion` channel, on the managed clusters.
  - `cluster-upgrade-pools` needs a hub `ServiceAccount` with read access to ConfigMaps (`hub-template-auth/`). It is deployed with the policy.
  - Use `remediationAction: inform` on the `cluster-upgrade-curator` policy for a dry run. The compliance message shows which ClusterCurators would be created.

## Implementation Details
- **cluster-upgrade-curator / cluster-upgrade-curator**: a `ConfigurationPolicy` with `object-templates-raw` that is evaluated on the hub. It ranges over the plan ConfigMaps (label `cluster-upgrade.bry-tam.io/kind=plan`), skips plans of other engines and `Invalid` plans, and reads ManagedClusterInfos, HostedClusters, NodePools and ClusterCurators with `lookup`. The cluster is the namespace of the plan.
  - The ClusterCurator is named after the cluster. For standalone clusters it lives in the cluster namespace, for hosted clusters in the HostedCluster namespace (a ClusterCurator for a HostedCluster must have the HostedCluster name and namespace).
  - The ClusterCurator is created with `musthave` because the controller writes `spec.curatorJob`. It carries the label `cluster-upgrade.bry-tam.io/managed-by: cluster-upgrade`.
  - Control plane done is `ManagedClusterInfo` `status.distributionInfo.ocp.version == desired-version`. The controller clears `spec.curatorJob` when a job ends, pass or fail, so job progress is read from the `clustercurator-job` condition: `status True` + `Job_has_finished` is finished, `status True` + `Job_failed` is failed, `status False` (or a set `spec.curatorJob`) is running.
  - Stage changes, curator changes and the `cluster-upgrade-stage` stage ConfigMap are only written while the plan says `go`. The `done` stage and the progress ConfigMap are published always.
  - **Progress**: `phase: Done` when the upgrade is complete (including `done` stage for standalone two-stage clusters and a finished `NodePools` curator for hosted clusters), `Failed` when the curator for the desired version reports `Job_failed`, `InProgress` while a job runs or a stage is published, otherwise `Idle`.
  - **Standalone channel and offered gate** (z-stream, minor): when the plan `channel` differs from the channel in `ManagedClusterInfo`, the engine publishes the `Channel` stage and `cluster-upgrade-pools` sets the `ClusterVersion` channel. The curator is only created when the channel matches and `desired-version` is listed in `ManagedClusterInfo` `status.distributionInfo.ocp.availableUpdates`, the curator rejects a version the channel does not offer (`Provided version is not valid`). A minor upgrade stays in the `Channel` stage, with the pools not yet paused, until the gate opens. `force-upgrade: "true"` skips the offered check but not the channel. EUS (`intermediate-version` set) skips both, the EUS curator path ignores the channel and the update graph. The standalone curator never carries a `channel`. Hosted clusters skip both gates and still get the `channel` through the ClusterCurator, only when it differs from the current channel; the curator rejects a channel that is not in `ManagedClusterInfo` `status.distributionInfo.ocp.desired.channels` (`Provided channel is not valid`). A target that is only a conditional (not recommended) update is never listed, use `force-upgrade` or the cluster stays waiting until the planner reports it overdue.
  - **Standalone two-stage**: the stage is remembered in the `cluster-upgrade-stage` ConfigMap (`data`: `stage` `Channel`, `ControlPlane`, `NodePools` or `done`, `desired`, `pools`, `channel`, `since`).
    - The `ControlPlane` stage is published first. The curator is created only when the ConfigMap has been at that stage for 60 seconds and the replicated `cluster-upgrade-pools` policy of the cluster is `Compliant`, so the pools are paused before `ClusterVersion` is touched.
    - When the control plane is at the desired version and no curator job is running (finished, or never started because the controller skips a cluster that is already at the desired version), the `NodePools` stage is published and the curator is no longer emitted.
    - When the `NodePools` stage is 60 seconds old and the `cluster-upgrade-pools` policy is `Compliant` again (pools released and `Updated`), `done` is published.
    - The standalone EUS curator carries `intermediateUpdate` and `desiredUpdate` and a longer `monitorTimeout`. It is not reset between the two stages, because the standalone `NodePools` stage has no curator.
    - A curator the policy created is deleted (`mustnothave`) and recreated on the next evaluation when the controller would reject an in-place change, because `intermediateUpdate` cannot be modified. This happens when the `intermediate-version` differs from the one on the curator, when the curator has an `intermediateUpdate` and `desired-version` changed (for example a z-stream after an EUS upgrade), or when the curator carries the force annotation but `force-upgrade` is no longer set and no job is running.
  - **Hosted two-stage**: the existing ClusterCurator remembers which stage ran (`ControlPlane` then `NodePools`). The policy never sends `intermediateUpdate` for a hosted cluster. For EUS (`intermediate-version` set) the `ControlPlane` stage has two hops using the same curator: hop 1 sets `desiredUpdate` to the intermediate version, and once the control plane runs the intermediate version and the hop 1 job has ended, hop 2 changes `desiredUpdate` to `desired-version`. The `NodePools` stage then moves all node pools to the desired version in one step, they skip the intermediate release. A curator that still carries an `intermediateUpdate` from an older run is deleted (`mustnothave`) and recreated on the next evaluation.
  - **Upgradeable pre-flight check** (minor and major upgrades only, never z-stream): an operator that reports `Upgradeable=False`, such as `cloud-credential` in `Manual` mode without the `cloudcredential.openshift.io/upgradeable-to` annotation, blocks the upgrade, and the ClusterCurator does not report it.
    - **Hosted**: HyperShift refuses to apply a new release image while the `HostedCluster` condition `ClusterVersionUpgradeable` is `False`, but the curator patches the image and succeeds. It is then launched again and again because a hosted curator has no already-at-desired-version shortcut. The engine does not create the curator while the condition is `False` (a curator that is already running is left alone) and the progress message says why.
    - **Standalone**: the stage ConfigMap carries `check-upgradeable: 'true'` for a non-EUS, non-forced minor or major change. In the `ControlPlane` stage the `cluster-upgrade-pools-released` manifest expects `ClusterVersion` `Upgradeable=True` while the cluster is not progressing, but only when an `Upgradeable` condition exists with status `False`. The CVO leaves the condition out when nothing blocks the upgrade, and a missing condition counts as upgradeable. A `False` condition keeps the replicated pools policy NonCompliant, so the hub does not create the curator and the progress message says it is waiting for the pools policy. The pools are already paused at that point, release them by clearing the cause or by removing the cluster from the plan.
    - `force-upgrade: "true"` and EUS standalone upgrades skip the standalone check. The EUS path of the 5.0 curator forces every hop.
  - A job already running is not stopped when the window closes. The curator Job continues. The window only controls when a stage is started.
- **cluster-upgrade-pools / cluster-upgrade-pools-hold**: an enforce `ConfigurationPolicy` on the managed clusters. The stage, pools and channel are read from the hub ConfigMap with hub templates (`hubTemplateOptions.serviceAccountName`). The `ControlPlane` stage sets `spec.paused: true` on each listed `MachineConfigPool`. The `Channel` stage only sets the `ClusterVersion` `spec.channel` to the plan channel. The `NodePools` stage sets `spec.paused: false` and sets the `ClusterVersion` `spec.channel` to the plan channel. This restores the EUS channel because the ACM 2.17 and 5.0 EUS path sets `stable-<minor>` on its last hop. No stage or `done` means no objects, so the policy is Compliant. `master` is never touched.
  - A listed pool that does not exist on the cluster is skipped by the hold manifest, so a typo never creates a `MachineConfigPool`.
- **cluster-upgrade-pools / cluster-upgrade-pools-released**: the same policy also holds an inform manifest. In the `ControlPlane` and `NodePools` stages it expects every listed pool to exist, a missing pool makes the policy NonCompliant. In the `NodePools` stage it also expects the pools unpaused and `Updated=True`, `Updating=False`. The hub policy reads the compliance of the replicated policy as the signal that the pool rollout has finished. A missing pool keeps the policy NonCompliant, so the hub never starts the curator and the cluster fails safe.
- **cluster-upgrade-curator-status / cluster-upgrade-curator-status-eval**: an inform `ConfigurationPolicy`. It reports a `ManagedClusterInfo` that says the upgrade failed (expects `upgradeFailed: false`). For a standalone cluster that has waited in the `ControlPlane` stage for more than 10 minutes while the replicated `cluster-upgrade-pools` policy is not `Compliant`, it expects that policy to be `Compliant`, which surfaces a bad `node-pools` list or a pools policy that is not applying. A failed ClusterCurator is reported by the planner status policy through the progress ConfigMap. For a hosted cluster with a minor or major change that is waiting (no job running, no upgrade in progress) while the `HostedCluster` reports `ClusterVersionUpgradeable=False`, it expects that condition to be `True`, which makes the policy NonCompliant and shows the reason in the compliance message.

### Limitations and things to verify
  - A failed or stuck ClusterCurator is not retried by this policy, because identical specs do nothing. Change the spec (for example, bump `monitor-timeout`) or delete the curator after fixing the cause.
  - An existing ClusterCurator named after the cluster, such as the Hive install curator, is adopted and updated by this policy.
  - The `config-policy-controller` needs permission to read and write ClusterCurators and, for hosted clusters, to read HostedClusters and NodePools. Grant it with a `ClusterRole` if the lookups return nothing.
  - Cluster health policies such as `cluster-version-status` and `cluster-operator-status` report `Progressing` during an upgrade and will be NonCompliant until it is done. `cluster-health-eval` tolerates paused pools only while `ClusterVersion` is progressing, so the time between the `ControlPlane` and `NodePools` stages (pools still paused, nothing progressing) and the `NodePools` stage rollout show as NonCompliant. That is intended, it means a cluster is waiting for pool release.
  - The 60 second gates depend on periodic evaluation. The policy sets `evaluationInterval` to 1 minute when compliant. Stage changes are therefore not instant.
  - The EUS path of ACM 2.17 and MCE/ACM 5.0 sets `force: true` with an `ocp-release:<version>-multi` image, ignores `force-upgrade` (it always forces), needs registry access to `quay.io`, and requires continuous minors (current+1, current+2). It does not work for a disconnected cluster.
  - A standalone cluster with an older, pre-existing ClusterCurator that has `upgradeType` set (from a previous version of this policy) keeps that field. Delete the curator to clear it.
  - The template logic was tested with a local template harness, not the ACM engine. Verify these against a live hub: the hub `ServiceAccount` can read ConfigMaps and Policies through `lookup`, the replicated policy status is current when read, the MachineConfigPool `Updated` condition right after unpause, a `ConfigurationPolicy` with no objects is Compliant, the `ManagedClusterInfo` `availableUpdates` and `channel` refresh time after the `ClusterVersion` channel is changed (the gate waits for it), the stale finished condition right after the hosted `ControlPlane` to `NodePools` change, the hosted EUS hops (changing `desiredUpdate` on the finished curator starts a new job, and HyperShift allows the node pools to stay two minor versions behind the control plane during the hops).
