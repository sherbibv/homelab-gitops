"""Chart-level conventions, asserted rather than described.

A chart either gates its templates on `.Values.enabled` and declares the default in
its values.yaml, or it does neither. A gate without a default renders nothing when
the chart is installed by hand; a default without a gate is a switch that does
nothing. Both are bugs.
"""
import glob
import pathlib
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHARTS = sorted(glob.glob(str(ROOT / "charts/apps/*/*/values.yaml")))


class ChartGatingTest(unittest.TestCase):
    def test_no_chart_polices_itself(self):
        """One switch, in the app-of-apps entry: it decides whether the Application
        exists. A chart that also gates on its own `enabled` has two switches for one
        decision, and the second one is invisible in the cluster."""
        self.assertTrue(CHARTS)
        for values_path in CHARTS:
            chart = pathlib.Path(values_path).parent
            values = yaml.safe_load(open(values_path)) or {}
            templates = " ".join(open(p).read() for p in glob.glob(str(chart / "templates/*")))
            with self.subTest(chart=str(chart.relative_to(ROOT))):
                self.assertNotIn(".Values.enabled", templates)
                self.assertNotIn("enabled", values)

    def test_a_chart_renders_something_of_its_own_or_declares_a_dependency(self):
        for values_path in CHARTS:
            chart = pathlib.Path(values_path).parent
            with self.subTest(chart=str(chart.relative_to(ROOT))):
                self.assertTrue((chart / "Chart.yaml").is_file())
                if list(chart.glob("templates/*.yaml")):
                    continue
                # a wrapper chart: upstream chart vendored as a dependency
                deps = yaml.safe_load((chart / "Chart.yaml").read_text()).get("dependencies") or []
                self.assertTrue(deps, "no templates and no dependencies")

    def test_values_keys_are_in_a_predictable_order(self):
        """enabled, namespace, image, envSecret, ingress, then whatever else.

        Not every chart has every key, but the ones it has appear in that order, so
        two charts can be read side by side.
        """
        order = ["enabled", "namespace", "component", "name", "image", "envSecret", "ingress", "service"]
        for values_path in CHARTS:
            chart = pathlib.Path(values_path).parent
            keys = list(yaml.safe_load(open(values_path)) or {})
            rank = [order.index(k) for k in keys if k in order]
            with self.subTest(chart=str(chart.relative_to(ROOT))):
                self.assertEqual(rank, sorted(rank),
                                 "keys out of order: %s" % [k for k in keys if k in order])


    def test_every_route_declares_its_issuer(self):
        """Omitting issuerName makes ALM fall back to the internal CA, which browsers
        warn about, so every CertificateRequest/IngressRequest names one."""
        templates = glob.glob(str(ROOT / "charts/apps/*/*/templates/certificate-request.yaml"))
        self.assertTrue(templates)
        for path in templates:
            text = open(path).read()
            with self.subTest(template=str(pathlib.Path(path).relative_to(ROOT))):
                self.assertRegex(text, r"issuerName:\s*\S+")

    def test_no_chart_keeps_a_multi_object_workload_file(self):
        stale = glob.glob(str(ROOT / "charts/apps/*/*/templates/workload.yaml"))
        self.assertEqual(stale, [], "Deployment and Service belong in deployment.yaml/service.yaml")


if __name__ == "__main__":
    unittest.main()
