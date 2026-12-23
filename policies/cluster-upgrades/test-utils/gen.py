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
def fcc(name, ns, spec, cond=None, ours=False):
    st={"conditions":[{"type":"clustercurator-job","status":"False" if cond=="run" else "True","reason":"Job_has_finished"}]} if cond else {}
    return {"status":st,"apiVersion":"cluster.open-cluster-management.io/v1beta1","kind":"ClusterCurator",
            "metadata":{"name":name,"namespace":ns,"labels":{P+"managed-by":"cluster-upgrade"} if ours else {}},"spec":spec}
def job(ns,name,**st):
    return {"apiVersion":"batch/v1","kind":"Job","metadata":{"name":name,"namespace":ns},"status":st}
W = {"window-start":"2026-11-30T00:00:00Z","window-end":"2026-12-02T00:00:00Z"}
def A(**k):
    d=dict(W); d.update(k); return d
def cm(ns, stage, desired, since, pools="worker", channel=""):
    return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-stage","namespace":ns},
            "data":{"stage":stage,"desired":desired,"since":since,"pools":pools,"channel":channel}}
def pol(ns, compliant="Compliant", root="bry-tam-policies-dev"):
    return {"apiVersion":"policy.open-cluster-management.io/v1","kind":"Policy",
            "metadata":{"name":root+".cluster-upgrade-pools","namespace":ns},"spec":{"policy-templates":[{"objectDefinition":{"apiVersion":"policy.open-cluster-management.io/v1","kind":"ConfigurationPolicy","metadata":{"name":"cluster-upgrade-pools-hold"}}}]},"status":{"compliant":compliant}}
def decoy(ns, compliant="Compliant", root="other-policies"):
    return {"apiVersion":"policy.open-cluster-management.io/v1","kind":"Policy",
            "metadata":{"name":root+".cluster-upgrade-pools","namespace":ns},"spec":{"policy-templates":[{"objectDefinition":{"apiVersion":"policy.open-cluster-management.io/v1","kind":"ConfigurationPolicy","metadata":{"name":"something-else"}}}]},"status":{"compliant":compliant}}
def hosted(name, ns="clusters", up=None, hist=None, npver=None, chan=None):
    hc={"apiVersion":"hypershift.openshift.io/v1beta1","kind":"HostedCluster","metadata":{"name":name,"namespace":ns}}
    if chan: hc["spec"]={"channel":chan}
    if up: hc["status"]={"conditions":[{"type":"ClusterVersionUpgradeable","status":up,"reason":"X","message":"cco"}],"version":{"history":[{"state":hist or "Completed","version":"x"}]}}
    return [{"apiVersion":"apiextensions.k8s.io/v1","kind":"CustomResourceDefinition","metadata":{"name":"hostedclusters.hypershift.openshift.io"}},
            hc,
            {"apiVersion":"hypershift.openshift.io/v1beta1","kind":"NodePool","metadata":{"name":name+"-np","namespace":ns},"spec":{"clusterName":name}, **({"status":{"version":npver}} if npver else {})}]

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
sc = sys.argv[1]
items=[]
if sc=="basic":
    items += mc("z1","4.20.45",A(**{"desired-version":"4.20.46"}))
    items += mc("m1","4.20.45",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items += mc("e1","4.20.45",A(**{"desired-version":"4.22.30","intermediate-version":"4.21.12","channel":"eus-4.22","node-pools":"worker, infra"}))
    items += mc("late","4.20.45",{"desired-version":"4.20.46","window-start":"2026-12-05T00:00:00Z","window-end":"2026-12-06T00:00:00Z"})
    items += mc("bad","4.20.45",A(**{"desired-version":"banana"}))
    items += mc("held","4.20.45",A(**{"desired-version":"4.20.46","hold":"true"}))
    items += mc("down","4.20.45",A(**{"desired-version":"4.20.46"}),avail=False)
elif sc=="waves":
    items += mc("w1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1"}))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
elif sc=="wg":
    items += mc("d1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1","wave-group":"dev"}))
    items += mc("d2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2","wave-group":"dev"}))
    items += mc("p1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1","wave-group":"prod"}))
    items += mc("p2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2","wave-group":" prod "}))
    items += mc("x2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
elif sc=="wg-done":
    items += mc("d1","4.20.46",A(**{"desired-version":"4.20.46","wave":"1","wave-group":"dev"}))
    items += mc("d2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2","wave-group":"dev"}))
    items += mc("p1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1","wave-group":"prod"}))
    items += mc("p2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2","wave-group":"prod"}))
elif sc=="waves-done":
    items += mc("w1","4.20.46",A(**{"desired-version":"4.20.46","wave":"1"}))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
