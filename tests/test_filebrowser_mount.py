"""Prevent the Filebrowser chart from mounting the node root by default."""
import os
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/apps/utility-services/filebrowser"


def host_filesystem(*args):
    command = [os.environ.get("HELM", "helm"), "template", "filebrowser", str(CHART),
               "--namespace", "utility-services", *args]
    output = subprocess.run(command, capture_output=True, text=True, check=True).stdout
    deployment = next(doc for doc in yaml.safe_load_all(output)
                      if doc and doc.get("kind") == "Deployment"
                      and doc["metadata"]["name"] == "filebrowser")
    volumes = deployment["spec"]["template"]["spec"]["volumes"]
    return next(v["hostPath"] for v in volumes if v["name"] == "host-filesystem")


class FilebrowserMountTest(unittest.TestCase):
    def test_default_mount_is_a_specific_existing_directory(self):
        self.assertEqual(host_filesystem(), {"path": "/srv/appdata/shared", "type": "Directory"})

    def test_mount_can_be_scoped_to_a_different_directory(self):
        self.assertEqual(host_filesystem("--set", "storage.hostFilesPath=/mnt/media/movies"),
                         {"path": "/mnt/media/movies", "type": "Directory"})


if __name__ == "__main__":
    unittest.main()
