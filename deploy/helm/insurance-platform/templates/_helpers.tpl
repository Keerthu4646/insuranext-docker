{{- define "ip.labels" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/part-of: insurance-platform
app.kubernetes.io/managed-by: Helm
app.kubernetes.io/version: {{ .root.Values.global.imageTag | quote }}
{{- end -}}

{{- define "ip.selector" -}}
app.kubernetes.io/name: {{ .name }}
app.kubernetes.io/part-of: insurance-platform
{{- end -}}

{{- define "ip.image" -}}
{{ .root.Values.global.imageRegistry }}/{{ .name }}:{{ .root.Values.global.imageTag }}
{{- end -}}

{{- define "ip.port" -}}
{{- if .svc.port }}{{ .svc.port }}{{ else }}8000{{ end -}}
{{- end -}}

{{- define "ip.podSecurity" -}}
runAsNonRoot: true
runAsUser: 10001
runAsGroup: 10001
fsGroup: 10001
seccompProfile:
  type: RuntimeDefault
{{- end -}}

{{- define "ip.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: ["ALL"]
{{- end -}}

{{/* Env shared by python services: database + common config + secrets */}}
{{- define "ip.pythonEnv" -}}
- name: SERVICE_NAME
  value: {{ .name }}
- name: DATABASE_URL
  valueFrom:
    secretKeyRef: { name: {{ .root.Values.global.existingSecret }}, key: {{ .svc.databaseSecretKey }} }
- name: REDIS_URL
  valueFrom:
    secretKeyRef: { name: {{ .root.Values.global.existingSecret }}, key: REDIS_URL }
{{- end -}}
