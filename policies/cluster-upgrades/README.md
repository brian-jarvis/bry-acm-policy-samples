#  Cluster Upgrades

Upgrades opted-in managed clusters in waves and maintenance windows. One planner policy decides when each cluster may advance, and one upgrade engine per cluster type does the work.

## Description
Each cluster declares what it wants (target version, wave, maintenance window) as annotations on its `ManagedCluster`. The policies in this directory turn that into upgrades:

| Policy directory | Role |
|---|---|
| [`upgrade-planner`](./upgrade-planner/) | Validates the contract of every opted-in cluster, applies waves, windows, holds and global controls, and publishes one **plan** ConfigMap per cluster. Also reports invalid contracts, unknown annotation keys and failed or overdue upgrades. |
| [`upgrade-curator`](./upgrade-curator/) | Engine for clusters upgraded through a `ClusterCurator`: standalone (Hive or imported) clusters and HyperShift hosted clusters. Includes the `cluster-upgrade-pools` policy that holds worker pools on standalone clusters. |
| [`upgrade-rosa-hcp`](./upgrade-rosa-hcp/) | Engine for ROSA with hosted control planes (ROSA HCP) clusters managed through Cluster API (`ROSAControlPlane` and `ROSAMachinePool`). |

An engine never reads the cluster annotations and never decides about waves. It reads the plan, does the work when the plan says `go`, and reports its progress in a **progress** ConfigMap. The planner reads that progress to decide when a cluster is done and when the next wave may start. Adding another engine (for example ARO hosted control planes) means adding another directory that follows the same plan and progress contract.

No Ansible Automation Platform is required, the policies do not use ClusterCurator hooks or `overrideJob`.

### Plan and progress contract
Both ConfigMaps live in the namespace of the cluster on the hub and use flat string keys. Each has exactly one writer.

| ConfigMap | Written by | Label `cluster-upgrade.bry-tam.io/kind` | Content |
|---|---|---|---|
| `cluster-upgrade-plan` | planner | `plan` | The validated contract (`engine`, `desired`, `intermediate`, `channel`, `pools`, `force-upgrade`, `force-two-stage`, `monitor-timeout`, `upstream`, `acknowledge-version-gates`, `capi-namespace`, `capi-cluster-name`, `wave`, `wave-group`), the `planId`, the `state` with a `reason`, `since`, `go` (`true` or `false`) and `problems` (JSON map of annotation key to message). |
| `cluster-upgrade-progress` | the engine named in the plan | `progress` | `engine`, `observedPlan` (the `planId` the engine acted on), `phase` (`Idle`, `InProgress`, `Done` or `Failed`), `stage`, `failed`, `stalled`, `stalledSince`, `stalledPools`, `orphaned`, `orphanSince`, `message`, `since`. `orphaned` and `orphanSince` are only written by an engine when the cluster has no plan any more (see the engine READMEs). |

Plan `state` values: `Invalid`, `Held`, `Paused` (global pause, or the wave is above `max-wave`), `WaitingWindow`, `Unavailable` (cluster not `Available`), `Blocked` (a lower wave in the wave group is not done, the reason lists the clusters), `Ready` and `Done`. `go` is `true` only in `Ready`. A running upgrade is never stopped by a state change, `go` only controls whether an engine **advances** (starts a stage or a hop). When a state change leaves an upgrade between two stages (control plane finished and node pools not started, or EUS hop 1 finished and hop 2 not requested), the engine reports `stalled: 'true'` with `stalledSince`, and `cluster-upgrade-planner-status` turns it NonCompliant once it lasts 5 minutes, also for a `Held` plan. The `message` names the plan state and reason. Resolve it by releasing the plan (end the hold, open the window, raise `max-wave`), the engine then continues with the next stage.

A plan in `Ready` does not mean the upgrade started. `Ready` only means the planner allows it (the cluster is `Available` and no hold, pause, window, wave or contract problem applies). The engine can still wait, for example because the target version is not offered by the channel (hosted clusters), the channel is not reported yet, a `ClusterCurator` the policy does not own exists or the pools policy is not Compliant. Read the `message` of the `cluster-upgrade-progress` ConfigMap in the cluster namespace (`phase: Idle`) for the reason. `cluster-upgrade-planner-status` turns NonCompliant when this lasts 10 minutes.