elif sc=="stageB":
    items += mc("m1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items.append(cc("m1","m1","ControlPlane","4.21.12",cond="fin"))
elif sc=="stageWait":
    items += mc("m1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items.append(cc("m1","m1","ControlPlane","4.21.12",job="curator-job-x",cond="run"))
elif sc=="stageBrunning":
    items += mc("m1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items.append(cc("m1","m1","NodePools","4.21.12",job="curator-job-y",cond="run"))
elif sc=="done":
    items += mc("m1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items.append(cc("m1","m1","NodePools","4.21.12",cond="fin"))
elif sc=="eusB":
    items += mc("e1","4.22.30",A(**{"desired-version":"4.22.30","intermediate-version":"4.21.12","channel":"eus-4.22"}))
    items.append(cc("e1","e1","ControlPlane","4.22.30",inter="4.21.12",cond="fin"))
elif sc=="eusA-reset":
    # intermediate annotation changed while curator exists
    items += mc("e1","4.20.45",A(**{"desired-version":"4.22.30","intermediate-version":"4.21.13","channel":"eus-4.22"}))
    items.append(cc("e1","e1","ControlPlane","4.22.30",inter="4.21.12",job="j"))
elif sc=="zdone":
    items += mc("z1","4.20.46",A(**{"desired-version":"4.20.46"}))
elif sc=="hosted":
    items += mc("h1","4.20.45",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items.append({"apiVersion":"apiextensions.k8s.io/v1","kind":"CustomResourceDefinition","metadata":{"name":"hostedclusters.hypershift.openshift.io"}})
    items.append({"apiVersion":"hypershift.openshift.io/v1beta1","kind":"HostedCluster","metadata":{"name":"h1","namespace":"clusters"}})
    for n in ("np-a","np-b"):
        items.append({"apiVersion":"hypershift.openshift.io/v1beta1","kind":"NodePool","metadata":{"name":n,"namespace":"clusters"},"spec":{"clusterName":"h1"}})
    items.append({"apiVersion":"hypershift.openshift.io/v1beta1","kind":"NodePool","metadata":{"name":"other","namespace":"clusters"},"spec":{"clusterName":"zz"}})
elif sc=="paused":
    items += mc("z1","4.20.45",A(**{"desired-version":"4.20.46"}))
    items.append({"apiVersion":"cluster.open-cluster-management.io/v1","kind":"ManagedCluster","metadata":{"name":"local-cluster","labels":{"local-cluster":"true"},"annotations":{P+"paused":"true"}}})
elif sc=="hub-renamed":
    items += mc("z1","4.20.45",A(**{"desired-version":"4.20.46"}))
    items += mc("hubby","4.22.19",A(**{"desired-version":"4.22.20","paused":"true","typo-key":"x"}),labels={"local-cluster":"true"})
elif sc=="maxwave":
    items += mc("w1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1"}))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
    items.append({"apiVersion":"cluster.open-cluster-management.io/v1","kind":"ManagedCluster","metadata":{"name":"local-cluster","labels":{"local-cluster":"true"},"annotations":{P+"max-wave":"1"}}})

elif sc=="st-bad":
    items += mc("noch","4.20.45",A(**{"desired-version":"4.21.12"}))
    items += mc("euserr","4.20.45",A(**{"desired-version":"4.22.30","intermediate-version":"4.21.12","channel":"stable-4.22"}))
    items += mc("euserr2","4.20.45",A(**{"desired-version":"4.22.30","intermediate-version":"4.21.9","channel":"eus-4.22"}))
    items += mc("jump","4.20.45",A(**{"desired-version":"4.22.30","channel":"eus-4.22"}))
    items += mc("odd","4.21.3",A(**{"desired-version":"4.23.1","intermediate-version":"4.22.3","channel":"eus-4.23"}))
    items += mc("pool","4.20.45",A(**{"desired-version":"4.20.46","node-pools":"master"}))
    items += mc("win","4.20.45",{"desired-version":"4.20.46","window-start":"2026-12-02T00:00:00Z","window-end":"2026-12-01T00:00:00Z"})
elif sc=="st-fail":
    items += mc("f1","4.20.45",A(**{"desired-version":"4.20.46"}))
    items[-1]["status"]["distributionInfo"]["ocp"]["upgradeFailed"]=True
    items += mc("f2","4.20.45",A(**{"desired-version":"4.20.46"}))
    items.append(cc("f2","f2","","4.20.46",cond="fail"))
elif sc=="st-overdue":
    items += mc("m1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21"}))
    items.append(cc("m1","m1","ControlPlane","4.21.12",cond="fin"))
    items += mc("z1","4.20.45",A(**{"desired-version":"4.20.46"}))
if sc=="chan":
    items += mc("c1","4.20.12",A(**{"desired-version":"4.20.20","channel":"stable-4.20"}))
    items[-1]["status"]["distributionInfo"]["ocp"]["channel"]="stable-4.20"
if sc=="chan2":
    items += mc("c1","4.20.12",A(**{"desired-version":"4.21.5","channel":"stable-4.21"}))
    items[-1]["status"]["distributionInfo"]["ocp"]["channel"]="stable-4.20"

if sc=="sa-z":
    items += mc("z1","4.20.45",A(**{"desired-version":"4.20.46"}))
if sc=="sa-A0":
    items += mc("m1","4.20.45",A(**MIN))
if sc=="sa-A-young":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",YNG)); items.append(pol("m1"))
if sc=="sa-A-ready":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(pol("m1"))
if sc=="sa-A-nopol":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(pol("m1","NonCompliant"))
if sc=="sa-A-decoy":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(decoy("m1"))
if sc=="sa-A-dual":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(pol("m1")); items.append(pol("m1","NonCompliant",root="bry-tam-policies-prod"))
if sc=="sa-A-dual-ok":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(pol("m1")); items.append(pol("m1",root="bry-tam-policies-prod"))
if sc=="sa-A-decoy-real":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(pol("m1")); items.append(decoy("m1","NonCompliant"))
if sc=="sa-eus-A-ready":
    items += mc("e1","4.20.45",A(**EUS)); items.append(cm("e1","ControlPlane","4.22.30",OLD,"worker,infra","eus-4.22")); items.append(pol("e1"))
if sc=="bry-typo":
    items += mc("b1","4.20.27",A(**{"desired-version":"4.22.21","intermediate-versionintermediate-version":"4.21.41","channel":"eus-4.22","node-pools":"worker, infra","wave":"2","wave-group":"ocp422"}))
if sc=="eus-fixed":
    items += mc("b1","4.20.27",A(**{"desired-version":"4.22.21","intermediate-version":"4.21.41","channel":"eus-4.22","node-pools":"worker, infra"}))
if sc=="eus-midhop":
    items += mc("b1","4.21.41",A(**{"desired-version":"4.22.21","intermediate-version":"4.21.41","channel":"eus-4.22","node-pools":"worker, infra"})); items.append(cm("b1","ControlPlane","4.22.21",OLD,"worker,infra","eus-4.22")); items.append(pol("b1")); items.append(cc("b1","b1","","4.22.21",inter="4.21.41",job="j1",cond="run"))
if sc=="eus-atdesired":
    items += mc("b1","4.22.21",A(**{"desired-version":"4.22.21","intermediate-version":"4.21.41","channel":"eus-4.22","node-pools":"worker, infra"})); items.append(cm("b1","ControlPlane","4.22.21",OLD,"worker,infra","eus-4.22")); items.append(pol("b1")); items.append(cc("b1","b1","","4.22.21",inter="4.21.41",cond="fin"))
if sc=="eus-stale":
    items += mc("f1","4.22.21",A(**{"desired-version":"4.22.22","intermediate-version":"4.21.41","channel":"eus-4.22"})); items.append(cm("f1","done","4.22.21",OLD,"worker","eus-4.22")); items.append(pol("f1")); items.append(cc("f1","f1","","4.22.21",inter="4.21.41",cond="fin"))
if sc=="minor-nochan":
    items += mc("m1","4.20.27",A(**{"desired-version":"4.21.5"}))
if sc=="major":
    items += mc("a1","4.22.5",A(**{"desired-version":"5.0.1","channel":"stable-5.0"}))
    items += mc("a2","4.21.9",A(**{"desired-version":"5.0.1","channel":"stable-5.0"}))
    items += mc("a3","4.20.30",A(**{"desired-version":"5.0.1","channel":"stable-5.0"}))
    items += mc("a4","4.22.5",A(**{"desired-version":"5.1.0","channel":"stable-5.1"}))
    items += mc("a5","4.22.5",A(**{"desired-version":"5.0.1","intermediate-version":"4.22.9","channel":"eus-5.0"}))
    items += mc("a6","4.22.5",A(**{"desired-version":"5.2.0","intermediate-version":"5.0.1","channel":"eus-5.2"}))
    items += mc("a7","4.22.5",A(**{"desired-version":"5.0.1"}))
    items += mc("a8","5.0.1",A(**{"desired-version":"5.0.4","channel":"stable-5.0"}))
    items += mc("a9","5.0.1",A(**{"desired-version":"5.1.2","channel":"stable-5.1"}))
    items += mc("a10","4.22.5",A(**{"desired-version":"4.22.9"}))
    items += mc("a11","4.23.1",A(**{"desired-version":"5.0.1","channel":"stable-5.0"}))
    items += mc("a12","4.23.1",A(**{"desired-version":"5.1.0","channel":"stable-5.1"}))
    items += mc("a13","4.24.1",A(**{"desired-version":"5.0.1","channel":"stable-5.0"}))

if sc=="minor-ok":
    items += mc("m1","4.20.27",A(**{"desired-version":"4.21.5","channel":"stable-4.21"}))

FA="cluster.open-cluster-management.io/upgrade-allow-not-recommended-versions"
def withfa(c):
    c["metadata"]["annotations"]={FA:"true"}; return c
if sc=="force-on":
    items += mc("z1","4.20.27",A(**{"desired-version":"4.20.30","force-upgrade":"true"}))
if sc=="force-off":
    items += mc("z1","4.20.27",A(**{"desired-version":"4.20.30","force-upgrade":"false"}))
if sc=="unk":
    items += mc("z1","4.20.27",A(**{"desired-version":"4.20.30","intermediate-versionintermediate-version":"4.21.1","allow-not-recomended":"true"}))
    items += mc("h1","4.20.27",A(**{"desired-version":"4.20.30","hold":"true","wnidow-start":"x"}))
    items += mc("u1","4.20.27",{"windowstart":"x","wave":"2"}, labels={P+"autmated":"true"})
    items[-2]["metadata"]["labels"].pop(P+"automated")
    items += mc("local-cluster","4.22.19",{"paused":"false","max-wave":"3","wave":"1"},labels={"local-cluster":"true"})
    items[-2]["metadata"]["labels"].pop(P+"automated")
    items += mc("ok1","4.20.27",A(**{"desired-version":"4.20.27","wave-group":"g","monitor-timeout":"60","upstream":"u","force-upgrade":"false","force-two-stage":"false","node-pools":"worker","channel":"stable-4.20","wave":"1"}))
if sc=="stale-force":
    items += mc("z1","4.20.27",A(**{"desired-version":"4.20.30"})); items.append(withfa(cc("z1","z1","","4.20.28",cond="fin")))
if sc=="stale-force-running":
    items += mc("z1","4.20.27",A(**{"desired-version":"4.20.30"})); items.append(withfa(cc("z1","z1","","4.20.28",job="j1",cond="run")))
if sc=="force-kept":
    items += mc("z1","4.20.27",A(**{"desired-version":"4.20.30","force-upgrade":"true"})); items.append(withfa(cc("z1","z1","","4.20.28",cond="fin")))

if sc=="sa-eus-A0":
    items += mc("e1","4.20.45",A(**EUS))
if sc=="sa-B":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(cc("m1","m1","","4.21.12",cond="fin")); items.append(pol("m1"))
if sc=="sa-B-young":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","NodePools","4.21.12",YNG)); items.append(cc("m1","m1","","4.21.12",cond="fin")); items.append(pol("m1"))
if sc=="sa-B-ready":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","NodePools","4.21.12",OLD)); items.append(cc("m1","m1","","4.21.12",cond="fin")); items.append(pol("m1"))
if sc=="sa-B-nocur":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","NodePools","4.21.12",YNG))
if sc=="sa-A-curlive":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(cc("m1","m1","","4.21.12",job="j1",cond="run")); items.append(pol("m1"))
if sc=="sa-A-atver":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(cc("m1","m1","","4.21.12")); items.append(pol("m1"))
if sc=="sa-A-atver-young":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",YNG)); items.append(pol("m1"))
if sc=="sa-done":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","done","4.21.12",OLD)); items.append(cc("m1","m1","","4.21.12",cond="fin"))
if sc=="sa-next":
    items += mc("m1","4.21.12",A(**{"desired-version":"4.22.1","channel":"stable-4.22"})); items.append(cm("m1","done","4.21.12",OLD)); items.append(cc("m1","m1","","4.21.12",cond="fin"))
if sc=="sa-eus-next":
    items += mc("e1","4.20.45",A(**EUS)); items.append(cm("e1","done","4.20.46",OLD)); items.append(cc("e1","e1","","4.20.46",cond="fin")); items.append(pol("e1"))
if sc=="sa-st-overdue":
    items += mc("m1","4.21.12",A(**MIN)); items.append(cm("m1","NodePools","4.21.12",OLD))
if sc=="sa-wave":
    items += mc("w1","4.20.45",A(**{**MIN,"wave":"1"}))
    items += mc("w2","4.20.45",A(**{**MIN,"wave":"2"}))
if sc=="foreign-install":
    items += mc("m1","4.20.45",A(**MIN)); items.append(fcc("m1","m1",{"desiredCuration":"install","install":{"towerAuthSecret":"x"}}))
if sc=="foreign-other-keys":
    items += mc("m1","4.20.45",A(**MIN)); items.append(fcc("m1","m1",{"install":{"towerAuthSecret":"x"}}))
if sc=="foreign-empty":
    items += mc("m1","4.20.45",A(**MIN)); items.append(fcc("m1","m1",{}))
if sc=="foreign-upgrade-only":
    items += mc("m1","4.20.45",A(**MIN)); items.append(fcc("m1","m1",{"desiredCuration":"upgrade","upgrade":{"desiredUpdate":"4.20.40"}},cond="fin"))
if sc=="foreign-running":
    items += mc("m1","4.20.45",A(**MIN)); items.append(fcc("m1","m1",{"desiredCuration":"upgrade","upgrade":{"desiredUpdate":"4.21.12"},"curatorJob":"j1"},cond="run"))
if sc=="foreign-ours-install":
    items += mc("m1","4.20.45",A(**MIN)); items.append(fcc("m1","m1",{"desiredCuration":"install"},ours=True))
if sc=="foreign-hosted":
    items += mc("h1","4.20.45",A(**MIN)); items += hosted("h1"); items.append(fcc("h1","clusters",{"desiredCuration":"install","install":{"towerAuthSecret":"x"}}))
if sc=="foreign-hosted-empty":
    items += mc("h1","4.20.45",A(**MIN)); items += hosted("h1"); items.append(fcc("h1","clusters",{}))
if sc=="h-A":
    items += mc("h1","4.20.45",A(**MIN)); items += hosted("h1")
if sc=="h-B":
    items += mc("h1","4.21.12",A(**MIN)); items += hosted("h1"); items.append(cc("h1","clusters","ControlPlane","4.21.12",cond="fin"))
if sc=="h-eusB":
    items += mc("h1","4.22.30",A(**EUS)); items += hosted("h1"); items.append(cc("h1","clusters","ControlPlane","4.22.30",inter="4.21.12",cond="fin"))
if sc=="h-eus-failed-at-target":
    items += mc("h1","4.22.30",A(**EUS)); items += hosted("h1"); items.append(cc("h1","clusters","ControlPlane","4.22.30",cond="fail"))
if sc=="h-eus-failed-hop1-at-target":
    items += mc("h1","4.21.12",A(**EUS)); items += hosted("h1"); items.append(cc("h1","clusters","ControlPlane","4.21.12",cond="fail"))
if sc=="h-eus-failed-before-target":
    items += mc("h1","4.20.45",A(**EUS)); items += hosted("h1"); items.append(cc("h1","clusters","ControlPlane","4.21.12",cond="fail"))
if sc=="h-z":
    items += mc("h1","4.20.45",A(**{"desired-version":"4.20.46"})); items += hosted("h1")

def heus(cur, utype, desired, cond=None, job=None):
    global items
    items += mc("h1",cur,A(**EUS)); items += hosted("h1")
    if utype is not None: items.append(cc("h1","clusters",utype,desired,cond=cond,job=job))
if sc=="h-eus-1": heus("4.20.45",None,None)
if sc=="h-eus-1run": heus("4.21.12","ControlPlane","4.21.12",cond="run",job="j1")
if sc=="h-eus-2": heus("4.21.12","ControlPlane","4.21.12",cond="fin")
if sc=="h-eus-2run": heus("4.21.12","ControlPlane","4.22.30",cond="run",job="j2")
if sc=="h-eus-B": heus("4.22.30","ControlPlane","4.22.30",cond="fin")
if sc=="h-eus-Brun": heus("4.22.30","NodePools","4.22.30",cond="run",job="j3")
if sc=="h-eus-done": heus("4.22.30","NodePools","4.22.30",cond="fin")
if sc=="h-eus-legacy": items += mc("h1","4.20.45",A(**EUS)); items += hosted("h1"); items.append(cc("h1","clusters","ControlPlane","4.22.30",inter="4.21.12",cond="fail"))

def mcp(name):
    return {"apiVersion":"machineconfiguration.openshift.io/v1","kind":"MachineConfigPool","metadata":{"name":name},"spec":{}}

D={"desired-version":"4.22.24","channel":"fast-4.22"}
if sc=="g-chan":
    items += mc("g1","4.22.22",A(**D),channel="eus-4.22",upd=False)
if sc=="g-notoffered":
    items += mc("g1","4.22.22",A(**D),channel="fast-4.22",upd=False)
if sc=="g-offered":
    items += mc("g1","4.22.22",A(**D),channel="fast-4.22",upd=["4.22.23","4.22.24"])
if sc=="g-force":
    items += mc("g1","4.22.22",A(**dict(D,**{"force-upgrade":"true"})),channel="fast-4.22",upd=False)
if sc=="g-force-chan":
    items += mc("g1","4.22.22",A(**dict(D,**{"force-upgrade":"true"})),channel="eus-4.22",upd=False)
if sc=="g-chan-stage":
    items += mc("g1","4.22.22",A(**D),channel="eus-4.22",upd=False); items.append(cm("g1","Channel","4.22.24",OLD,channel="fast-4.22"))
if sc=="g-chan-ready-kept":
    items += mc("g1","4.22.22",A(**D),channel="fast-4.22",upd=False); items.append(cm("g1","Channel","4.22.24",OLD,channel="fast-4.22"))
if sc=="g-chan-done":
    items += mc("g1","4.22.24",A(**D),channel="fast-4.22",upd=False); items.append(cm("g1","Channel","4.22.24",OLD,channel="fast-4.22"))
M={"desired-version":"4.23.2","channel":"fast-4.23"}
if sc=="g-minor-notoffered":
    items += mc("g1","4.22.22",A(**M),channel="fast-4.23",upd=False)
if sc=="g-minor-chan":
    items += mc("g1","4.22.22",A(**M),channel="fast-4.22",upd=False)
if sc=="g-minor-offered":
    items += mc("g1","4.22.22",A(**M),channel="fast-4.23",upd=["4.23.2"]); items.append(cm("g1","Channel","4.23.2",OLD,channel="fast-4.23"))
if sc=="g-minor-cp-kept":
    items += mc("g1","4.22.22",A(**M),channel="fast-4.23",upd=False); items.append(cm("g1","ControlPlane","4.23.2",OLD,channel="fast-4.23")); items.append(pol("g1"))
if sc=="g-minor-cp-ready":
    items += mc("g1","4.22.22",A(**M),channel="fast-4.23",upd=["4.23.2"]); items.append(cm("g1","ControlPlane","4.23.2",OLD,channel="fast-4.23")); items.append(pol("g1"))
if sc=="g-hosted":
    items += mc("h1","4.22.22",A(**D),channel="eus-4.22",upd=False); items += hosted("h1")

# hosted offered gate: before the upgrade is requested the target must be offered by the channel the cluster reports
HM={"desired-version":"4.21.12","channel":"stable-4.21"}
if sc=="hg-notoffered":
    items += mc("h1","4.20.45",A(**HM),channel="stable-4.21",upd=["4.21.10"]); items += hosted("h1",chan="stable-4.21")
if sc=="hg-empty":
    items += mc("h1","4.20.45",A(**HM),channel="stable-4.21",upd=False); items += hosted("h1",chan="stable-4.21")
if sc=="hg-offered":
    items += mc("h1","4.20.45",A(**HM),channel="stable-4.21",upd=["4.21.12"]); items += hosted("h1",chan="stable-4.21")
if sc=="hg-force":
    items += mc("h1","4.20.45",A(**dict(HM,**{"force-upgrade":"true"})),channel="stable-4.21",upd=False); items += hosted("h1",chan="stable-4.21")
if sc=="hg-chan":
    items += mc("h1","4.20.45",A(**HM),channel="stable-4.20",upd=["4.21.12"]); items += hosted("h1",chan="stable-4.20")
if sc=="hg-chan-set":
    items += mc("h1","4.20.45",A(**HM),channel="stable-4.20",upd=["4.21.12"]); items += hosted("h1",chan="stable-4.21")
if sc=="hg-chan-force":
    items += mc("h1","4.20.45",A(**dict(HM,**{"force-upgrade":"true"})),channel="stable-4.20",upd=False); items += hosted("h1",chan="stable-4.20")
if sc=="hg-chan-held":
    items += mc("h1","4.20.45",A(**dict(HM,hold="true")),channel="stable-4.20",upd=["4.21.12"]); items += hosted("h1",chan="stable-4.20")
if sc=="hg-eus":
    items += mc("h1","4.20.45",A(**EUS),channel="stable-4.20",upd=False); items += hosted("h1",chan="stable-4.20")
if sc=="hg-nodepools":
    items += mc("h1","4.21.12",A(**dict(HM,**{"force-two-stage":"true"})),channel="stable-4.20",upd=False); items += hosted("h1",chan="stable-4.20",npver="4.20.45"); items.append(cc("h1","clusters","ControlPlane","4.21.12",cond="fin"))
if sc=="hg-requested":
    items += mc("h1","4.20.45",A(**HM),channel="stable-4.21",upd=False); items += hosted("h1",chan="stable-4.21"); items.append(cc("h1","clusters","ControlPlane","4.21.12",job="j1",cond="run"))
STUCK="2026-11-30T23:00:00Z"
if sc=="sa-A-stuck":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",STUCK)); items.append(pol("m1","NonCompliant"))
if sc=="sa-A-decoy-stuck":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",STUCK)); items.append(pol("m1","NonCompliant")); items.append(decoy("m1"))
if sc=="sa-A-stuck-ok":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",STUCK)); items.append(pol("m1"))
if sc=="sa-A-stuck-young":
    items += mc("m1","4.20.45",A(**MIN)); items.append(cm("m1","ControlPlane","4.21.12",OLD)); items.append(pol("m1","NonCompliant"))
if sc=="mcps":
    items += [mcp("worker"), mcp("infra"), mcp("master")]
# auto-offer: MCIs without explicit availableUpdates (upd=None) offer the annotated desired-version and channel annotation as current channel
_mcs={i["metadata"]["name"]:i for i in items if i.get("kind")=="ManagedCluster"}
def prog(ns, plan, phase="Done", failed="false"):
    return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-progress","namespace":ns,"labels":{P+"kind":"progress"}},
            "data":{"observedPlan":plan,"phase":phase,"failed":failed,"stage":"single","engine":"curator"}}
