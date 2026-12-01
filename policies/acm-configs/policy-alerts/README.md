#  ACM Policy Prometheus Alerts

## Description
Creates a `PrometheusRule` on the hub that fires a `critical` alert for every ACM governance policy
that is non-compliant. Provides a simple, direct alternative to PolicyReport-based alerting.

A second policy, `acm-policy-controller-alerts`, creates a `PrometheusRule` on every cluster that fires
a `warning` alert when the `config-policy-controller` is starved, that is when ConfigurationPolicy
evaluations wait too long for a free worker.

## Dependencies
  - None

## Details
ACM Minimal Version: 2.12

Documentation: None

Notes:
  - Deployed to hub using the `ft-acm-hub--active` feature-flag placement
  - Requires the `open-cluster-management` namespace to have the `openshift.io/cluster-monitoring: 'true'` label
  - Alert fires after a policy has been non-compliant for 2 minutes
  - Templates are disabled on this policy (`disable-templates: "true"`) to avoid interpreting
    Prometheus expression syntax as ACM template expressions

## Implementation Details
The policy creates two resources:

**Namespace** — ensures `open-cluster-management` exists with `openshift.io/cluster-monitoring: 'true'`
so Prometheus scrapes the namespace for ACM metrics.

**PrometheusRule** — defines a `GovernanceNotCompliant` alert group with a single rule:

```
expr: policy_governance_info{type="root"} > 0
for: 2m
severity: critical
```

The `policy_governance_info` metric is exposed by ACM's governance framework. A value greater than
zero for a root policy indicates at least one managed cluster is non-compliant. The alert message
includes the policy namespace and name from the metric labels.

### Config policy controller starvation alerts

The `acm-policy-controller-alerts` policy creates the `open-cluster-management-policy-controller-alerts`
`PrometheusRule` in the `open-cluster-management-agent-addon` namespace. That namespace carries the
`openshift.io/cluster-monitoring: 'true'` label on every managed cluster (it is created by the
add-on framework), so the platform Prometheus loads the rule without any further configuration. The
policy is placed with `env-bound-placement` (hub and all managed clusters) because every
`config-policy-controller` has the same weakness. Alerts raised on managed clusters are forwarded to
the hub Alertmanager when ACM observability is enabled. To limit the alert to the hub, change the
policy set placement to `ft-acm-hub--active`.

The controller evaluates ConfigurationPolicies with a small, fixed number of workers (default 2) and a
shared client rate limit. A few expensive policies, for example ones that `lookup` every RoleBinding,
can keep every worker busy and delay all other policies. Compliance then goes stale and anything that
depends on timely evaluation is late. The cluster upgrade automation stalled for tens of minutes
between stages because of this.

| Alert | Severity | Fires when |
|-------|----------|------------|
| `ConfigPolicyControllerQueueBacklog` | warning | The queue depth is above zero while every worker is busy (`active_workers >= max_concurrent_reconciles`) for 15 minutes |
| `ConfigPolicyControllerQueueLatencyHigh` | warning | The 99th percentile queue wait is above 60 seconds for 10 minutes |

```
sum by (namespace, pod) (workqueue_depth{name="configuration-policy-controller"}) > 0
and on (namespace, pod) sum by (namespace, pod) (controller_runtime_active_workers{...})
>= on (namespace, pod) sum by (namespace, pod) (controller_runtime_max_concurrent_reconciles{...})
```

```
histogram_quantile(0.99, sum by (le, namespace, pod) (rate(workqueue_queue_duration_seconds_bucket{...}[10m]))) > 60
```

Notes:
  - The alerts are evaluated by the cluster-local Prometheus at its normal scrape interval, so they do
    not suffer from the coarse resolution of federated metrics
  - Thresholds are a starting point and should be tuned. A short burst of queueing when many
    policies are created at once is normal, which is why both rules have a `for` period. On a healthy
    hub the queue is empty and the p99 wait is a few seconds
  - Both rules use the metrics `workqueue_depth`, `workqueue_queue_duration_seconds`,
    `controller_runtime_active_workers` and `controller_runtime_max_concurrent_reconciles` exposed by
    the `ocm-config-policy-controller-metrics` ServiceMonitor that ACM already deploys
  - The `ACM policy controller performance` Perses dashboard (see `../perses-dashboards/`) shows which
    policies consume the evaluation time
  - Raising the evaluation concurrency of the add-on is the other lever. Check the ACM documentation of
    your version for the supported way to set it
