# Architecture

## Application hierarchy

The repository uses a three-tier Argo CD app-of-apps layout:

```text
bootstrap/root-app.yaml
  -> charts/master-app
    -> charts/app-of-apps/<service-group>
      -> charts/apps/<service-group>/<service>
```

The master chart owns service groups. Each group chart owns one Argo CD Application for every enabled service. Each service chart owns its Kubernetes resources. This keeps services independent while keeping the deployment tree inspectable.

## Core bootstrap

Argo CD is initially bootstrapped outside this repository and is then self-managed by the `argocd` chart in `core-services`. Its root Application uses the default Argo CD project because the `homelab` project is created by the master chart. The root Application is only the registration point for `charts/master-app`; it is not a blank-cluster installer.

Core platform components live in `core-services`:

1. cert-manager.
2. Vault, with initialization, unsealing, and data protection handled outside the application charts.
3. Vault Secrets Operator with Kubernetes authentication.
4. Traefik and its Cloudflare bootstrap credential.
5. Homelab ALM.

The platform Applications install or depend on one another's CRDs and controllers. A fresh-cluster sync can therefore report errors or retry until those dependencies are ready; the supported recovery path is the PBS restore described in [backup and restore](operations/backup-restore.md).

`homelab-alm` is used as an application dependency rather than copied into this repository. It provides `CertificateRequest` and `IngressRequest` resources, keeping domain lookup in Vault while allowing service charts to declare only the service, subdomain, certificate secret, and optional middleware.

Bootstrap credentials, Vault recovery keys, and the Argo CD repository deploy key remain outside this repository. Application charts must not use long-lived Vault tokens.

## Workload scope

Applications are organized into `core-services`, `media-management`, `media-services`, `utility-services`, and `home-automation` groups; a `monitoring` group is defined in `charts/master-app/values.yaml` but disabled. Jellyfin, Plex, Music Assistant, and Frigate run inside the cluster, including the GPU path used for VAAPI transcoding and Frigate detectors.

TVHeadend, UniFi, Termix, Home Assistant, Hermes, and Proxmox tooling (PVE and PBS) remain outside the cluster because they depend on DVB hardware, network equipment, or the hypervisor. The `external-services` chart publishes them on `<name>.k8s.<homeDomain>`.

## GPU access and application privileges

The `intel-gpu-plugin` core-services Application registers `gpu.intel.com/i915` on the k3s node. Its pinned upstream DaemonSet selects the Intel PCI device ID from its values and advertises three scheduling shares on the single physical GPU. These shares provide scheduling, not separate GPUs or performance/memory isolation. The plugin requires no Kubernetes API token or RBAC; its writable host mounts are limited to the kubelet device-plugin and CDI directories.

Jellyfin, Plex, and Frigate each request and limit one GPU allocation. They run without privileged mode and without a broad `/dev/dri` hostPath. The runtime injects the allocated Intel DRM device nodes and permits them through the device cgroup; supplemental Unix groups alone would not grant device-cgroup access. The allocation uses OCI DeviceSpecs; enabling CDI support in containerd does not imply a CDI specification is in use.

Keep these workloads on `Recreate`: all three allocations can be occupied, so surging a replacement can deadlock on an unavailable GPU share. When converting an existing RollingUpdate Deployment, set `rollingUpdate: null` together with `type: Recreate` to clear the live default. Deploy the device plugin and verify three allocatable shares before introducing or restoring consumers.

The GPU applications retain their existing root-startup and service-user behavior and ordinary runtime capabilities. This is device isolation, not a fully rootless conversion. They disable privilege escalation and use the runtime-default seccomp profile. Verify GPU decode/encode under the actual application user and Frigate OpenVINO inference after rollout instead of relying only on pod readiness. Runtime-injected device ownership can differ from host ownership; inspect device modes and service-user groups before changing permissions.

Custom workload charts also apply the baseline documented in [security baseline](operations/security-baseline.md). Music Assistant runs without privileged mode. It drops all capabilities except `NET_BIND_SERVICE`, required by its native AirPlay PTP helper on UDP 319/320. Host networking remains enabled for discovery; its user identity and data are unchanged. Server readiness and bound ports do not replace an authenticated single-room and multi-room playback check.
