#!/usr/bin/env python3
"""Mirror Vault KV v2 data into 1Password items, with optional restore/config snapshot."""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VAULT_ADDR = os.environ.get("VAULT_ADDR", "http://vault.core-services.svc:8200").rstrip("/")
VAULT_K8S_ROLE = os.environ.get("VAULT_K8S_ROLE", "vault-sync")
VAULT_K8S_AUTH_MOUNT = os.environ.get("VAULT_K8S_AUTH_MOUNT", "kubernetes")
VAULT_KV_MOUNT = os.environ.get("VAULT_KV_MOUNT", "kv")
OP_CLI = os.environ.get("OP_CLI_PATH", "/opt/op/op")
OP_VAULT = os.environ.get("ONEPASSWORD_VAULT", "homelab")
OP_SERVICE_ACCOUNT_TOKEN = os.environ.get("OP_SERVICE_ACCOUNT_TOKEN", "")
SYNC_INTERVAL = int(os.environ.get("SYNC_INTERVAL", "3600"))
SYNC_MODE = os.environ.get("SYNC_MODE", "sync")
SYNC_TAG = os.environ.get("SYNC_TAG", "vault-sync")
BOOTSTRAP_TAG = os.environ.get("BOOTSTRAP_TAG", "vault-bootstrap")
BOOTSTRAP_TITLE = os.environ.get("BOOTSTRAP_TITLE", "vault-bootstrap")
READY_FILE = os.environ.get("READY_FILE", "/tmp/ready")
SA_TOKEN_PATH = "/var/run/secrets/kubernetes.io/serviceaccount/token"


def log(message):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{ts} {message}", flush=True)


class VaultError(RuntimeError):
    pass


