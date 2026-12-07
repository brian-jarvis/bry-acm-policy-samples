#  Cluster Upgrade CAPI Engine

Upgrades ROSA hosted control plane clusters that are managed through Cluster API, for the plans published by the cluster upgrade planner.

## Description
The `cluster-upgrade-capi` policy runs on the hub. It reads the `cluster-upgrade-plan` ConfigMaps whose `engine` is `capi` (set the annotation `cluster-upgrade.bry-tam.io/engine: capi` on the ManagedCluster) and, for each plan that is `Ready`, changes the `ROSAControlPlane` and `ROSAMachinePool` objects of the cluster. Waves, windows, holds and the validation of the contract belong to the [planner](../upgrade-planner/), see the [contract](../README.md#cluster-contract). The engine reports its progress in the `cluster-upgrade-progress` ConfigMap, whether or not the plan says `go`.

The CAPA provider schedules the upgrades with OpenShift Cluster Manager once `spec.version` changes. A ROSA upgrade is always two-stage, including z-stream, because the control plane and the machine pools have independent versions:

| Stage | What the policy does |
|---|---|
| `Channel` | When the plan has a `channel` that differs from `ROSAControlPlane` `spec.channel`, sets it first, together with `spec.channelGroup` set to the channel prefix (`fast` for `fast-4.19`). The provider applies `spec.channel` to OCM but validates the requested version against `spec.channelGroup`, so a version that only exists in another group is rejected every reconcile while the group still reads `stable` from provisioning. The provider then refreshes `status.availableUpgrades` for the new channel. |
| `ControlPlane` | Sets `ROSAControlPlane` `spec.version` to the target, once the target is listed in `status.availableUpgrades`. EUS: hop 1 targets `intermediate-version`, hop 2 targets `desired-version` once hop 1 has finished. Minor hops also set `versionGate: Acknowledge` when `acknowledge-version-gates` is `"true"`. |
| `Pools` | Sets `spec.version` of each `ROSAMachinePool` to `desired-version`. The pools skip the intermediate version, a machine pool may be two minor versions behind the control plane. |

## Dependencies
- `upgrade-planner`, which publishes the plans this engine acts on
- `acm-placements` for the `env-bound-hub-placement` placement
- The CAPI and CAPA components with the `ROSAControlPlane`, `ROSAMachinePool` and `Cluster` APIs on the hub

## Details
ACM Minimal Version: 2.15 (written against the upstream cluster-api-provider-aws API, not yet run against a ROSA cluster)
Documentation: [Cluster API Provider AWS, ROSA upgrades](https://cluster-api-aws.sigs.k8s.io/topics/rosa/upgrades)

Notes:
  - Annotations: `engine: capi`, `capi-namespace` (required), `capi-cluster-name` (optional, default the ManagedCluster name), `acknowledge-version-gates` (optional, minors such as `4.21`) and the common contract. `force-upgrade`, `force-two-stage` and `upstream` are not supported for this engine, the planner marks the contract invalid.
  - The planner reads the current version from `ManagedClusterInfo`. The ManagedCluster of a ROSA cluster must be imported and populate `status.distributionInfo.ocp.version`.
  - The policy never sets `versionGate: Acknowledge` unless the minor of the hop target is listed in `acknowledge-version-gates`, a comma separated list of minors, for example `"4.21"` or `"4.21,4.22"` for an EUS path. The acknowledgement is therefore tied to one upgrade: after 4.20 to 4.21 a leftover `"4.21"` does nothing for the next upgrade, which needs `"4.22"`. The old value `"true"` is rejected, the planner marks the contract invalid. The provider resets the gate to `WaitForAcknowledge` when the upgrade has finished, so the policy stops setting it once the hop version is reached.
  - Use `remediationAction: inform` for a dry run.

## Implementation Details
- **cluster-upgrade-capi / cluster-upgrade-capi-rosa**: a `ConfigurationPolicy` with `object-templates-raw` evaluated on the hub.
  - Mapping: ManagedCluster, then the CAPI `Cluster` in `capi-namespace` (`cluster.x-k8s.io/v1beta1`), then `spec.controlPlaneRef` to a `ROSAControlPlane` (`controlplane.cluster.x-k8s.io/v1beta2`). The `ROSAMachinePools` (`infrastructure.cluster.x-k8s.io/v1beta2`) are the ones with the label `cluster.x-k8s.io/cluster-name` set to the CAPI cluster name, or the names in the `node-pools` annotation. The ROSA types are only looked up when their CRDs exist.
  - The control plane is done when `status.version` equals `desired-version` and the `ROSAControlPlaneUpgrading` condition is not `True`. Only one control plane upgrade can be scheduled at a time, so a new `spec.version` is only requested when no upgrade is running (or the running one is already for the target) and `status.ready` is true.
  - The pools are done when every pool has `spec.version` equal to `desired-version` and no `RosaMachinePoolUpgrading` condition is `True`. The `ROSAMachinePool` has no `status.version`, and the condition can still read `False` right after `spec.version` changed, so the `Pools` stage must also be at least three minutes old (measured from the progress `since`).
  - **Progress**: `Done` when the control plane and pools are done (also when no ROSAMachinePools are found, the message then says that machine pools which are not managed through CAPA are not upgraded), `Failed` when the Cluster or ROSAControlPlane cannot be found, the control plane reports `status.failureMessage`, the `ROSAControlPlaneUpgrading` condition is `False` with reason `failed` while `spec.version` differs from `status.version`, a listed pool does not exist, the requested version has been in `spec.version` for 15 minutes while no upgrade is running and none has failed, or the target version (the intermediate version during hop 1) has not been listed in `status.availableUpgrades` for 30 minutes. The last case is how a request that the provider rejects only in the `capa-controller-manager` logs, such as a version it cannot validate, becomes visible. The time the idle request was first seen is kept in the progress ConfigMap keys `waitSince` and `waitTarget`, and the phase goes back to `InProgress` when the upgrade starts. While the target is not offered nothing is requested, the phase stays `InProgress` and its message names the target, the channel and the available upgrades, for example when the OCM upgrade graph has no path to the target, which is how an EUS upgrade through a minor that the ROSA `eus` graph does not contain shows up. The first time the target was seen unavailable is kept in the progress ConfigMap keys `offerSince` and `offerTarget`. Otherwise `InProgress` with the stage `Channel`, `ControlPlane` or `Pools`.
  - A failed cluster stays `Failed` and blocks later waves until it is fixed. The planner status policy reports it.

### Limitations and things to verify
  - There is very little visibility in ACM while a ROSA upgrade runs. The policy only changes `spec.version`. The provider then schedules the upgrade with OpenShift Cluster Manager, and it starts at some later point, at least six minutes after the request. The cluster owner receives a series of emails from OCM (scheduled, maintenance started, complete) for the control plane and again for each worker pool. The ACM console never shows the upgrade status.
  - The `ROSAControlPlane` and each `ROSAMachinePool` do carry the status in their conditions (`ROSAControlPlaneUpgrading` and `RosaMachinePoolUpgrading`, for example `status: 'True'`, `reason: pending`, `message: Upgrading to version 4.19.57`), but ACM does not surface it. Read it from the CAPI objects on the hub with `oc get rosacontrolplane,rosamachinepool -n <capi-namespace> -o yaml`.
  - The only ACM-side signals are the planner state and the `cluster-upgrade-progress` ConfigMap, which shows the phase and stage. Only `Failed` carries a message, so a healthy but slow upgrade looks the same as one that is waiting for its OCM maintenance window.
  - A stuck pools stage is not detected because a ROSAMachinePool has no `status.version` to compare with.
  - The templates were tested with a local harness against fake `Cluster`, `ROSAControlPlane` and `ROSAMachinePool` objects, not against ACM, CAPI or a ROSA cluster. Verify on a live hub: the ManagedCluster to CAPI `Cluster` mapping and the namespace of the `Cluster` for an imported ROSA cluster, that the `ManagedClusterInfo` of a ROSA cluster reports the OpenShift version, that the hub `config-policy-controller` can read and patch the CAPI objects (its ClusterRole is a wildcard upstream, so no extra RBAC is shipped), the pool label used for discovery, and the pool completion heuristic.
  - Machine pools that are not `ROSAMachinePool` objects are invisible to CAPA and are not upgraded by this policy. On a ROSA HCP cluster created through CAPI with `defaultMachinePoolSpec` (verified on a live cluster) the default pools are `ROSAMachinePool` objects (`workers-0`, `workers-1`, `workers-2`, one per availability zone), so they are upgraded. Pools created outside CAPI, for example directly with the `rosa` CLI, are not.
  - A GitOps tool or a ClusterTemplate that also manages `spec.version` on the `ROSAControlPlane` or `ROSAMachinePool` will fight this policy, configure it to ignore those fields.
  - The provider schedules the OCM upgrade at least six minutes after `spec.version` changes.
  - ARO hosted control planes are not covered yet. They are expected to use the same plan and progress contract with their own engine.
