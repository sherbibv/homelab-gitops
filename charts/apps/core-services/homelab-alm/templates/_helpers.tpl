{{- define "homelab-alm.namespace" -}}
{{- if .Values.namespace -}}{{ .Values.namespace }}{{- else -}}{{ .Release.Namespace }}{{- end -}}
{{- end -}}

{{- define "homelab-alm.labels" -}}
app.kubernetes.io/name: {{ .Release.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end -}}

{{- define "homelab-alm.serviceAccountName" -}}
{{- default .Release.Name .Values.serviceAccount.name -}}
{{- end -}}

{{- define "homelab-alm.secretName" -}}
{{- if .Values.vault.secretName -}}
{{ .Values.vault.secretName }}
{{- else if and .Values.vault.staticSecret.enabled .Values.vault.staticSecret.destinationSecretName -}}
{{ .Values.vault.staticSecret.destinationSecretName }}
{{- else -}}
{{ .Release.Name }}
{{- end -}}
{{- end -}}

{{- define "homelab-alm.validateVault" -}}
{{- if and .Values.vault.secretName .Values.vault.staticSecret.enabled -}}
{{- fail "vault.secretName requires vault.staticSecret.enabled=false (refusing to overwrite a pre-existing Secret with VaultStaticSecret)" -}}
{{- end -}}
{{- if and (not .Values.vault.staticSecret.enabled) .Values.vault.secretRef.enabled (not .Values.vault.secretName) -}}
{{- fail "vault.staticSecret.enabled=false requires vault.secretName when vault.secretRef.enabled=true" -}}
{{- end -}}
{{- end -}}

{{- define "homelab-alm.configMapName" -}}
{{- default .Release.Name .Values.vault.configMapName -}}
{{- end -}}

{{- define "homelab-alm.clusterRoleName" -}}
{{- printf "%s-%s-role" .Release.Name (include "homelab-alm.namespace" .) | trunc 253 | trimSuffix "-" -}}
{{- end -}}

{{- define "homelab-alm.clusterRoleBindingName" -}}
{{- printf "%s-%s-rolebinding" .Release.Name (include "homelab-alm.namespace" .) | trunc 253 | trimSuffix "-" -}}
{{- end -}}
