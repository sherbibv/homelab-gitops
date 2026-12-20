"""qBittorrent's split UDP Service must resolve a real numeric pod port."""
import os
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/media-management/qbittorrent"
HELM = os.environ.get("HELM", "helm")


class QbittorrentPeerServiceTest(unittest.TestCase):
    def test_udp_target_is_numeric_and_follows_configured_peer_port(self):
        values = yaml.safe_load((CHART / "values.yaml").read_text())
        for override in (None, 16881):
            with self.subTest(peer_port=override or values["peerServiceUdp"]["port"]):
                command = [HELM, "template", "qbittorrent", str(CHART),
                           "--namespace", values["namespace"]]
                if override is not None:
                    command.extend(["--set", f"peerServiceUdp.port={override}"])
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                resources = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
                services = {doc["metadata"]["name"]: doc for doc in resources
                            if doc["kind"] == "Service"}
                udp_service = services["qbittorrent-peer-udp"]["spec"]
                udp = udp_service["ports"][0]
                expected_port = (values["peerServiceUdp"]["port"]
                                 if override is None else override)
                # A named target requires a matching UDP container-port name;
                # a numeric target does not depend on pod port declarations.
                self.assertIsInstance(udp["targetPort"], int)
                self.assertEqual(udp["targetPort"], expected_port)
                self.assertEqual(udp["port"], expected_port)
                self.assertEqual(udp["protocol"], "UDP")
                self.assertEqual(udp["nodePort"], values["peerServiceUdp"]["nodePort"])
                self.assertEqual(udp_service["type"], "NodePort")
                # SNAT would mask every peer as the node IP, and libtorrent allows
                # only one inbound connection per IP across the whole client.
                self.assertEqual(udp_service["externalTrafficPolicy"], "Local")
                self.assertEqual(udp_service["selector"],
                                 {"app.kubernetes.io/name": "qbittorrent"})
                # Keep TCP in its separate Service and preserve its mapping.
                tcp_spec = services["qbittorrent-peer"]["spec"]
                self.assertEqual(tcp_spec["externalTrafficPolicy"], "Local")
                tcp = tcp_spec["ports"]
                expected_tcp = values["peerService"]["ports"]
                self.assertEqual(len(tcp), len(expected_tcp))
                for actual, expected in zip(tcp, expected_tcp):
                    self.assertEqual(actual["name"], expected["name"])
                    self.assertEqual(actual["port"], expected["externalPort"])
                    self.assertEqual(actual["targetPort"], expected["name"])
                    self.assertEqual(actual["protocol"], expected["protocol"])
                    self.assertEqual(actual["nodePort"], expected["nodePort"])


if __name__ == "__main__":
    unittest.main()
