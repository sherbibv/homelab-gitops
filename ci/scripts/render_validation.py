#!/usr/bin/env python3
"""Render the enabled Argo hierarchy locally; never contact a Kubernetes cluster."""
import argparse
from collections import Counter
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

import yaml


class ValidationError(Exception):
    """Only constant, sanitized diagnostics belong in this exception."""


def documents(text):
    try:
        result = [item for item in yaml.safe_load_all(text) if item is not None]
    except yaml.YAMLError:
        raise ValidationError("invalid YAML (details suppressed)") from None
    if any(not isinstance(item, dict) for item in result):
        raise ValidationError("resource must be a mapping")
    return result


REPOSITORIES = {
    "https://github.com/sherbibv/homelab-gitops.git",
}


def require(condition, message="unsupported Application shape (details suppressed)"):
    if not condition:
        raise ValidationError(message)


def local_path(root, base, value):
    require(isinstance(value, str) and bool(value) and not Path(value).is_absolute(),
            "path must be repository-local")
    path = (base / value).resolve()
    require(path.is_relative_to(root) and path.exists(), "path must exist inside repository")
    return path


def run(command, **kwargs):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=120, **kwargs)
    except (OSError, subprocess.TimeoutExpired):
        raise ValidationError("validation subprocess unavailable or timed out (details suppressed)") from None


def application_options(resource):
    spec = resource.get("spec")
    require(isinstance(spec, dict) and "sources" not in spec)
    source = spec.get("source")
    require(isinstance(source, dict) and not set(source) - {"repoURL", "targetRevision", "path", "helm"})
    require(source.get("repoURL") in REPOSITORIES, "external Application repository is unsupported")
    destination = spec.get("destination")
    require(isinstance(destination, dict) and not set(destination) - {"namespace", "server"})
    require(destination.get("server") == "https://kubernetes.default.svc")
    require(isinstance(destination.get("namespace"), str) and bool(destination["namespace"]))
    options = source.get("helm", {})
    require(isinstance(options, dict) and not set(options) - {"releaseName", "valueFiles", "values", "valuesObject", "parameters"})
    require(isinstance(options.get("releaseName", resource["metadata"]["name"]), str))
    require(isinstance(options.get("valueFiles", []), list))
    require("values" not in options or isinstance(options["values"], str))
    require("valuesObject" not in options or isinstance(options["valuesObject"], dict))
    require(isinstance(options.get("parameters", []), list))
    for parameter in options.get("parameters", []):
        require(isinstance(parameter, dict) and not set(parameter) - {"name", "value", "forceString"})
        require(isinstance(parameter.get("name"), str) and bool(parameter["name"]))
        require(isinstance(parameter.get("value"), str))
        require("," not in parameter["value"], "comma-containing Helm parameter values are unsupported")
        require(isinstance(parameter.get("forceString", False), bool))
    return source, destination["namespace"], options


# Scope is needed for API identity, not a schema exemption.
CLUSTER_KINDS = {
    "Namespace", "Node", "PersistentVolume", "ComponentStatus", "ClusterRole", "ClusterRoleBinding",
    "CustomResourceDefinition", "APIService", "StorageClass", "VolumeAttachment", "CSIDriver", "CSINode",
    "RuntimeClass", "PriorityClass", "ValidatingWebhookConfiguration", "MutatingWebhookConfiguration",
    "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding", "MutatingAdmissionPolicy",
    "MutatingAdmissionPolicyBinding", "CertificateSigningRequest", "ClusterTrustBundle", "IngressClass",
    "ClusterIssuer", "GatewayClass", "DeviceClass", "ResourceSlice", "VolumeAttributesClass",
    "IPAddress", "ServiceCIDR", "FlowSchema", "PriorityLevelConfiguration",
}


def identity(resource):
    api_version = resource.get("apiVersion")
    kind = resource.get("kind")
    metadata = resource.get("metadata")
    require(isinstance(api_version, str) and bool(api_version) and isinstance(kind, str) and bool(kind),
            "resource is missing apiVersion or kind")
    require(isinstance(metadata, dict) and isinstance(metadata.get("name"), str) and bool(metadata["name"]),
            "resource requires an explicit metadata.name")
    require(isinstance(metadata.get("namespace", ""), str), "resource namespace must be a string")
    return (api_version.split("/")[0] if "/" in api_version else "", kind,
            metadata.get("namespace", ""), metadata["name"])


