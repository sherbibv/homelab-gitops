"""Single-writer workloads must use Recreate, never RollingUpdate.

A chart that mounts a PersistentVolumeClaim read-write is a single-writer
application: its database, queue state, or configuration directory is safe only
when the previous process exits before the next one starts. The default
RollingUpdate can start the replacement first, allowing two processes to hold
the same data. Recreate enforces the required ordering.

Workloads rendered by an upstream subchart cannot declare a strategy here. They
are listed in UPSTREAM_WORKLOADS with their rationale.
"""
import os
import re
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/rollout"

# chart path -> why this chart's workload is a single writer.
# The discovery test fails when a chart owns a workload template and mounts a
# PVC read-write without an entry here, so a new chart cannot silently rely on
# the default strategy.
WRITERS = {
    "charts/apps/core-services/authentik":
        "PostgreSQL data on a PVC; overlapping writers corrupt it.",
    "charts/apps/core-services/crowdsec-ui":
        "SQLite database on a PVC.",
    "charts/apps/core-services/pgadmin":
        "pgAdmin SQLite state on a PVC.",
    "charts/apps/home-automation/frigate":
        "Frigate config and recording database on a PVC plus shared recordings.",
    "charts/apps/media-management/agregarr":
        "Config and queue state on a PVC.",
    "charts/apps/media-management/autobrr":
        "Torrent client state on a PVC.",
    "charts/apps/media-management/bazarr":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/maintainerr":
        "SQLite database on the data PVC.",
    "charts/apps/media-management/plex-auto-languages":
        "Config state on a PVC.",
    "charts/apps/media-management/plextraktsync":
        "Sync state and cache on a PVC.",
    "charts/apps/media-management/profilarr":
        "Config and database on a PVC.",
    "charts/apps/media-management/prowlarr":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/qbittorrent":
        "Torrent state on the config PVC.",
    "charts/apps/media-management/qui":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/radarr":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/seerr":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/sonarr":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/tautulli":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/watchstate":
        "SQLite database on the config PVC.",
    "charts/apps/media-management/wizarr":
        "SQLite database on the data PVC.",
    "charts/apps/media-services/jellyfin":
        "Jellyfin config and library database on a PVC.",
    "charts/apps/media-services/music-assistant":
        "Music Assistant database on a PVC.",
    "charts/apps/media-services/plex":
        "Plex database on the config PVC.",
    "charts/apps/monitoring/loki":
        "Loki chunk and index store on a PVC.",
    "charts/apps/utility-services/changedetection":
        "Datastore on a PVC.",
    "charts/apps/utility-services/filebrowser":
        "BoltDB database and config on PVCs.",
    "charts/apps/utility-services/flaresolverr":
        "FlareSolverr state on a PVC.",
    "charts/apps/utility-services/hermes-chromium":
        "Browser profile on a PVC.",
    "charts/apps/utility-services/homepage":
        "Config and icons on a PVC; edits are written back to the same files.",
    "charts/apps/utility-services/netbootxyz":
        "Config and generated boot assets on PVCs.",
    "charts/apps/utility-services/netronome":
        "SQLite database on a PVC.",
    "charts/apps/utility-services/paperless-ngx":
        "PostgreSQL, Redis and document directories on PVCs.",
    "charts/apps/utility-services/scrutiny":
        "Scrutiny config and the InfluxDB store on PVCs.",
    "charts/apps/utility-services/speedtest-tracker":
        "MariaDB data and app config on PVCs.",
    "charts/apps/utility-services/uptime-kuma":
        "SQLite database on a PVC.",
}

# (chart path, rendered workload name) -> why it is excluded from the sweep.
# These workloads belong to upstream subcharts; UPSTREAM_WORKLOADS pins their
# strategy, and the verification test checks that it stays Recreate.
UPSTREAM_WORKLOADS = {
    ("charts/apps/core-services/crowdsec", "crowdsec-lapi"):
        "sqlite database on a ReadWriteOnce claim; the upstream chart ships Recreate "
        "and lapi.strategy.type pins it, so two writers never overlap.",
}

# Workloads that cannot run two replicas at once must use Recreate.
TRANSITIONED = [
    ("media-management", "agregarr"), ("media-management", "bazarr"),
    ("media-management", "maintainerr"), ("media-management", "plex-auto-languages"),
    ("media-management", "plextraktsync"), ("media-management", "profilarr"),
    ("media-management", "prowlarr"), ("media-management", "qbittorrent"),
    ("media-management", "qui"), ("media-management", "radarr"),
    ("media-management", "seerr"), ("media-management", "sonarr"),
    ("media-management", "tautulli"), ("media-management", "watchstate"),
    ("media-management", "wizarr"), ("utility-services", "homepage"),
    ("utility-services", "netbootxyz"), ("utility-services", "scrutiny"),
]

WORKLOAD_KINDS = ("Deployment", "StatefulSet")


def render(chart, group, name=None):
    """Render one chart and return its documents."""
    release = name or Path(chart).name
    output = subprocess.run(
        [os.environ.get("HELM", "helm"), "template", release, str(ROOT / chart),
         "--namespace", group],
        capture_output=True, text=True, check=True,
    ).stdout
    return [doc for doc in yaml.safe_load_all(output) if doc]


def chart_workloads(chart):
    """The rendered Deployments/StatefulSets of a chart."""
    return [doc for doc in render(chart, chart.split("/")[-2])
            if doc.get("kind") in WORKLOAD_KINDS]


def owns_workload(chart):
    """True when the chart's own templates declare a Deployment/StatefulSet."""
    for template in sorted((ROOT / chart / "templates").glob("*.yaml")):
        if re.search(r"^kind: (Deployment|StatefulSet)$", template.read_text(), re.M):
            return True
    return False


