import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/home-automation/frigate"
CONFIG = CHART / "files/config.yaml"
HOMEKIT = CHART / "files/go2rtc_homekit.yml"
HELM = os.environ.get("HELM", "helm")


class FrigateWebRtcAndHomeKitTest(unittest.TestCase):
    def test_webrtc_candidate_uses_node_ip_placeholder(self):
        text = CONFIG.read_text()
        self.assertNotRegex(text, r"(?m)^\s*-\s*\"?\d{1,3}(?:\.\d{1,3}){3}:8555\"?\s*$")
        self.assertIn('"{FRIGATE_NODE_IP}:8555"', text)
        config = yaml.safe_load(text)
        self.assertEqual(
            config["go2rtc"]["webrtc"]["candidates"],
            ["{FRIGATE_NODE_IP}:8555", "stun:8555"],
        )

    def test_homekit_is_not_in_frigate_go2rtc_config(self):
        config = yaml.safe_load(CONFIG.read_text())
        self.assertNotIn("homekit", config["go2rtc"])
        hk = yaml.safe_load(HOMEKIT.read_text())["homekit"]
        self.assertEqual(len(hk), 2)
        for camera in hk.values():
            self.assertEqual(camera["pin"], "{FRIGATE_HOMEKIT_PIN}")
            self.assertEqual(camera["pairings"], ["{FRIGATE_HOMEKIT_PAIRING}"])

    def test_seed_init_container_resolves_placeholders(self):
        rendered = subprocess.run(
            [HELM, "template", "frigate", str(CHART), "--namespace", "home-automation"],
            capture_output=True, text=True, check=True,
        ).stdout
        deployment = next(
            doc for doc in yaml.safe_load_all(rendered)
            if isinstance(doc, dict) and doc.get("kind") == "Deployment"
            and doc["metadata"]["name"] == "frigate"
        )
        pod = deployment["spec"]["template"]["spec"]
        seed = next(c for c in pod["initContainers"] if c["name"] == "seed-config")
        env = {e["name"]: e for e in seed["env"]}
        self.assertEqual(env["FRIGATE_NODE_IP"]["valueFrom"]["fieldRef"]["fieldPath"], "status.hostIP")
        for key in ("FRIGATE_HOMEKIT_PIN", "FRIGATE_HOMEKIT_PAIRING"):
            self.assertEqual(env[key]["valueFrom"]["secretKeyRef"]["name"], "frigate-vault")
            self.assertEqual(env[key]["valueFrom"]["secretKeyRef"]["key"], key)
        script = " ".join(seed["args"])
        for key in ("FRIGATE_HOMEKIT_PIN", "FRIGATE_HOMEKIT_PAIRING", "FRIGATE_NODE_IP", "go2rtc_homekit.yml"):
            self.assertIn(key, script)
        main = next(c for c in pod["containers"] if c["name"] == "frigate")
        main_env = {e["name"]: e for e in main["env"]}
        self.assertEqual(main_env["FRIGATE_NODE_IP"]["valueFrom"]["fieldRef"]["fieldPath"], "status.hostIP")
        cm = next(
            doc for doc in yaml.safe_load_all(rendered)
            if isinstance(doc, dict) and doc.get("kind") == "ConfigMap"
            and doc["metadata"]["name"] == "frigate-config"
        )
        self.assertIn("go2rtc_homekit.yml", cm["data"])


if __name__ == "__main__":
    unittest.main()