def render_hierarchy(root):
    root = Path(root).resolve()
    resources = documents(local_path(root, root, "bootstrap/root-app.yaml").read_text())
    require(len(resources) == 1 and resources[0].get("kind") == "Application", "bootstrap must contain one Application")
    root_source, _, _ = application_options(resources[0])
    revision = root_source.get("targetRevision")
    require(revision in {"main", "release"}, "unsupported bootstrap revision")
    pending: list[tuple[dict, tuple[Path, ...]]] = [(resources[0], ())]
    seen = set()
    while pending:
        resource, ancestry = pending.pop(0)
        key = identity(resource)
        require(key not in seen, "duplicate resource identity in enabled hierarchy")
        seen.add(key)
        if (resource.get("apiVersion"), resource.get("kind")) != ("argoproj.io/v1alpha1", "Application"):
            continue
        source, namespace, options = application_options(resource)
        require(source.get("targetRevision") == revision,
                "Application revision differs from bootstrap; cannot validate a different Git snapshot")
        chart = local_path(root, root, source.get("path"))
        require((chart / "Chart.yaml").is_file(), "Application source must be a Helm chart")
        require(chart not in ancestry, "Application source cycle detected")
        # Helm reads chart contents itself; do not allow symlinks to escape the repo.
        require(all(p.resolve().is_relative_to(root) for p in chart.rglob("*") if p.is_symlink()),
                "chart symlink escapes repository")
        command = [os.environ.get("HELM", "helm"), "template", options.get("releaseName", resource["metadata"]["name"]),
                   str(chart), "--namespace", namespace,
                   "--kube-version", "1.36.0", "--include-crds"]
        for value_file in options.get("valueFiles", []):
            command.extend(["--values", str(local_path(root, chart, value_file))])
        with tempfile.TemporaryDirectory(prefix="homelab-validation-") as temporary:
            require(not Path(temporary).resolve().is_relative_to(root), "temporary directory must be outside repository")
            if "valuesObject" in options or "values" in options:
                value_path = Path(temporary) / "values.yaml"
                value_path.write_text(yaml.safe_dump(options["valuesObject"]) if "valuesObject" in options else options["values"])
                command.extend(["--values", str(value_path)])
            for parameter in options.get("parameters", []):
                flag = "--set-string" if parameter.get("forceString", False) else "--set"
                command.extend([flag, parameter["name"] + "=" + parameter["value"]])
            rendered = run(command)
        if rendered.returncode:
            raise ValidationError("Helm render failed (details suppressed)")
        children = documents(rendered.stdout)
        for child in children:
            identity(child)
            if child["kind"] not in CLUSTER_KINDS and not child["metadata"].get("namespace"):
                child["metadata"]["namespace"] = namespace
        resources.extend(children)
        pending.extend((child, (*ancestry, chart)) for child in children)
    return resources


KUBERNETES_VERSION = "1.36.0"
SCHEMA_REVISION = "8f3a9bddccbbf525cf0ec3580f752659011e1fa8"
SCHEMA_LOCATION = (
    "https://raw.githubusercontent.com/yannh/kubernetes-json-schema/"
    + SCHEMA_REVISION + "/v1.36.0-standalone-strict/{{.ResourceKind}}{{.KindSuffix}}.json"
)
BUILTIN_GROUPS = {"apps", "batch", "autoscaling", "policy", "rbac.authorization.k8s.io",
                  "apiextensions.k8s.io", "apiregistration.k8s.io", "networking.k8s.io",
                  "storage.k8s.io", "admissionregistration.k8s.io", "scheduling.k8s.io",
                  "node.k8s.io", "certificates.k8s.io", "coordination.k8s.io",
                  "discovery.k8s.io", "events.k8s.io", "flowcontrol.apiserver.k8s.io",
                  "resource.k8s.io", "authentication.k8s.io", "authorization.k8s.io"}


def load_policy(path):
    loaded = documents(Path(path).read_text())
    require(len(loaded) == 1, "policy must contain one mapping")
    policy = loaded[0]
    require(not set(policy) - {"kubernetes_version", "schema_revision", "schema_exceptions", "allow_deletions"},
            "unknown validation policy setting")
    require(policy.get("kubernetes_version") == KUBERNETES_VERSION and policy.get("schema_revision") == SCHEMA_REVISION,
            "validation schema pins do not match renderer")
    exceptions = policy.get("schema_exceptions", [])
    require(isinstance(exceptions, list), "schema exceptions must be a list")
    seen = set()
    for exception in exceptions:
        require(isinstance(exception, dict) and set(exception) == {"apiVersion", "kind", "reason"},
                "schema exception requires exact apiVersion, kind and reason")
        require(all(isinstance(v, str) and v.strip() for v in exception.values()), "schema exception values must be nonempty strings")
        version, kind = exception["apiVersion"], exception["kind"]
        is_crd = (version, kind) == ("apiextensions.k8s.io/v1", "CustomResourceDefinition")
        require("/" in version and (version.split("/")[0] not in BUILTIN_GROUPS or is_crd) and "*" not in version + kind,
                "only exact custom resource schema exceptions are permitted")
        require((version, kind) not in seen, "duplicate schema exception")
        seen.add((version, kind))
    require(isinstance(policy.get("allow_deletions", []), list), "deletion allowances must be a list")
    return policy