def writable_claims(pod):
    """Claim names the pod mounts read-write, mapped to their mount paths."""
    claims = {volume["name"]: volume["persistentVolumeClaim"]["claimName"]
              for volume in pod.get("volumes") or []
              if "persistentVolumeClaim" in volume}
    mounted = {}
    for container in pod.get("containers", []):
        for mount in container.get("volumeMounts") or []:
            if mount.get("readOnly") or mount["name"] not in claims:
                continue
            mounted.setdefault(claims[mount["name"]], []).append(mount["mountPath"])
    return mounted


def rollout_defects(workload):
    """Reasons a rendered workload is unsafe for a single writer, if any."""
    spec = workload["spec"]
    pod = spec["template"]["spec"]
    claims = writable_claims(pod)
    if not claims:
        return []
    defects = []
    if spec.get("replicas", 1) > 1:
        defects.append(f"replicas {spec['replicas']} allows concurrent writers")
    strategy = spec.get("strategy") or {}
    if strategy.get("type") != "Recreate":
        defects.append(
            f"strategy is {strategy.get('type', 'unset')}; a rolling update starts "
            f"the replacement before the old writer releases {sorted(claims)}")
    if strategy.get("rollingUpdate"):
        defects.append(
            "strategy.rollingUpdate survives the switch to Recreate and the API "
            "server rejects it; set it to null")
    return defects


def fixture(name):
    return yaml.safe_load((FIXTURES / name).read_text())


class RolloutDefectsTest(unittest.TestCase):
    """The checker must bite: every unsafe shape is rejected, sharing is not."""

    def test_rejects_omitted_strategy(self):
        defects = rollout_defects(fixture("omitted-strategy.yaml"))
        self.assertTrue(any("rolling update starts the replacement" in d for d in defects),
                        defects)

    def test_rejects_explicit_rolling_update(self):
        defects = rollout_defects(fixture("explicit-rolling-update.yaml"))
        self.assertTrue(any("strategy is RollingUpdate" in d for d in defects), defects)

    def test_rejects_stale_rolling_update_beside_recreate(self):
        defects = rollout_defects(fixture("stale-rolling-update.yaml"))
        self.assertTrue(any("set it to null" in d for d in defects), defects)

    def test_rejects_two_replicas(self):
        defects = rollout_defects(fixture("two-replicas.yaml"))
        self.assertTrue(any("allows concurrent writers" in d for d in defects), defects)

    def test_accepts_recreate(self):
        self.assertEqual(rollout_defects(fixture("recreate.yaml")), [])

    def test_accepts_read_only_claim(self):
        self.assertEqual(rollout_defects(fixture("read-only-claim.yaml")), [])


class SingleWriterRolloutTest(unittest.TestCase):
    def test_every_single_writer_chart_recreates(self):
        failures = []
        for chart, rationale in sorted(WRITERS.items()):
            self.assertTrue(rationale, chart)
            workloads = chart_workloads(chart)
            self.assertTrue(workloads, f"{chart} renders no workload")
            for workload in workloads:
                name = workload["metadata"]["name"]
                if (chart, name) in UPSTREAM_WORKLOADS:
                    continue
                for defect in rollout_defects(workload):
                    failures.append(f"{chart} {name}: {defect}")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_upstream_workloads_recreate(self):
        for (chart, name), rationale in sorted(UPSTREAM_WORKLOADS.items()):
            with self.subTest(chart=chart, workload=name):
                self.assertTrue(rationale, f"{chart}/{name} has no rationale")
                workload = next(w for w in chart_workloads(chart)
                                if w["metadata"]["name"] == name)
                self.assertEqual((workload["spec"].get("strategy") or {}).get("type"), "Recreate",
                                 f"{chart}/{name} must recreate: the old writer has to exit first")

    def test_no_single_writer_chart_relies_on_the_default_strategy(self):
        discovered = set()
        for chart_meta in sorted(ROOT.glob("charts/apps/*/*/Chart.yaml")):
            chart = str(chart_meta.parent.relative_to(ROOT))
            if not owns_workload(chart):
                continue
            for workload in chart_workloads(chart):
                name = workload["metadata"]["name"]
                if (chart, name) in UPSTREAM_WORKLOADS:
                    continue
                if writable_claims(workload["spec"]["template"]["spec"]):
                    discovered.add(chart)
        self.assertEqual(
            discovered - set(WRITERS), set(),
            "chart mounts a PVC read-write without a WRITERS entry and rationale")
        self.assertEqual(
            set(WRITERS) - discovered, set(),
            "WRITERS lists a chart that no longer mounts a PVC read-write")

    def test_transitioned_deployments_declare_recreate(self):
        for namespace, app in TRANSITIONED:
            chart = f"charts/apps/{namespace}/{app}"
            workload = next(w for w in chart_workloads(chart)
                            if w["metadata"]["name"] == app)
            strategy = workload["spec"].get("strategy") or {}
            self.assertEqual(strategy.get("type"), "Recreate", app)
            # The apply clears the API server's defaulted rollingUpdate; a chart
            # that writes one back would render an object the API server rejects.
            self.assertFalse(strategy.get("rollingUpdate"), app)

    def test_gpu_workloads_keep_recreating(self):
        for namespace, app in [("media-services", "jellyfin"), ("media-services", "plex"),
                              ("home-automation", "frigate")]:
            workload = next(w for w in chart_workloads(f"charts/apps/{namespace}/{app}")
                            if w["metadata"]["name"] == app)
            strategy = workload["spec"]["strategy"]
            self.assertEqual(strategy["type"], "Recreate", app)
            self.assertFalse(strategy.get("rollingUpdate"), app)


if __name__ == "__main__":
    unittest.main()