The `planId` is a hash of the contract (engine, versions, channel, pools, force flags, timeout, upstream, version gate and CAPI mapping). It does not include the window, wave or hold. A cluster counts as done when its progress says `phase: Done` for the current `planId`. A stale `Done` left from an earlier upgrade of the same cluster can therefore not release the next wave when a new round of annotations is applied. Two exceptions use the observed version (`ManagedClusterInfo` `status.distributionInfo.ocp.version == desired-version`): a cluster with no progress ConfigMap yet, and a standalone cluster (`curator` engine, not a HostedCluster) that is already at `desired-version` with progress that is `Done` or `Idle` (from any plan) and no `cluster-upgrade-stage` ConfigMap. The stage ConfigMap is the only memory of a control plane that is at the target while its workers are pending, so while it exists the cluster is not done. Hosted and ROSA engines report `Done` themselves when everything is already at the target and no earlier run is in flight (hosted: every NodePool reports `desired-version` and no curator job is running; ROSA: control plane and every pool at target and the progress is not another plan `InProgress`), so a cluster that is at the target but waits in a closed window does not block the higher waves.

The engines' own state (such as the standalone `cluster-upgrade-stage` ConfigMap) is internal to the engine and is documented in its directory.

### Cluster contract
Opt a cluster in with the label `cluster-upgrade.bry-tam.io/automated=true` on its `ManagedCluster`. Then set these annotations:

| Annotation (prefix `cluster-upgrade.bry-tam.io/`) | Required | Description |
|---|---|---|
| `acknowledge-version-gates` | no | `rosa-hcp` engine only. Comma separated minors whose version gate you acknowledge, for example `4.21` or `4.21,4.22` for an EUS path. The policy sets `versionGate: Acknowledge` on the `ROSAControlPlane` only for a hop whose target minor is listed, so an acknowledgement covers one upgrade and a leftover value does nothing for the next minor. `true` is rejected. A minor above the minor of `desired-version` or a malformed entry makes the contract invalid. Without it a minor upgrade waits until somebody acknowledges the gate. |
| `capi-cluster-name` | no | Name of the CAPI `Cluster`. Defaults to the ManagedCluster name. |
| `capi-namespace` | `rosa-hcp` engine | Namespace of the CAPI `Cluster` of this ManagedCluster. |
| `channel` | minor and EUS (curator engine) | Update channel, for example `stable-4.21` or `eus-4.22`. Optional for z-stream. Format `stable|fast|eus|candidate|nightly-x.y`. For the `rosa-hcp` engine the channel is optional and is set on the `ROSAControlPlane` before the version is requested. How the `curator` engine applies it is described in [`upgrade-curator`](./upgrade-curator/). |
| `desired-version` | yes | Target version, for example `4.21.12`. A version lower than the current version is invalid. A major upgrade is only valid from the last minors of the current major to the first minor of the next major: 4.22 or 4.23 to 5.0 (4.23 is expected to be the last 4.x minor). It is a normal two-stage minor upgrade and needs a `channel`. Other jumps across a major, such as 4.21 to 5.0 or 4.23 to 5.1, are invalid. The allowed source minors are one list (`$lastMinors`) at the top of the major check in `cluster-upgrade-plan.yml`, edit it when a new major appears. |
| `engine` | no | `curator` (default) or `rosa-hcp`. Selects the upgrade engine. |
| `force-two-stage` | no | `"true"` uses the two-stage flow for a z-stream upgrade. `curator` engine only, the `rosa-hcp` engine is always two-stage. Must be `true` or `false`. |
| `force-upgrade` | no | `"true"` adds the `upgrade-allow-not-recommended-versions` annotation to the ClusterCurator, which only sets ClusterVersion `spec.desiredUpdate.force: true`. That skips the update graph checks and the not recommended update warnings, so it is off by default and should only be used when you accept that risk. `curator` engine only. Must be `true` or `false`. |
| `hold` | no | `"true"` skips the cluster. A held cluster does not block later waves of its wave group. Must be `true` or `false`, any other value such as `True` or `yes` makes the contract invalid instead of being ignored. |
| `intermediate-version` | EUS only | Intermediate version for an EUS to EUS upgrade. Must be the current minor +1, and `desired-version` must be the intermediate minor +1. Requires the current minor to be even and an `eus-` channel. Also required when the target is more than one minor away. Not supported when the upgrade crosses a major version (there is no EUS upgrade into 5.0, and the 4.22 to 5.2 EUS path spans three releases, which ACM does not support yet). The EUS arithmetic is only checked before the intermediate hop, because the current minor changes during the upgrade. A leftover `intermediate-version` is invalid when the cluster is already on a higher minor than the intermediate version and has not reached `desired-version` (for example a z-stream after an EUS upgrade). Remove it. |
| `monitor-timeout` | no | Minutes the curator waits for an upgrade stage. Default `120`, `240` for EUS. Positive whole number. `curator` engine only. |
| `node-pools` | no | Comma separated pool names for the two-stage flow. `curator` engine: MachineConfigPool names (standalone) or NodePool names (hosted). When the annotation is not set the default is every MachineConfigPool except `master` on a standalone cluster, including custom pools such as `infra`, and every NodePool of the HostedCluster on a hosted cluster. Set the annotation to hold only some pools. `rosa-hcp` engine: `ROSAMachinePool` names (default all ROSAMachinePools of the CAPI cluster). `master` is rejected. All listed pools are held and released, or upgraded, together. |
| `upstream` | no | Update service URL, for a disconnected update service. An `http` or `https` URL without spaces or quotes. `curator` engine only. |
| `wave` | no | Non-negative integer of up to 4 digits, default `1`. Gaps are fine (`10`, `20`, `30`). A wave starts only when every lower wave in the same wave group is done. |
| `wave-group` | no | Name of up to 63 letters, digits, `.`, `_` and `-`, default `default`. Waves are only ordered against clusters in the same wave group, for example one group per environment or application team. Leading and trailing spaces are ignored. The engine does not matter, clusters of different engines can share a wave group. |
| `window-end` | yes | RFC3339 time when the window closes. Must be after `window-start`. |
| `window-start` | yes | RFC3339 time when the maintenance window opens, for example `2026-12-05T22:00:00+01:00`. |

