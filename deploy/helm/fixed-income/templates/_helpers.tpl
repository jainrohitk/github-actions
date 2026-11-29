{{- define "fixed-income.labels" -}}
app.kubernetes.io/name: fixed-income-api
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}