N="ns-r1"
CLOSED={"window-start":"2026-12-05T00:00:00Z","window-end":"2026-12-06T00:00:00Z"}
FT={"force-two-stage":"true"}
if sc=="done-sa-stale":
    items += mc("m1","4.21.12",A(**dict(MIN,**FT,**CLOSED))); items.append(prog("m1","oldplan0000"))
    items += mc("m2","4.20.45",A(**dict(MIN,wave="2")))
if sc=="done-sa-stage":
    items += mc("m1","4.21.12",A(**dict(MIN,**FT,**CLOSED))); items.append(prog("m1","oldplan0000")); items.append(cm("m1","ControlPlane","4.21.12",STUCK))
    items += mc("m2","4.20.45",A(**dict(MIN,wave="2")))
if sc=="done-h-pools":
    items += mc("h1","4.21.12",A(**dict(MIN,**FT))); items += hosted("h1",npver="4.21.12"); items.append(prog("h1","oldplan0000"))
if sc=="done-h-behind":
    items += mc("h1","4.21.12",A(**dict(MIN,**FT))); items += hosted("h1",npver="4.20.45"); items.append(prog("h1","oldplan0000"))
if sc=="done-h-running":
    items += mc("h1","4.21.12",A(**dict(MIN,**FT))); items += hosted("h1",npver="4.21.12"); items.append(prog("h1","oldplan0000","InProgress"))
    items.append(cc("h1","clusters","ControlPlane","4.21.12",cond="run"))
