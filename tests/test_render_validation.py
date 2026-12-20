"""Static validation exercises real Helm, never a Kubernetes cluster."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

REPO = Path(__file__).resolve().parents[1]
MODULE = REPO / "ci/scripts/render_validation.py"


def load_module():
    if not MODULE.exists():
        raise AssertionError("enabled-hierarchy renderer is not implemented")
    spec = importlib.util.spec_from_file_location("render_validation", MODULE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def app(name, path, namespace="work", helm=None):
    source = {"repoURL": "https://github.com/sherbibv/homelab-gitops.git",
              "targetRevision": "main", "path": path}
    if helm is not None:
        source["helm"] = helm
    return {"apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
            "metadata": {"name": name, "namespace": "control"},
            "spec": {"source": source, "destination": {
                "namespace": namespace, "server": "https://kubernetes.default.svc"}}}


def chart(root, path, template, values=None):
    directory = root / path
    write(directory / "Chart.yaml", "apiVersion: v2\nname: fixture\nversion: 0.1.0\n")
    write(directory / "values.yaml", yaml.safe_dump(values or {}))
    write(directory / "templates/resources.yaml", template)


@unittest.skipUnless(shutil.which(os.environ.get("HELM", "helm")), "Helm required")
class RenderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def fixture(self):
        write(self.root / "bootstrap/root-app.yaml", yaml.safe_dump(
            app("homelab-master", "charts/master", "control")))
        child = yaml.safe_dump(app("actual-leaf-name", "charts/leaf", "destination"))
        group = yaml.safe_dump(app("group", "charts/group", "group-ns"))
        chart(self.root, "charts/master", group + "---\n{{ if .Values.disabled }}\n" +
              yaml.safe_dump(app("disabled-group", "charts/missing")) + "{{ end }}\n")
        chart(self.root, "charts/group", "apiVersion: v1\nkind: ServiceAccount\nmetadata:\n  name: auxiliary\n---\n" +
              child + "---\n{{ if .Values.disabled }}\n" +
              yaml.safe_dump(app("disabled-leaf", "charts/missing")) + "{{ end }}\n")
        chart(self.root, "charts/leaf", "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: {{ .Release.Name }}\ndata:\n  namespace: {{ .Release.Namespace }}\n")

    def test_cli_only_emits_sanitized_summary_and_errors_and_cleans_temporary_values(self):
        binary = shutil.which(os.environ.get("KUBECONFORM", "kubeconform"))
        if binary is None:
            self.skipTest("real kubeconform has not been installed")
        self.fixture()
        write(self.root / "ci/validation.yaml", (REPO / "ci/validation.yaml").read_text())
        write(self.root / "charts/group/templates/resources.yaml", yaml.safe_dump(app(
            "leaf", "charts/leaf", helm={"values": "private: PRIVATE_CONFIG_SENTINEL\n"})))
        with tempfile.TemporaryDirectory() as private_temp:
            env = dict(os.environ, TMPDIR=private_temp)
            command = [sys.executable, str(MODULE), "--root", str(self.root), "--kubeconform", str(binary)]
            result = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads(result.stdout)
            self.assertEqual(summary["resources"], 4)
            self.assertEqual(summary["schemas"], {"validated": 1, "excepted": 3})
            self.assertNotIn("PRIVATE_CONFIG_SENTINEL", result.stdout + result.stderr)
            self.assertEqual(list(Path(private_temp).iterdir()), [])
            write(self.root / "charts/leaf/templates/resources.yaml", '{{ fail "PRIVATE_CONFIG_SENTINEL" }}')
            result = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Helm render failed", result.stderr)
            self.assertNotIn("PRIVATE_CONFIG_SENTINEL", result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(list(Path(private_temp).iterdir()), [])
            # Parser errors can contain arbitrary values too; never print them.
            write(self.root / "bootstrap/root-app.yaml", 'metadata: [PRIVATE_CONFIG_SENTINEL')
            result = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("PRIVATE_CONFIG_SENTINEL", result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_disabling_group_gates_every_deleted_identity_with_baseline_bound_allowances(self):
        self.fixture()
        module = load_module()
        baseline = module.render_hierarchy(self.root)
        write(self.root / "charts/master/templates/resources.yaml", "")
        candidate = module.render_hierarchy(self.root)
        commit = "a" * 40
        removed = sorted(set(map(module.identity, baseline)) - set(map(module.identity, candidate)))
        self.assertEqual(len(removed), 4)
        policy = {"allow_deletions": []}
        with self.assertRaises(module.ValidationError):
            module.check_deletions(baseline, candidate, policy, commit)
        entries = [dict(baseline_commit=commit, group=g, kind=k, namespace=ns, name=n,
                        reason="Reviewed group retirement") for g, k, ns, n in removed]
        policy["allow_deletions"] = entries
        self.assertEqual(module.check_deletions(baseline, candidate, policy, commit), removed)
        for field, value in [("baseline_commit", "b" * 40), ("namespace", "different"), ("reason", " "),
                             ("baseline_commit", "main"), ("name", "*")]:
            with self.subTest(field=field, value=value):
                broken = {"allow_deletions": [dict(e) for e in entries]}
                broken["allow_deletions"][0][field] = value
                with self.assertRaises(module.ValidationError):
                    module.check_deletions(baseline, candidate, broken, commit)
        # A baseline version-only transition is not a deletion of the API identity.
        changed_version = [dict(r, apiVersion="argoproj.io/v1beta1") if r["kind"] == "Application" else r for r in baseline]
        self.assertEqual(module.check_deletions(baseline, changed_version, {"allow_deletions": []}, commit), [])

    def test_empty_namespace_destination_change_requires_deletion_allowance(self):
        self.fixture()
        write(self.root / "charts/leaf/templates/resources.yaml", """apiVersion: v1
