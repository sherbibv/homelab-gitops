#!/bin/bash
# Turns the Vault-provided addresses into the EndpointSlices that make the
# selector-less Services in this namespace resolve. Nothing in git holds an IP:
# the addresses come from the Secret that Vault Secrets Operator keeps in sync
# with kv/core-services/external-targets.
set -u
NS="__NAMESPACE__"
INTERVAL="__INTERVAL__"
SA=/var/run/secrets/kubernetes.io/serviceaccount
API="https://${KUBERNETES_SERVICE_HOST}:${KUBERNETES_SERVICE_PORT}"
k() {
  kubectl --server="$API" --token="$(cat $SA/token)" \
    --certificate-authority="$SA/ca.crt" --namespace="$NS" "$@"
}
while true; do
  for f in /addresses/*; do
    [ -f "$f" ] || continue
    name="$(basename "$f")"
    ip="$(tr -d '\n\r' < "$f")"
    spec="$(cat "/spec/$name" 2>/dev/null || true)"
    [ -n "$ip" ] && [ -n "$spec" ] || continue
    port="${spec%%:*}"
    scheme="${spec#*:}"
    proto="http"
    [ "$scheme" = "https" ] && proto="https"
    cat <<EOF | k apply -f - >/dev/null 2>&1 \
      && echo "$(date -u +%H:%M:%S) synced $name -> $ip:$port ($proto)"
apiVersion: discovery.k8s.io/v1
kind: EndpointSlice
metadata:
  name: $name
  namespace: $NS
  labels:
    kubernetes.io/service-name: $name
    app.kubernetes.io/managed-by: external-endpoint-sync
addressType: IPv4
ports:
  - name: $proto
    port: $port
    protocol: TCP
endpoints:
  - addresses:
      - $ip
    conditions:
      ready: true
EOF
  done

# Prune slices whose target no longer exists in the spec. Driven by the spec
# (git) and not by the Secret, so a Vault hiccup never removes a live route.
if [ -n "$(ls /spec 2>/dev/null)" ]; then
  known="$(ls /spec 2>/dev/null | tr '\n' ' ')"
  for slice in $(k get endpointslice -l app.kubernetes.io/managed-by=external-endpoint-sync \
                   -o jsonpath='{.items[*].metadata.name}' 2>/dev/null); do
    case " $known " in
      *" $slice "*) ;;
      *)
        echo "$(date -u +%H:%M:%S) removing stale slice $slice"
        k delete endpointslice "$slice" --ignore-not-found >/dev/null 2>&1 || true
        ;;
    esac
  done
fi
  sleep "$INTERVAL"
done