if sc=="done-r-stale":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.22.3")]); items.append(prog("r1","oldplan0000"))
if sc=="done-r-inflight":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.22.3")]); items.append(prog("r1","oldplan0000","InProgress"))
if sc=="done-r-behind":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.20.10")]); items.append(prog("r1","oldplan0000"))
if sc=="pl-stale":
    items += mc("w1","4.20.46",A(**{"desired-version":"4.20.46","wave":"1"})); items.append(prog("w1","oldplan0000"))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
if sc=="pl-stale2":
    items += mc("w1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1"})); items.append(prog("w1","oldplan0000"))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
if sc=="pl-failed":
    items += mc("w1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1"})); items.append(prog("w1","x","Failed","true"))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
if sc=="pl-failed2":
    items += mc("w1","4.20.45",A(**{"desired-version":"4.20.46","wave":"1"})); items.append(cc("w1","w1","","4.20.46",cond="fail"))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
if sc=="pl-twostage":
    items += mc("w1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21","wave":"1"})); items.append(cm("w1","NodePools","4.21.12",OLD)); items.append(cc("w1","w1","","4.21.12",cond="fin")); items.append(pol("w1","NonCompliant"))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
if sc=="pl-twostage-done":
    items += mc("w1","4.21.12",A(**{"desired-version":"4.21.12","channel":"stable-4.21","wave":"1"})); items.append(cm("w1","done","4.21.12",OLD)); items.append(cc("w1","w1","","4.21.12",cond="fin")); items.append(pol("w1"))
    items += mc("w2","4.20.45",A(**{"desired-version":"4.20.46","wave":"2"}))
