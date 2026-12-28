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
{{- default .Release.Name .Values.vault.secretName -}}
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