kind: ConfigMap
metadata:
  name: {{ .Release.Name }}
  namespace: ''
""")
        module = load_module()
        baseline = module.render_hierarchy(self.root)
        path = self.root / "charts/group/templates/resources.yaml"
        write(path, path.read_text().replace("namespace: destination", "namespace: new-destination"))
        candidate = module.render_hierarchy(self.root)
        with self.assertRaisesRegex(module.ValidationError, "unapproved resource deletions.*ConfigMap.*destination.*actual-leaf-name"):
            module.check_deletions(baseline, candidate, {"allow_deletions": []}, "a" * 40)
        self.assertIn(("", "ConfigMap", "destination", "actual-leaf-name"), set(map(module.identity, baseline)))
        self.assertIn(("", "ConfigMap", "new-destination", "actual-leaf-name"), set(map(module.identity, candidate)))

    def test_identities_keep_cluster_resources_unscoped_and_reject_duplicates(self):
        self.fixture()
        write(self.root / "charts/leaf/templates/resources.yaml", """apiVersion: v1
kind: Namespace
metadata:
  name: destination
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: global
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: test
subjects: []
---
apiVersion: secrets.hashicorp.com/v1beta1
kind: VaultAuth
metadata:
  name: auth
""")
        module = load_module()
        resources = module.render_hierarchy(self.root)
        identities = {module.identity(r) for r in resources}
        self.assertIn(("", "Namespace", "", "destination"), identities)
        self.assertIn(("rbac.authorization.k8s.io", "ClusterRoleBinding", "", "global"), identities)
        self.assertIn(("secrets.hashicorp.com", "VaultAuth", "destination", "auth"), identities)
        path = self.root / "charts/leaf/templates/resources.yaml"
        write(path, path.read_text() + "---\n" + path.read_text())
        with self.assertRaises(module.ValidationError):
            module.render_hierarchy(self.root)

    def test_rejects_unsupported_application_sources_without_echoing_data(self):
        self.fixture()
        module = load_module()
        mutations = [
            lambda a: a["spec"].update(sources=[a["spec"]["source"]]),
            lambda a: a["spec"]["source"].update(repoURL="https://private.invalid/SECRET"),
            lambda a: a["spec"]["source"].update(targetRevision="different-unvalidated-revision"),
            lambda a: a["spec"]["source"].update(path="../SECRET"),
            lambda a: a["spec"]["source"].update(path="/SECRET"),
            lambda a: a["spec"]["source"].update(plugin={"name": "SECRET"}),
            lambda a: a["spec"]["source"].update(helm={"fileParameters": [{"name": "SECRET"}]}),
            lambda a: a["spec"]["source"].update(helm={"valueFiles": ["../../../SECRET"]}),
            lambda a: a["spec"]["source"].update(helm={"valuesObject": "SECRET"}),
            lambda a: a["spec"]["source"].update(helm={"parameters": [{"name": "x", "value": {"SECRET": 1}}]}),
            lambda a: a["spec"]["destination"].update(server="https://external.invalid/SECRET"),
            lambda a: a["spec"]["source"].update(path="charts/master"),
        ]
        for mutate in mutations:
            with self.subTest(case=mutations.index(mutate)):
                application = app("bad", "charts/leaf")
                mutate(application)
                write(self.root / "charts/group/templates/resources.yaml", yaml.safe_dump(application))
                with self.assertRaises(module.ValidationError) as error:
                    module.render_hierarchy(self.root)
                self.assertNotIn("SECRET", str(error.exception))

    def test_comma_containing_helm_parameters_fail_closed(self):
        self.fixture()
        chart(self.root, "charts/leaf", """apiVersion: v1
