#  HyperShift / Cluster API

## Description
Selects how the hub provisions hosted control planes. The policy sets the `hypershift`,
`hypershift-local-hosting`, `cluster-api` and `cluster-api-provider-aws` components in the
`MultiClusterEngine` from a single label on the hub `ManagedCluster`. By default HyperShift is enabled.
Setting the label `mce-capi: enabled` switches the hub to Cluster API (CAPI) with the AWS provider
(CAPA), which manages ROSA hosted control planes.

## Dependencies
  - `acm-placements` for the `ft-acm-hub--active` feature-flag placement

## Details
ACM Minimal Version: 2.17

Documentation: [latest](https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_management_for_kubernetes/)

Notes:
  - Deployed to the hub using the `ft-acm-hub--active` feature-flag placement
  - The label `mce-capi` is read from the hub `ManagedCluster` (`local-cluster`), the default when it is missing is `disabled`
  - The two modes are exclusive:

    | `mce-capi` label | `hypershift` | `hypershift-local-hosting` | `cluster-api` | `cluster-api-provider-aws` |
    |------------------|--------------|----------------------------|---------------|----------------------------|
    | not set or any other value | enabled | enabled | disabled | disabled |
    | `enabled`        | disabled     | disabled                   | enabled       | enabled                    |

  - Switching modes does not remove hosted clusters that already exist. Disabling `hypershift` while `HostedCluster` resources exist leaves those clusters without a controller, so move the label only on a hub that has no hosted clusters of the other type
  - ROSA hosted control plane upgrades on a Cluster API hub are handled by the `engine: rosa-hcp` of the [cluster upgrade policies](../../cluster-upgrades/upgrade-rosa-hcp/)

## Implementation Details
A single `ConfigurationPolicy` merges the component list into the `multiclusterengine` singleton
(`musthave`, only the four named components are touched, other components keep their setting).

The enabled value of each component is computed by a hub template from the `mce-capi` label of the
`ManagedCluster` the policy is placed on (`$.ManagedClusterLabels`). The `hypershift` components
are enabled when the label is not `enabled`, the `cluster-api` components when it is `enabled`.
The comparison result is converted to a boolean with `toRawJson | toBool` because the component
`enabled` field must be a boolean, not a string.
