import sys, json
P = "cluster-upgrade.bry-tam.io/"
def mc(name, cur, ann, avail=True, labels=None, channel=None, upd=None):
    l = {P+"automated": "true"}
    if labels: l.update(labels)
    return [
     {"apiVersion":"cluster.open-cluster-management.io/v1","kind":"ManagedCluster",
      "metadata":{"name":name,"labels":l,"annotations":{P+k:v for k,v in ann.items()}},
      "status":{"conditions":[{"type":"ManagedClusterConditionAvailable","status":"True" if avail else "False"}]}},
     {"apiVersion":"internal.open-cluster-management.io/v1beta1","kind":"ManagedClusterInfo",
      "metadata":{"name":name,"namespace":name},
      "status":{"distributionInfo":{"ocp":dict({"version":cur}, **({"channel":channel} if channel is not None else {}), **({"availableUpdates":upd} if upd is not None else {}))}}}]
def cc(name, ns, utype, desired, inter="", job=None, ours=True, cond=None):
    up={"desiredUpdate":desired,"upgradeType":utype}
    if inter: up["intermediateUpdate"]=inter
    spec={"desiredCuration":"upgrade","upgrade":up}
    if job: spec["curatorJob"]=job
    st={"conditions":[{"type":"clustercurator-job","status":"True" if cond!="run" else "False","reason":{"fin":"Job_has_finished","fail":"Job_failed","run":"Job_has_finished"}[cond]}]} if cond else {}
    return {"status":st,"apiVersion":"cluster.open-cluster-management.io/v1beta1","kind":"ClusterCurator",
            "metadata":{"name":name,"namespace":ns,"labels":{P+"managed-by":"cluster-upgrade"} if ours else {}},"spec":spec}
def job(ns,name,**st):
    return {"apiVersion":"batch/v1","kind":"Job","metadata":{"name":name,"namespace":ns},"status":st}
W = {"window-start":"2026-11-30T00:00:00Z","window-end":"2026-12-02T00:00:00Z"}
def A(**k):
    d=dict(W); d.update(k); return d
def cm(ns, stage, desired, since, pools="worker", channel=""):
    return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-stage","namespace":ns,"labels":{P+"managed-by":"cluster-upgrade"}},
            "data":{"stage":stage,"desired":desired,"since":since,"pools":pools,"channel":channel}}
def pol(ns, compliant="Compliant", root="bry-tam-policies-dev"):
    return {"apiVersion":"policy.open-cluster-management.io/v1","kind":"Policy",
            "metadata":{"name":root+".cluster-upgrade-pools","namespace":ns},"spec":{"policy-templates":[{"objectDefinition":{"apiVersion":"policy.open-cluster-management.io/v1","kind":"ConfigurationPolicy","metadata":{"name":"cluster-upgrade-pools-hold"}}}]},"status":{"compliant":compliant}}
def hosted(name, ns="clusters", up=None, hist=None):
    hc={"apiVersion":"hypershift.openshift.io/v1beta1","kind":"HostedCluster","metadata":{"name":name,"namespace":ns}}
    if up: hc["status"]={"conditions":[{"type":"ClusterVersionUpgradeable","status":up,"reason":"X","message":"cco"}],"version":{"history":[{"state":hist or "Completed","version":"x"}]}}
    return [{"apiVersion":"apiextensions.k8s.io/v1","kind":"CustomResourceDefinition","metadata":{"name":"hostedclusters.hypershift.openshift.io"}},
            hc,
            {"apiVersion":"hypershift.openshift.io/v1beta1","kind":"NodePool","metadata":{"name":name+"-np","namespace":ns},"spec":{"clusterName":name}}]

def capicrds():
    return [{"apiVersion":"apiextensions.k8s.io/v1","kind":"CustomResourceDefinition","metadata":{"name":"rosacontrolplanes.controlplane.cluster.x-k8s.io"}},
            {"apiVersion":"apiextensions.k8s.io/v1","kind":"CustomResourceDefinition","metadata":{"name":"rosamachinepools.infrastructure.cluster.x-k8s.io"}}]
def capicl(name, ns, cpname=None, kind="ROSAControlPlane"):
    return {"apiVersion":"cluster.x-k8s.io/v1beta1","kind":"Cluster","metadata":{"name":name,"namespace":ns},
            "spec":{"controlPlaneRef":{"kind":kind,"name":cpname or name}}}
def rosa(name, ns, spec_ver, status_ver, channel="", avail=None, upgrading=False, upfailed=False, ready=True, failure="", group="auto"):
    conds=[]
    if upgrading: conds.append({"type":"ROSAControlPlaneUpgrading","status":"True","reason":"scheduled"})
    elif upfailed: conds.append({"type":"ROSAControlPlaneUpgrading","status":"False","reason":"failed","message":"failed to schedule"})
    else: conds.append({"type":"ROSAControlPlaneUpgrading","status":"False","reason":"upgraded"})
    st={"version":status_ver,"availableUpgrades":avail or [],"ready":ready,"conditions":conds}
    if failure: st["failureMessage"]=failure
    spec={"version":spec_ver,"versionGate":"WaitForAcknowledge"}
    if channel: spec["channel"]=channel
    if group=="auto" and channel: group=channel.split("-")[0]
    if group and group!="auto": spec["channelGroup"]=group
    return {"apiVersion":"controlplane.cluster.x-k8s.io/v1beta2","kind":"ROSAControlPlane","metadata":{"name":name,"namespace":ns},"spec":spec,"status":st}
def rpool(name, ns, cluster, spec_ver, upgrading=False):
    return {"apiVersion":"infrastructure.cluster.x-k8s.io/v1beta2","kind":"ROSAMachinePool",
            "metadata":{"name":name,"namespace":ns,"labels":{"cluster.x-k8s.io/cluster-name":cluster}},"spec":{"version":spec_ver},
            "status":{"conditions":[{"type":"RosaMachinePoolUpgrading","status":"True" if upgrading else "False","reason":"x"}]}}
def capi(name, cur, ann, cp, pools=(), cl=True):
    a=dict(ann); a.setdefault("engine","rosa-hcp"); a.setdefault("capi-namespace","ns-"+name)
    r=mc(name,cur,A(**a),upd=[])+capicrds()
    if cl: r.append(capicl(name,"ns-"+name))
    if cp: r.append(cp)
    r+=list(pools)
    return r
OLD="2026-11-30T23:58:00Z"
YNG="2026-11-30T23:59:30Z"
MIN=dict(**{"desired-version":"4.21.12","channel":"stable-4.21"})
EUS={"desired-version":"4.22.30","intermediate-version":"4.21.12","channel":"eus-4.22","node-pools":"worker, infra"}