kind: ConfigMap
metadata:
  name: {{ .Release.Name }}
data:
  chosen: {{ .Values.chosen | quote }}
  unrelated: {{ .Values.unrelated | quote }}
""", {"chosen": "original", "unrelated": "unchanged"})
        module = load_module()
        for value in ("abc,def", "abc,unrelated=changed", r"abc\,def", "{abc,def}"):
            for force_string in (False, True):
                with self.subTest(value=value, forceString=force_string):
                    options = {"parameters": [{"name": "chosen", "value": value, "forceString": force_string}]}
                    write(self.root / "charts/group/templates/resources.yaml", yaml.safe_dump(
                        app("actual-leaf-name", "charts/leaf", "destination", options)))
                    with self.assertRaisesRegex(module.ValidationError, "comma-containing Helm parameter values are unsupported") as error:
                        module.render_hierarchy(self.root)
                    self.assertNotIn(value, str(error.exception))

    def test_helm_overrides_follow_argo_precedence_and_render_dependencies(self):
        self.fixture()
        for object_values in (None, {"chosen": "object", "numeric": "object"}):
            with self.subTest(valuesObject=object_values):
                options = {"releaseName": "release-override", "valueFiles": ["override.yaml"],
                           "values": "chosen: inline\nnumeric: inline\n",
                           "parameters": [{"name": "numeric", "value": "001", "forceString": True}]}
                if object_values is not None:
                    options["valuesObject"] = object_values
                write(self.root / "charts/group/templates/resources.yaml", yaml.safe_dump(
                    app("actual-leaf-name", "charts/leaf", "destination", options)))
                write(self.root / "charts/leaf/override.yaml", "chosen: file\nnumeric: file\n")
                write(self.root / "charts/leaf/templates/resources.yaml", """apiVersion: v1
kind: ConfigMap
metadata:
  name: {{ .Release.Name }}
data:
  chosen: {{ .Values.chosen | quote }}
  numeric: {{ .Values.numeric | quote }}
""")
                chart(self.root, "charts/leaf/charts/dependency", """apiVersion: v1
kind: ServiceAccount
metadata:
  name: {{ .Release.Name }}-dependency