def validate_schemas(resources, kubeconform, policy):
    version = run([str(kubeconform), "-v"])
    require(version.returncode == 0 and version.stdout.strip() == "v0.8.0", "kubeconform v0.8.0 is required")
    exceptions = {(e["apiVersion"], e["kind"]) for e in policy.get("schema_exceptions", [])}
    checked = [r for r in resources if (r["apiVersion"], r["kind"]) not in exceptions]
    if checked:
        result = run([str(kubeconform), "-strict", "-kubernetes-version", KUBERNETES_VERSION,
                      "-schema-location", SCHEMA_LOCATION, "-summary", "-output", "json"],
                     input=yaml.safe_dump_all(checked))
        require(result.returncode == 0, "strict schema validation failed (details suppressed)")
        try:
            summary = json.loads(result.stdout)["summary"]
        except (ValueError, KeyError, TypeError):
            raise ValidationError("invalid schema validator response (details suppressed)") from None
        require(summary == {"valid": len(checked), "invalid": 0, "errors": 0, "skipped": 0},
                "schema validator did not validate every required resource")
    return {"validated": len(checked), "excepted": len(resources) - len(checked)}


def deletion_allowances(policy):
    allowances = set()
    for entry in policy.get("allow_deletions", []):
        require(isinstance(entry, dict) and set(entry) == {
            "baseline_commit", "group", "kind", "namespace", "name", "reason"},
            "deletion allowance requires baseline_commit, exact group/kind/namespace/name and reason")
        require(all(isinstance(value, str) for value in entry.values()), "deletion allowance fields must be strings")
        require(re.fullmatch(r"[0-9a-f]{40}", entry["baseline_commit"]) is not None,
                "deletion allowance requires a full baseline commit SHA")
        require(entry["reason"].strip() and entry["kind"].strip() and entry["name"].strip(),
                "deletion allowance requires nonempty kind, name and reason")
        key = tuple(entry[field] for field in ("group", "kind", "namespace", "name"))
        require(not any("*" in field for field in key), "wildcard deletion allowances are forbidden")
        allowance = (entry["baseline_commit"], key)
        require(allowance not in allowances, "duplicate deletion allowance")
        allowances.add(allowance)
    return allowances


def check_deletions(baseline, candidate, policy, baseline_commit):
    allowances = deletion_allowances(policy)
    removed = sorted(set(map(identity, baseline)) - set(map(identity, candidate)))
    denied = [key for key in removed if (baseline_commit, key) not in allowances]
    require(not denied, "unapproved resource deletions (group/kind/namespace/name): " + json.dumps(denied))
    return removed


def baseline_head(root):
    result = run(["git", "-C", str(root), "rev-parse", "--verify", "HEAD"])
    require(result.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", result.stdout.strip()) is not None,
            "baseline must have a valid Git HEAD")
    return result.stdout.strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--baseline-root", type=Path)
    parser.add_argument("--kubeconform", required=True, type=Path)
    parser.add_argument("--policy", type=Path, help="default: <root>/ci/validation.yaml")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve()
        policy = load_policy(args.policy or root / "ci/validation.yaml")
        deletion_allowances(policy)
        candidate = render_hierarchy(root)
        schemas = validate_schemas(candidate, args.kubeconform, policy)
        summary = {"resources": len(candidate),
                   "kinds": dict(sorted(Counter(r["kind"] for r in candidate).items())), "schemas": schemas}
        if args.baseline_root is not None:
            baseline = render_hierarchy(args.baseline_root)
            removed = check_deletions(baseline, candidate, policy, baseline_head(args.baseline_root))
            previous = {identity(r): r for r in baseline}
            current = {identity(r): r for r in candidate}
            summary["comparison"] = {
                "baseline_resources": len(baseline), "deleted": removed,
                "added": sorted(current.keys() - previous.keys()),
                "changed": sorted(key for key in current.keys() & previous.keys() if current[key] != previous[key]),
            }
        print(json.dumps(summary, sort_keys=True))
        return 0
    except ValidationError as error:
        print("validation failed: " + str(error), file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        # Do not let parser/file/subprocess errors expose manifest or configuration data.
        print("validation failed: invalid input or unavailable file (details suppressed)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
