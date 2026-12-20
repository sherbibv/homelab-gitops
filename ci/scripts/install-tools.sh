#!/usr/bin/env bash
# CI tools are Linux x86_64 archives pinned by version and SHA-256.
set -euo pipefail
output="${1:?usage: install-tools.sh OUTPUT_DIRECTORY}"
mkdir -p "$output"
output="$(cd "$output" && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
install_tool() {
  local name="$1" url="$2" digest="$3"
  curl --fail --silent --show-error --location --retry 3 "$url" -o "$scratch/archive.tar.gz"
  printf '%s  %s\n' "$digest" "$scratch/archive.tar.gz" | sha256sum --check --status
  tar -xzf "$scratch/archive.tar.gz" -C "$output" "$name"
  chmod +x "$output/$name"
}
install_tool kubeconform \
  https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz \
  9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883
install_tool gitleaks \
  https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
  551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