Pool and CAPI names must be lowercase DNS names. A value that does not match is reported as a problem on that annotation and the cluster stays `Invalid`, so one mistyped annotation never affects other clusters.

All clusters in an eligible wave start in parallel. There is no concurrency cap, size the waves instead.

A cluster is eligible (`Ready`) when its contract is valid, it is `Available`, the maintenance window is open, it is not held, and all lower waves in its wave group are done. An invalid cluster blocks later waves of its wave group until it is fixed or held. A cluster whose `desired-version` already equals its current version counts as done, so a cluster that was left out of a later upgrade round does not hold back the others. The gate looks at the current state, it does not check that earlier waves moved to the same version.

### Global controls
Set these annotations on the hub ManagedCluster, the one ACM labels `local-cluster` (its name does not matter, prefix `cluster-upgrade.bry-tam.io/`):

| Annotation | Description |
|---|---|
| `max-wave` | Non-negative integer. Waves above this number are not started, in every wave group. Raise it to release the next wave. |
| `paused` | `"true"` stops the policy from starting any new stage on any cluster. Must be `true` or `false`. |

A global control the planner cannot read (`paused` other than `true` or `false`, `max-wave` that is not a non-negative integer) pauses every plan with a reason that says so, and `cluster-upgrade-planner-status` reports it on the hub ManagedCluster. A mistyped control must not release upgrades.

## Dependencies
- `acm-placements` for the `env-bound-hub-placement` and `env-bound-standalone-placement` placements
- `cluster-health` (optional), its MachineConfigPool and node checks tolerate paused pools while an upgrade is in progress

