#  Cluster Upgrade Planner

Validates the upgrade contract of opted-in clusters and publishes a plan for the upgrade engines.

## Description
The `cluster-upgrade-planner` policy runs on the hub. For every `ManagedCluster` with the label `cluster-upgrade.bry-tam.io/automated=true` it reads the `cluster-upgrade.bry-tam.io/` annotations (see the [contract](../README.md#cluster-contract)), validates them, and writes the `cluster-upgrade-plan` ConfigMap in the cluster namespace. The plan carries the contract, the `cluster-type` (`standalone`, `hypershift` for a hosted cluster, or `rosa-hcp`, informational), the `planId`, the `state` and `go`. It also removes the plan ConfigMap of clusters that are no longer opted in.

The `cluster-upgrade-planner-status` policy is the inform companion. It reports:
  - invalid contracts, as a `<message>` placeholder on the offending annotation
  - a `paused` or `max-wave` on the hub ManagedCluster that cannot be read, which pauses every plan
  - unknown `cluster-upgrade.bry-tam.io/` annotation and label keys on any ManagedCluster, because a mistyped key is otherwise ignored without any message
  - clusters whose engine reports `phase: Failed`
  - clusters whose plan is `Ready` (`go: 'true'`) but whose engine has not started the upgrade for 10 minutes and says why in the progress `message` (`phase: Idle`)
  - clusters that are still not done after `window-end`

## Dependencies
- `acm-placements` for the `env-bound-hub-placement` placement
- At least one upgrade engine: [`upgrade-curator`](../upgrade-curator/) or [`upgrade-rosa-hcp`](../upgrade-rosa-hcp/)

## Details
ACM Minimal Version: 2.12 (the planner itself needs 2.8 for `lookup` with a label selector, the supported range starts at 2.12). Only ACM 5.0 was tested, see Version Support in the [overview](../README.md) and [TESTING.md](../TESTING.md).
Documentation: [Cluster upgrade introduction](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.16/html/clusters/cluster_mce_overview#upgrading-your-cluster) (the console flow, the `ClusterCurator` resource the engines use is the same mechanism) and [Using the ClusterCurator for Extended Update Support (EUS) upgrades](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/2.14/html-single/clusters/index#eus-upgrades) (ACM 2.14 guide, the anchor was not found in the 2.16 guide)

Notes:
  - The planner only writes the plan ConfigMaps. It never touches a cluster or an upgrade object.
  - Wave, wave group and hold are always read from the ManagedCluster annotations, never from a ConfigMap.
  - The current version of every cluster, whatever its engine, is read from `ManagedClusterInfo` `status.distributionInfo.ocp.version`.

## Implementation Details
- **cluster-upgrade-planner / cluster-upgrade-planner-plan**: a `ConfigurationPolicy` with `object-templates-raw` evaluated on the hub. The templates run on the managed side of the policy framework (the hub, whatever its ManagedCluster is named) so that `now` can be used for the window check.
  - Pass 1 reads and validates one cluster at a time. The result is a `problems` dictionary (annotation key to message) and a state dictionary. The checks: valid `engine`, semver `desired-version` (not lower than the current version), semver `intermediate-version`, RFC3339 window with `window-end` after `window-start`, integer `wave`, no `master` in `node-pools`, the EUS rules (`intermediate-version` needs an `eus-` channel, current minor +1, intermediate minor +1, a stale intermediate version, more than one minor needs an intermediate version, a major upgrade only from the last minors of a major (4.22 or 4.23) to the first minor of the next major and without an intermediate version), a channel for minor changes (`curator` engine), and engine specific keys (`rosa-hcp` needs `capi-namespace` and does not support `force-upgrade`, `force-two-stage` or `upstream`; `curator` does not accept the `capi` keys).
  - A cluster is done when its progress ConfigMap says `phase: Done` for the current `planId`. Without a progress ConfigMap the current version must equal `desired-version`. A standalone `curator` cluster (not a HostedCluster) that is at `desired-version` with progress `Done` or `Idle` of any plan and no `cluster-upgrade-stage` ConfigMap is also done, so a plan change or a closed window cannot block the next waves of a cluster that needs nothing. Hosted and ROSA clusters are done only when their engine says so, the engines apply the same rule themselves.
  - Pass 2 computes the state in this order: `Invalid`, `Done`, `Held`, `Paused`, `WaitingWindow`, `Unavailable`, `Blocked`, `Ready`. `Blocked` lists the clusters of lower waves in the same wave group that are not held and not done. `since` only changes when the state or the `planId` changes.
  - The plan ConfigMap is `mustonlyhave`, so manual edits are reverted. The `mustnothave` entries for clusters that are not opted in are found by listing plan ConfigMaps with the `cluster-upgrade.bry-tam.io/kind=plan` label.
- **cluster-upgrade-planner-status / cluster-upgrade-planner-status-eval**: an inform `ConfigurationPolicy` that emits `musthave` expectations that cannot be met, so the NonCompliant message points at the problem. It reads the `problems` map from the plan instead of repeating the validation. An engine failure is reported by expecting the progress `failed` value to be `false`. An overdue cluster is reported by expecting the progress of the current `planId` to be `Done`. A stalled upgrade (the engine reports `stalled: 'true'` for the current `planId` for 5 minutes or more) is reported by expecting `stalled` to be `false`, this also covers `Held` plans, which are skipped by every other check. A plan that becomes `Invalid` while an upgrade is between two stages is not reported as stalled, the contract problem itself is reported. A plan that stays `Ready` while the engine does not start (progress `phase: Idle` with a `message` for the current `planId` for 10 minutes or more, for example the target is not offered by the channel of a hosted cluster, the channel is not reported yet, a foreign curator exists or the pools policy is not Compliant) is reported by expecting the progress `phase` to be `InProgress`, the message of the progress ConfigMap names the cause. An orphan marker (`orphaned: 'true'` for 1 hour or more, the engine could not clean up a cluster without a plan, for example because a curator job is still running) is reported by expecting `orphaned` to be `false`.

### Limitations
  - The templates were tested with a local harness and on a live ACM 5.0 hub, including `sha256sum` for the `planId` and the `mustonlyhave` ConfigMaps. See [TESTING.md](../TESTING.md).
  - A planner state change can take a few minutes to reach an engine. Every hop goes through one policy evaluation and the ConfigMap watch. The compliant `evaluationInterval` is 1 minute.