class VaultClient:
    def __init__(self, addr, role=None, auth_mount="kubernetes", token=None, kv_mount="kv"):
        self.addr = addr.rstrip("/")
        self.role = role
        self.auth_mount = auth_mount
        self._static_token = token
        self._token = token
        self._expires = time.monotonic() + 10**9 if token else 0.0
        self.kv = kv_mount

    def _get_token(self):
        if self._static_token:
            return self._static_token
        if not self._token or time.monotonic() >= self._expires:
            self.login()
        return self._token

    def login(self):
        if not self.role:
            raise VaultError("no Vault role configured for Kubernetes auth")
        try:
            jwt = Path(SA_TOKEN_PATH).read_text().strip()
        except OSError as exc:
            raise VaultError(f"cannot read service-account token: {exc}") from None
        resp = self._request("POST", f"auth/{self.auth_mount}/login", {"jwt": jwt, "role": self.role})
        auth = (resp or {}).get("auth") or {}
        token = auth.get("client_token")
        if not token:
            raise VaultError("Vault Kubernetes login returned no token")
        self._token = token
        lease = int(auth.get("lease_duration") or 0)
        self._expires = time.monotonic() + max(60, lease - 60)

    def _request(self, method, path, body=None, params=None):
        url = f"{self.addr}/v1/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {}
        token = None
        login_path = f"auth/{self.auth_mount}/login"
        if path != login_path:
            token = self._get_token()
        if token:
            headers["X-Vault-Token"] = token
        data = json.dumps(body).encode() if body is not None else None
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            exc.close()
            raise VaultError(f"{method} {path}: HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise VaultError(f"{method} {path}: {type(exc).__name__}") from None

    def request(self, method, path, body=None, params=None, allow_404=False):
        attempts = 0
        while True:
            try:
                return self._request(method, path, body, params)
            except VaultError as exc:
                if allow_404 and "HTTP 404" in str(exc):
                    return None
                if "HTTP 403" in str(exc) and not self._static_token and attempts == 0:
                    attempts += 1
                    self._token = None
                    self._expires = 0.0
                    continue
                raise

    def kv_list(self, prefix):
        clean = prefix.rstrip("/")
        path = f"{self.kv}/metadata" + (f"/{urllib.parse.quote(clean, safe='/')}" if clean else "")
        resp = self.request("GET", path, params={"list": "true"}, allow_404=True)
        if not resp:
            return []
        return ((resp.get("data") or {}).get("keys")) or []

    def kv_metadata(self, path):
        q = urllib.parse.quote(path, safe="/")
        return self.request("GET", f"{self.kv}/metadata/{q}", allow_404=True)

    def kv_read(self, path):
        q = urllib.parse.quote(path, safe="/")
        resp = self.request("GET", f"{self.kv}/data/{q}", allow_404=True)
        if not resp:
            return None
        data = (resp.get("data") or {}).get("data")
        return data if isinstance(data, dict) and data else None

    def kv_put(self, path, data):
        q = urllib.parse.quote(path, safe="/")
        self.request("POST", f"{self.kv}/data/{q}", {"data": data})

    def list_all_paths(self):
        out = []

        def walk(prefix):
            for key in self.kv_list(prefix):
                if key.endswith("/"):
                    walk(prefix + key)
                else:
                    out.append(prefix + key)

        walk("")
        return sorted(set(out))


def metadata_state(client, path):
    meta = client.kv_metadata(path)
    if not meta:
        return None
    data = meta.get("data") or {}
    current = data.get("current_version")
    if current is None:
        return ("none",)
    version = (data.get("versions") or {}).get(str(current)) or {}
    deleted = bool(version.get("deletion_time")) or bool(version.get("destroyed"))
    return (
        current,
        version.get("created_time", ""),
        version.get("deletion_time", ""),
        deleted,
    )


def op_env():
    env = dict(os.environ)
    if not env.get("OP_SERVICE_ACCOUNT_TOKEN"):
        if OP_SERVICE_ACCOUNT_TOKEN:
            env["OP_SERVICE_ACCOUNT_TOKEN"] = OP_SERVICE_ACCOUNT_TOKEN
        else:
            raise RuntimeError("OP_SERVICE_ACCOUNT_TOKEN is not set")
    env.setdefault("HOME", "/tmp")
    return env


def run_op(args):
    proc = subprocess.run([OP_CLI, *args], capture_output=True, text=True, env=op_env())
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        short = detail[-1][:200] if detail else "no error output"
        raise RuntimeError(f"op {' '.join(args[:4])} failed: {short}")
    return proc.stdout


def list_items(tag=None):
    args = ["item", "list", "--vault", OP_VAULT, "--format", "json"]
    if tag:
        args += ["--tags", tag]
    raw = run_op(args)
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        raise RuntimeError("op item list returned invalid JSON") from None
    return items if isinstance(items, list) else []


def get_item(item_id):
    raw = run_op(["item", "get", item_id, "--vault", OP_VAULT, "--format", "json"])
    return json.loads(raw)


def write_json_template(obj):
    fd, path = tempfile.mkstemp(prefix="vault-sync-", suffix=".json", dir="/tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh)
    except Exception:
        os.close(fd)
        raise
    return path


def template_fields(data, extra_fields=None):
    fields = [
        {
            "id": "notesPlain",
            "type": "STRING",
            "purpose": "NOTES",
            "label": "notesPlain",
            "value": "",
        }
    ]
    if extra_fields:
        for label, value in sorted(extra_fields.items()):
            if label == "notesPlain":
                continue
            fields.append({"id": f"k{len(fields)}", "type": "CONCEALED", "label": label, "value": str(value)})
    if data is not None:
        for label, value in sorted(data.items()):
            if label == "notesPlain":
                continue
            if not isinstance(value, str):
                value = json.dumps(value)
            fields.append({"id": f"k{len(fields)}", "type": "CONCEALED", "label": label, "value": value})
    return fields


def upsert_item(title, tag, fields, existing_id=None, category="SERVER"):
    template = {"title": title, "category": category, "tags": [tag], "fields": fields}
    path = write_json_template(template)
    try:
        if existing_id:
            run_op(["item", "edit", existing_id, "--vault", OP_VAULT, "--template", path, "--format", "json"])
        else:
            run_op(["item", "create", "--vault", OP_VAULT, "--template", path, "--format", "json"])
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def archive_item(item_id, path):
    run_op(["item", "delete", item_id, "--vault", OP_VAULT, "--archive"])
    log(f"archived {path}")


def managed_items():
    items = list_items(SYNC_TAG)
    by_title = {}
    duplicate_titles = set()
    for item in items:
        title = item.get("title")
        if not title:
            continue
        if title in by_title:
            duplicate_titles.add(title)
        by_title[title] = item
    for title in duplicate_titles:
        by_title.pop(title, None)
        log(f"warning: duplicate managed item title {title}; skipping until resolved")
    return by_title


def sync_pass(client, cache):
    paths = client.list_all_paths()
    managed = managed_items()
    all_items = list_items()
    managed_ids = {i.get("id") for i in managed.values()}
    unmanaged_titles = {
        i.get("title") for i in all_items if i.get("id") not in managed_ids and i.get("title")
    }

    active = set()
    current_paths = set(paths)
    for path in paths:
        state = metadata_state(client, path)
        if state is None:
            continue
        current_version = state[0]
        deleted = state[-1]
        title_exists = path in managed
        changed = cache.get(path) != state or not title_exists
        if deleted:
            if title_exists:
                archive_item(managed[path]["id"], path)
                managed.pop(path, None)
            cache[path] = state
            log(f"deleted {path} (v{current_version})")
            continue
        if not changed:
            active.add(path)
            continue
        if path in unmanaged_titles:
            log(f"warning: item titled {path!r} exists without {SYNC_TAG}; skipping path")
            continue
        data = client.kv_read(path)
        if data is None:
            if title_exists:
                archive_item(managed[path]["id"], path)
                managed.pop(path, None)
            cache[path] = state
            log(f"deleted {path} (empty data at v{current_version})")
            continue
        existing = managed.get(path)
        category = "SERVER"
        if existing and existing.get("category"):
            category = existing["category"]
        upsert_item(path, SYNC_TAG, template_fields(data), existing["id"] if existing else None, category)
        if not existing:
            for item in list_items(SYNC_TAG):
                if item.get("title") == path:
                    managed[path] = item
                    break
        cache[path] = state
        active.add(path)
        log(f"synced {path} (v{current_version}, {len(data)} keys)")

    # Archive managed items whose path is gone (deleted from metadata or never valid).
    for path, item in list(managed.items()):
        if path not in active and path not in current_paths:
            archive_item(item["id"], path)
            managed.pop(path, None)
            cache.pop(path, None)
        elif path not in active and path in current_paths:
            # Present in metadata but skipped/deleted above; archive if still in active items.
            state = metadata_state(client, path)
            if state is None or state[-1]:
                archive_item(item["id"], path)
                managed.pop(path, None)
                cache.pop(path, None)

    # Drop cache entries for paths that vanished.
    for path in list(cache):
        if path not in current_paths:
            cache.pop(path, None)


def run_sync_loop():
    retry = 60
    cache = {}
    while True:
        try:
            client = VaultClient(VAULT_ADDR, role=VAULT_K8S_ROLE, auth_mount=VAULT_K8S_AUTH_MOUNT, kv_mount=VAULT_KV_MOUNT)
            sync_pass(client, cache)
            Path(READY_FILE).write_text("ready\n", encoding="utf-8")
        except Exception as exc:  # keep the worker alive across transient failures
            log(f"sync failed: {type(exc).__name__}: {exc}")
            time.sleep(min(retry, SYNC_INTERVAL))
            continue
        if SYNC_MODE == "sync-once":
            return
        time.sleep(SYNC_INTERVAL)


def custom_fields(item):
    out = {}
    for field in item.get("fields") or []:
        if field.get("purpose"):
            continue
        if field.get("type") != "CONCEALED":
            continue
        label = field.get("label")
        if not label or label in ("notesPlain", "username", "password", "credential"):
            continue
        value = field.get("value", "")
        out[label] = value if isinstance(value, str) else str(value)
    return out


def restore_pass():
    admin_token = os.environ.get("VAULT_TOKEN", "").strip()
    if not admin_token:
        raise RuntimeError("VAULT_TOKEN is required for restore mode")
    client = VaultClient(VAULT_ADDR, token=admin_token, kv_mount=VAULT_KV_MOUNT)
    items = list_items(SYNC_TAG)
    if not items:
        raise RuntimeError("no vault-sync tagged items found")
    restored = 0
    for entry in items:
        item = get_item(entry["id"])
        path = item.get("title")
        if not path:
            continue
        data = custom_fields(item)
        if not data:
            log(f"skip {path}: no secret fields on item")
            continue
        if path == "core-services/homelab-alm":
            resp = client.request("POST", "auth/token/create", {"policies": ["homelab-alm"], "ttl": "0"})
            new_token = ((resp or {}).get("auth") or {}).get("client_token")
            if not new_token:
                raise RuntimeError("failed to mint replacement homelab-alm token")
            data["VAULT_TOKEN"] = new_token
            log("minted replacement token for core-services/homelab-alm")
        client.kv_put(path, data)
        restored += 1
        log(f"restored {path} ({len(data)} keys)")
    log(f"restore complete: {restored} paths")


def snapshot_config():
    init_file = os.environ.get("VAULT_INIT_FILE", "")
    existing = {}
    existing_id = None
    existing_category = "SERVER"
    for item in list_items():
        if item.get("title") == BOOTSTRAP_TITLE:
            existing_id = item.get("id")
            existing_category = item.get("category") or "SERVER"
            full = get_item(existing_id)
            existing = custom_fields(full)
            break

    fields = {}
    # Preserve bootstrap-only material on config refreshes.
    for key in ("unseal_threshold", "root_token"):
        if key in existing:
            fields[key] = existing[key]
    for key, value in existing.items():
        if key.startswith("unseal_key_") or key.startswith("policy_") or key.startswith("role_") or key == "auth_kubernetes_config":
            fields[key] = value

    token = os.environ.get("VAULT_ADMIN_TOKEN", "").strip()
    if init_file:
        data = json.loads(Path(init_file).read_text())
        if data.get("root_token"):
            fields["root_token"] = data["root_token"]
            if not token:
                token = data["root_token"]
        shares = data.get("unseal_keys_b64") or []
        for idx, share in enumerate(shares, start=1):
            fields[f"unseal_key_{idx}"] = share
        if data.get("unseal_threshold") is not None:
            fields["unseal_threshold"] = str(data["unseal_threshold"])
    if not token:
        raise RuntimeError("VAULT_ADMIN_TOKEN or VAULT_INIT_FILE with root_token is required")

    client = VaultClient(VAULT_ADDR, token=token, kv_mount=VAULT_KV_MOUNT)
    policy_list = client.request("GET", "sys/policies/acl", params={"list": "true"}, allow_404=True) or {}
    for name in (policy_list.get("data") or {}).get("keys") or []:
        if name in ("root", "default", "default-ceiling"):
            continue
        pol = client.request("GET", f"sys/policies/acl/{urllib.parse.quote(name, safe='')}", allow_404=True) or {}
        text = (pol.get("data") or {}).get("policy")
        if text:
            fields[f"policy_{name}"] = text
    role_list = client.request("GET", "auth/kubernetes/role", params={"list": "true"}, allow_404=True) or {}
    for name in (role_list.get("data") or {}).get("keys") or []:
        role = client.request("GET", f"auth/kubernetes/role/{urllib.parse.quote(name, safe='')}", allow_404=True) or {}
        rdata = role.get("data")
        if rdata:
            fields[f"role_{name}"] = json.dumps(rdata, sort_keys=True)
    k8s_cfg = client.request("GET", "auth/kubernetes/config", allow_404=True) or {}
    if k8s_cfg.get("data"):
        fields["auth_kubernetes_config"] = json.dumps(k8s_cfg["data"], sort_keys=True)

    upsert_item(BOOTSTRAP_TITLE, BOOTSTRAP_TAG, template_fields(None, fields), existing_id, existing_category)
    log(f"snapshot-config complete: {len(fields)} fields")


def main():
    if SYNC_MODE in ("sync", "sync-once"):
        run_sync_loop()
    elif SYNC_MODE == "restore":
        restore_pass()
    elif SYNC_MODE == "snapshot-config":
        snapshot_config()
    else:
        raise SystemExit(f"unknown SYNC_MODE: {SYNC_MODE}")


if __name__ == "__main__":
    main()