""")
                result = load_module().render_hierarchy(self.root)
                config = next(r for r in result if r["kind"] == "ConfigMap")
                self.assertEqual(config["metadata"], {"name": "release-override", "namespace": "destination"})
                self.assertEqual(config["data"], {"chosen": "object" if object_values else "inline", "numeric": "001"})
                self.assertTrue(any(r["metadata"]["name"] == "release-override-dependency" for r in result))

    def test_traverses_only_enabled_hierarchy_with_actual_release_namespace(self):
        self.fixture()
        resources = load_module().render_hierarchy(self.root)
        identities = {(r["kind"], r["metadata"].get("namespace"), r["metadata"]["name"]) for r in resources}
        self.assertEqual(identities, {
            ("Application", "control", "homelab-master"),
            ("Application", "control", "group"),
            ("Application", "control", "actual-leaf-name"),
            ("ServiceAccount", "group-ns", "auxiliary"),
            ("ConfigMap", "destination", "actual-leaf-name"),
        })
        self.assertEqual(next(r for r in resources if r["kind"] == "ConfigMap")["data"]["namespace"], "destination")


class SchemaTests(unittest.TestCase):
    def test_policy_rejects_broad_exceptions_and_mismatched_schema_pins(self):
        module = load_module()
        exception = {"apiVersion": "example.invalid/v1", "kind": "Fixture", "reason": "No upstream schema"}
        cases = [
            ("wildcard version", {"schema_exceptions": [dict(exception, apiVersion="example.invalid/*")]}, "only exact custom"),
            ("wildcard kind", {"schema_exceptions": [dict(exception, kind="*")]}, "only exact custom"),
            ("duplicate", {"schema_exceptions": [exception, dict(exception)]}, "duplicate schema exception"),
            ("core builtin", {"schema_exceptions": [dict(exception, apiVersion="v1", kind="ConfigMap")]}, "only exact custom"),
            ("grouped builtin", {"schema_exceptions": [dict(exception, apiVersion="apps/v1", kind="Deployment")]}, "only exact custom"),
            ("Kubernetes pin", {"kubernetes_version": "1.35.0"}, "schema pins do not match"),
            ("schema revision pin", {"schema_revision": "a" * 40}, "schema pins do not match"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "policy.yaml"
            for name, changes, diagnostic in cases:
                with self.subTest(case=name):
                    policy = {"kubernetes_version": module.KUBERNETES_VERSION,
                              "schema_revision": module.SCHEMA_REVISION, "schema_exceptions": [exception]}
                    policy.update(changes)
                    write(path, yaml.safe_dump(policy))
                    with self.assertRaisesRegex(module.ValidationError, diagnostic):
                        module.load_policy(path)

    def test_strict_real_schema_rejects_unknown_kinds_and_invalid_builtins(self):
        binary = shutil.which(os.environ.get("KUBECONFORM", "kubeconform"))
        if binary is None:
            self.skipTest("real kubeconform has not been installed")
        module = load_module()
        policy = module.load_policy(REPO / "ci/validation.yaml")
        valid = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "fixture"},
                 "data": {"x": "PRIVATE_CONFIG_SENTINEL"}}
        result = module.validate_schemas([valid], binary, policy)
        self.assertEqual(result, {"validated": 1, "excepted": 0})
        for invalid in [dict(valid, unexpected="PRIVATE_CONFIG_SENTINEL"),
                        dict(valid, kind="UnknownKind"),
                        {"apiVersion": "unknown.invalid/v1", "kind": "UnknownKind", "metadata": {"name": "fixture"}},
                        dict(valid, data={"PRIVATE_CONFIG_SENTINEL": [1, 2]})]:
            with self.subTest(kind=invalid["kind"]):
                with self.assertRaises(module.ValidationError) as error:
                    module.validate_schemas([invalid], binary, policy)
                self.assertNotIn("PRIVATE_CONFIG_SENTINEL", str(error.exception))
        custom = {"apiVersion": "argoproj.io/v1alpha1", "kind": "Application", "metadata": {"name": "fixture"}}
        self.assertEqual(module.validate_schemas([valid, custom], binary, policy),
                         {"validated": 1, "excepted": 1})
        custom["apiVersion"] = "argoproj.io/v999"
        with self.assertRaises(module.ValidationError):
            module.validate_schemas([custom], binary, policy)
        # The pinned upstream schema set omits the CRD resource itself.
        crd = {"apiVersion": "apiextensions.k8s.io/v1", "kind": "CustomResourceDefinition", "metadata": {"name": "fixtures.example.test"}}
        self.assertEqual(module.validate_schemas([crd], binary, policy), {"validated": 0, "excepted": 1})


if __name__ == "__main__":
    unittest.main()