if sc=="pl-engine-bad":
    items += mc("c1","4.20.45",A(**{"desired-version":"4.20.46","engine":"rosa-hcp"}))
    items += mc("c2","4.20.45",A(**{"desired-version":"4.20.46","engine":"nope"}))
    items += mc("c3","4.20.45",A(**{"desired-version":"4.20.46","engine":"rosa-hcp","capi-namespace":"ns","force-upgrade":"true"}))
    items += mc("c5","4.20.45",A(**{"desired-version":"4.20.46","engine":"capi","capi-namespace":"ns"}))
    items += mc("c4","4.20.45",A(**{"desired-version":"4.20.46","acknowledge-version-gates":"true"}))

if sc=="hu-false":
    items += mc("h1","4.22.22",A(**{"desired-version":"5.0.1","channel":"fast-5.0"})); items += hosted("h1",up="False")
if sc=="hu-true":
    items += mc("h1","4.22.22",A(**{"desired-version":"5.0.1","channel":"fast-5.0"})); items += hosted("h1",up="True")
if sc=="hu-running":
    items += mc("h1","4.22.22",A(**{"desired-version":"5.0.1","channel":"fast-5.0"})); items += hosted("h1",up="False"); items.append(cc("h1","clusters","ControlPlane","5.0.1",cond="run",job="j1"))