## Details
ACM Minimal Version: 2.12 for standalone clusters, later for hosted and ROSA clusters, see Version Support below. Only ACM 5.0 was tested, see [TESTING.md](./TESTING.md).
Documentation: [Cluster upgrade introduction](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html/clusters/cluster_mce_overview#upgrading-your-cluster) (the console flow, the `ClusterCurator` resource the engines use is the same mechanism) and [Using the ClusterCurator for Extended Update Support (EUS) upgrades](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.14/html-single/clusters/index#eus-upgrades) (ACM 2.14 guide, the anchor was not found in the 2.16 guide)

Notes:
  - [TESTING.md](./TESTING.md) is the record of what was tested live and in the local harness, the defects found and what is not tested.
  - Hosted control plane clusters are supported by the curator engine only when the hub is the HyperShift hosting cluster. A hosted cluster on a separate hosting cluster is not supported and would be treated as a standalone cluster. Supporting it could be a future enhancement, see the [curator engine](./upgrade-curator/README.md).
  - The hub, the ManagedCluster labelled `local-cluster`, is never upgraded by these policies. It is excluded with the label selector `local-cluster!=true` in the ManagedCluster lookup, not by name.
  - Use `remediationAction: inform` on an engine policy for a dry run. The compliance message shows which objects would be changed.
  - Upgrading from the earlier single `cluster-upgrade` policy: remove the old `cluster-upgrade` and `cluster-upgrade-status` policies, the `cluster-upgrade` PolicySet and the `cluster-upgrade-binding` PlacementBinding. The curator engine keeps the `cluster-upgrade-stage` ConfigMaps, so an upgrade that is in flight continues, the planner and engine then publish their ConfigMaps on the first evaluation.
  - The curator engine only adopts an existing `ClusterCurator` of the cluster when it is empty or carries only `desiredCuration: upgrade` or the `upgrade` spec, with no job running. Any other curator (for example a Hive install curator with an `install` section) is left untouched, the upgrade does not start, the progress message names the curator, and `cluster-upgrade-curator-status` is NonCompliant until the curator is reviewed and deleted.
  - The engine does not retry a failed upgrade. Operators fix the cause and reset by hand, see the [failure and reset runbook](./upgrade-curator/README.md#failure-and-reset-runbook).
  - Policy compliance read by the engine (the pool rollout signal) is the replicated policy `<root policy namespace>.cluster-upgrade-pools` in the cluster namespace. The hub policies and the pools policy can come from different environments, and the environments remove custom labels (`copyPolicyMetadata: false`), so the policy is identified by its name suffix and by holding the ConfigurationPolicy `cluster-upgrade-pools-hold`. All matching policies must be Compliant.
  - Cluster health policies such as `cluster-version-status` and `cluster-operator-status` report `Progressing` during an upgrade and will be NonCompliant until it is done.

### Version Support

Only ACM/MCE 5.0 was tested. Every other row is expected behaviour from reading the source of the release branches of `config-policy-controller`, `go-template-utils`, `governance-policy-propagator`, `cluster-curator-controller`, `backplane-operator` and `cluster-api-provider-aws`. The MCE version is the channel the MultiClusterHub operator of that ACM release installs. A feature marked No is not just untested: the CRD or the policy engine of that release lacks something the policies need. Where a CRD lacks a field the API server prunes it, so a `ClusterCurator` or `ROSAControlPlane` would silently ignore it and the policy would report NonCompliant or behave as a single-stage upgrade.

| ACM | MCE | Planner, waves | Standalone z-stream, channel unchanged | Standalone channel change, minor, two-stage | Standalone EUS | Hosted z-stream | Hosted minor, two-stage, EUS, channel | ROSA HCP via CAPI |
|---|---|---|---|---|---|---|---|---|
| 2.12 to 2.14 | 2.7 to 2.9 | Expected | Expected | Expected | Expected | Expected | No | No |
| 2.15 | 2.10 | Expected | Expected | Expected | Expected | Expected | No | Expected without the `channel` annotation |
| 2.16 | 2.11 | Expected | Expected | Expected | Expected | Expected | Expected | Expected without the `channel` annotation |
| 2.17 | 2.17 | Expected | Expected | Expected | Expected | Expected | Expected | Expected |
| 5.0 | 5.0 | Tested | Tested | Tested | Tested | Tested | Tested | Tested |
| 5.1 | 5.1 | Expected | Expected | Expected | Expected | Expected | Expected | Expected |

The MCE 2.12 release was renumbered to 2.17 to line up with the ACM version, see [KB 7142379](https://access.redhat.com/kb/7142379). Some release notes still say MCE 2.12 for ACM 2.17; this table uses 2.17, which is also the operator channel name.

What sets each limit:
  - **Releases before ACM 2.12 are not covered**: the table starts at 2.12 because the spoke policy `cluster-upgrade-pools` needs it (next bullet) and the standalone EUS path is only dependable from there. The planner itself needs `lookup` with a label selector (`go-template-utils` 3.2, first used by `config-policy-controller` 2.8).
  - **Standalone channel change, minor and two-stage, ACM 2.12**: the spoke policy `cluster-upgrade-pools` reads the stage ConfigMap on the hub with `hubTemplateOptions.serviceAccountName`, which the propagator supports from 2.12. Before that a hub template `lookup` can only read the policy's own namespace. A z-stream upgrade that keeps the channel needs no spoke policy.
  - **Standalone EUS**: `intermediateUpdate`, the EUS code path and the `admin-acks` handling are in the curator from MCE 2.6, so they are present in every row. EUS is a two-stage upgrade, so it also needs the spoke policy and therefore ACM 2.12.
  - **Hosted, ACM 2.16**: the curator upgrades a HostedCluster and all its NodePools together. Setting the channel through the curator, `upgradeType` and `nodePoolNames` first appear in MCE 2.11 (ACM 2.16). Before that a minor, EUS or `force-two-stage` request cannot run in two stages.
  - **ROSA HCP via CAPI, ACM 2.15 and 2.17**: the `cluster-api` and `cluster-api-provider-aws` components are in MCE 2.8 (ACM 2.13). The `cluster-api-provider-aws` fork has no branch for MCE 2.8 and 2.9, so those could not be read and ACM 2.13 and 2.14 are shown as No. The `ROSAControlPlane` and `ROSAMachinePool` CRDs with `versionGate`, `channelGroup` and `availableUpgrades` are in MCE 2.10 (ACM 2.15). `spec.channel` and `status.availableChannels` only exist from MCE 2.17, so on ACM 2.15 and 2.16 leave the `channel` annotation unset. The channel group then stays as provisioned.
  - **ACM 2.17 against 5.0**: the 2.17 curator code has the same upgrade logic, including no job when the cluster is already at the target version. The 5.0 branch adds fixes for panics on a null `availableUpdates`, an empty or partial ManagedClusterView and an unpopulated ManagedClusterInfo, which 2.17 may not have yet.
  - **ACM 5.1**: the curator pauses and releases pools natively for standalone clusters when `upgradeType` is set. These policies never send it, so they should not interfere. This was not tested.