if sc=="hu-z":
    items += mc("h1","4.22.22",A(**{"desired-version":"4.22.24","channel":"fast-4.22"})); items += hosted("h1",up="False")
if sc=="hu-partial":
    items += mc("h1","4.22.22",A(**{"desired-version":"5.0.1","channel":"fast-5.0"})); items += hosted("h1",up="False",hist="Partial")
N="ns-r1"
def P_(**k): return dict(k)
if sc=="cap-chan":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12","channel":"stable-4.20"},rosa("r1",N,"4.20.10","4.20.10","stable-4.19",[ "4.20.12"]))
if sc=="cap-notoffered":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12","channel":"stable-4.20"},rosa("r1",N,"4.20.10","4.20.10","stable-4.20",[]))
if sc=="cap-hop":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12","channel":"stable-4.20"},rosa("r1",N,"4.20.10","4.20.10","stable-4.20",["4.20.12"]))
if sc=="cap-minor-noack":
    items += capi("r1","4.19.20",{"desired-version":"4.20.12","channel":"stable-4.20"},rosa("r1",N,"4.19.20","4.19.20","stable-4.20",["4.20.12"]))
if sc=="cap-minor-ack":
    items += capi("r1","4.19.20",{"desired-version":"4.20.12","channel":"stable-4.20","acknowledge-version-gates":"4.20"},rosa("r1",N,"4.19.20","4.19.20","stable-4.20",["4.20.12"]))
if sc=="cap-ack-true":
    items += capi("r1","4.19.20",{"desired-version":"4.20.12","channel":"stable-4.20","acknowledge-version-gates":"true"},rosa("r1",N,"4.19.20","4.19.20","stable-4.20",["4.20.12"]))
if sc=="cap-ack-above":
    items += capi("r1","4.19.20",{"desired-version":"4.20.12","channel":"stable-4.20","acknowledge-version-gates":"4.21"},rosa("r1",N,"4.19.20","4.19.20","stable-4.20",["4.20.12"]))
if sc=="cap-ack-stale":
    items += capi("r1","4.20.10",{"desired-version":"4.21.5","channel":"stable-4.21","acknowledge-version-gates":"4.20"},rosa("r1",N,"4.20.10","4.20.10","stable-4.21",["4.21.5"]))
if sc=="cap-ack-eus-part":
    items += capi("r1","4.21.5",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22","acknowledge-version-gates":"4.21"},rosa("r1",N,"4.21.5","4.21.5","eus-4.22",["4.22.3"]),[rpool("p1",N,"r1","4.20.10")])
if sc=="cap-ack-order":
    items += capi("r1","4.20.10",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22","acknowledge-version-gates":" 4.22 , 4.21 "},rosa("r1",N,"4.20.10","4.20.10","eus-4.22",["4.21.5"]),[rpool("p1",N,"r1","4.20.10")])
if sc=="cap-eus1":
    items += capi("r1","4.20.10",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22","acknowledge-version-gates":"4.21,4.22"},rosa("r1",N,"4.20.10","4.20.10","eus-4.22",["4.21.5"]),[rpool("p1",N,"r1","4.20.10")])
if sc=="cap-eus1run":
    items += capi("r1","4.20.10",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22","acknowledge-version-gates":"4.21,4.22"},rosa("r1",N,"4.21.5","4.20.10","eus-4.22",[],upgrading=True),[rpool("p1",N,"r1","4.20.10")])
if sc=="cap-eus1run-other":
    items += capi("r1","4.20.10",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22"},rosa("r1",N,"4.21.4","4.20.10","eus-4.22",["4.21.5"],upgrading=True))
if sc=="cap-eus2":
    items += capi("r1","4.21.5",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22","acknowledge-version-gates":"4.21,4.22"},rosa("r1",N,"4.21.5","4.21.5","eus-4.22",["4.22.3"]),[rpool("p1",N,"r1","4.20.10")])
if sc=="cap-pools":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3","channel":"eus-4.22"},rosa("r1",N,"4.22.3","4.22.3","eus-4.22"),[rpool("p1",N,"r1","4.20.10"),rpool("p2",N,"r1","4.20.10")])
if sc=="cap-pools-young":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.22.3")])
    items.append({"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-progress","namespace":"r1"},"data":{"observedPlan":"PLANID","phase":"InProgress","stage":"Pools","since":"2026-11-30T23:58:30Z"}})
if sc=="cap-pools-aged":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.22.3")])
    items.append({"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-progress","namespace":"r1"},"data":{"observedPlan":"PLANID","phase":"InProgress","stage":"Pools","since":"2026-11-30T23:50:00Z"}})
if sc=="cap-pools-upg":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.22.3",upgrading=True)])
    items.append({"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-progress","namespace":"r1"},"data":{"observedPlan":"PLANID","phase":"InProgress","stage":"Pools","since":"2026-11-30T23:50:00Z"}})
if sc=="cap-nopools":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3"},rosa("r1",N,"4.22.3","4.22.3"))
if sc=="cap-poolmissing":
    items += capi("r1","4.22.3",{"desired-version":"4.22.3","node-pools":"p1, ghost"},rosa("r1",N,"4.22.3","4.22.3"),[rpool("p1",N,"r1","4.20.10")])
if sc=="cap-failed":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12"},rosa("r1",N,"4.20.12","4.20.10","",[],upfailed=True))
if sc=="cap-failure-msg":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12"},rosa("r1",N,"4.20.10","4.20.10","",["4.20.12"],failure="boom"))
if sc=="cap-nomap":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12"},None,cl=False)
if sc=="cap-nocrd":
    items += mc("r1","4.20.10",A(**{"desired-version":"4.20.12","engine":"rosa-hcp","capi-namespace":N}),upd=[])
if sc=="cap-waves":
    items += capi("r1","4.20.10",{"desired-version":"4.20.12","wave":"1"},rosa("r1",N,"4.20.10","4.20.10","",["4.20.12"]))
    items += capi("r2","4.20.10",{"desired-version":"4.20.12","wave":"2"},rosa("r2","ns-r2","4.20.10","4.20.10","",["4.20.12"]))
    items += mc("c1","4.20.10",A(**{"desired-version":"4.20.12","wave":"3"}))
if sc=="cap-group":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.57","4.19.55","fast-4.19",["4.19.57"],group="stable"))
if sc=="cap-group-empty":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.55","4.19.55","",[],group=""))
if sc=="cap-group-eus":
    items += capi("r1","4.20.10",{"desired-version":"4.22.3","intermediate-version":"4.21.5","channel":"eus-4.22"},rosa("r1",N,"4.20.10","4.20.10","eus-4.22",[],group="stable"))
def _wprog(since, target="4.19.57"):
    return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-progress","namespace":"r1"},"data":{"observedPlan":"PLANID","phase":"InProgress","stage":"ControlPlane","since":"2026-11-30T23:00:00Z","waitSince":since,"waitTarget":target}}
def _oprog(since, target="4.21.44"):
    return {"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"cluster-upgrade-progress","namespace":"r1"},"data":{"observedPlan":"PLANID","phase":"InProgress","stage":"ControlPlane","since":"2026-11-30T23:00:00Z","offerSince":since,"offerTarget":target}}
def _ocp():
    return capi("r1","4.20.41",{"desired-version":"4.21.44","channel":"stable-4.21"},rosa("r1",N,"4.20.41","4.20.41","stable-4.21",["4.20.46"]))
if sc=="cap-offer-first":
    items += _ocp()
if sc=="cap-offer-young":
    items += _ocp(); items.append(_oprog("2026-11-30T23:50:00Z"))
if sc=="cap-offer-old":
    items += _ocp(); items.append(_oprog("2026-11-30T23:20:00Z"))
if sc=="cap-offer-newtarget":
    items += _ocp(); items.append(_oprog("2026-11-30T23:20:00Z","4.21.40"))
if sc=="cap-offer-ok":
    items += capi("r1","4.20.41",{"desired-version":"4.21.44","channel":"stable-4.21"},rosa("r1",N,"4.20.41","4.20.41","stable-4.21",["4.21.44"]))

if sc=="cap-stuck-first":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.57","4.19.55","fast-4.19",["4.19.57"]))
if sc=="cap-stuck-young":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.57","4.19.55","fast-4.19",["4.19.57"]))
    items.append(_wprog("2026-11-30T23:50:00Z"))
if sc=="cap-stuck":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.57","4.19.55","fast-4.19",["4.19.57"]))
    items.append(_wprog("2026-11-30T23:30:00Z"))
if sc=="cap-stuck-newtarget":
    items += capi("r1","4.19.55",{"desired-version":"4.19.58","channel":"fast-4.19"},rosa("r1",N,"4.19.58","4.19.55","fast-4.19",["4.19.58"]))
    items.append(_wprog("2026-11-30T23:30:00Z"))
if sc=="cap-stuck-recover":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.57","4.19.55","fast-4.19",["4.19.57"],upgrading=True))
    items.append(_wprog("2026-11-30T23:30:00Z"))
if sc=="bad-input":
    D={"desired-version":"4.20.46"}
    items += mc("ok1","4.20.45",A(**D,**{"wave-group":"good"}))
    items += mc("q-wg","4.20.45",A(**D,**{"wave-group":"it's"}))
    items += mc("q-nl","4.20.45",A(**D,**{"wave-group":"a\nb"}))
    items += mc("q-ch","4.21.1",A(**{"desired-version":"4.21.12","channel":"stable-4.21'x"}))
    items += mc("q-up","4.20.45",A(**D,**{"upstream":"https://x/'\"y"}))
    items += mc("q-np","4.20.45",A(**D,**{"node-pools":"wk',\"x"}))
    items += mc("q-ns","4.20.45",A(**D,**{"capi-namespace":"ns\"x"}))
    items += mc("q-de","4.20.45",A(**{"desired-version":"4.20.46'"}))
    items += mc("b-hold","4.20.45",A(**D,**{"hold":"True"}))
    items += mc("b-fu","4.20.45",A(**D,**{"force-upgrade":"yes"}))
    items += mc("b-ts","4.20.45",A(**D,**{"force-two-stage":"1"}))
    items += mc("b-mt","4.20.45",A(**D,**{"monitor-timeout":"abc"}))
    items += mc("b-mt0","4.20.45",A(**D,**{"monitor-timeout":"0"}))
    items += mc("b-wv","4.20.45",A(**D,**{"wave":"1x"}))
    items += mc("ok-mt","4.20.45",A(**D,**{"wave-group":"good","monitor-timeout":"90","upstream":"https://example.com/graph","node-pools":"worker, infra"}))
if sc=="bad-input-rosa":
    items += capi("r1","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19"},rosa("r1",N,"4.19.57","4.19.55","fast-4.19",["4.19.57"],failure="it's \"bad\"\nsecond line: {x}"))
    items += capi("r3","4.19.55",{"desired-version":"4.19.57","channel":"fast-4.19","monitor-timeout":"60"},rosa("r3","ns-r3","4.19.57","4.19.55","fast-4.19",["4.19.57"]))
    items += capi("r2","4.20.10",{"desired-version":"4.20.12"},rosa("r2","ns-r2","4.20.10","4.20.10","",["4.20.12"],failure="it's \"bad\"\nsecond line: {x}"))
if sc in ("hub-paused-bad","hub-maxwave-bad","hub-ok"):
    items += mc("z1","4.20.45",A(**{"desired-version":"4.20.46"}))
    ha={"hub-paused-bad":{"paused":"True"},"hub-maxwave-bad":{"max-wave":"two"},"hub-ok":{"paused":"false","max-wave":"3"}}[sc]
    items.append({"apiVersion":"cluster.open-cluster-management.io/v1","kind":"ManagedCluster","metadata":{"name":"local-cluster","labels":{"local-cluster":"true"},"annotations":{P+k:v for k,v in ha.items()}}})
for i in items:
    if i.get("kind")=="ManagedClusterInfo":
        o=i["status"]["distributionInfo"]["ocp"]
        a=_mcs.get(i["metadata"]["name"],{}).get("metadata",{}).get("annotations",{})
        if "availableUpdates" not in o:
            o["availableUpdates"]=[a.get(P+"desired-version","")]
        elif o["availableUpdates"] is False:
            o["availableUpdates"]=[]
        if "channel" not in o and a.get(P+"channel"): o["channel"]=a[P+"channel"]
print(json.dumps({"items":items}))
