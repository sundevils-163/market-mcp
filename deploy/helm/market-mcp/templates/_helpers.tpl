{{- define "market-mcp.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "market-mcp.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "market-mcp.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "market-mcp.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "market-mcp.selectorLabels" -}}
app.kubernetes.io/name: {{ include "market-mcp.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "market-mcp.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "market-mcp.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{- define "market-mcp.image" -}}
{{- printf "%s:%s" .Values.image.repository (default .Chart.AppVersion .Values.image.tag) }}
{{- end }}

{{/*
Validates the server_auth Secret reference. The server never runs without authentication, and its
credentials never come from values.
*/}}
{{- define "market-mcp.validateServerAuth" -}}
{{- $sa := .Values.serverAuth | default dict }}
{{- if not $sa.existingSecret }}{{ fail "serverAuth.existingSecret is required: name the Secret that holds the MCP server username and password" }}{{ end }}
{{- if not $sa.usernameKey }}{{ fail "serverAuth.usernameKey is required: the key in serverAuth.existingSecret that holds the username" }}{{ end }}
{{- if not $sa.passwordKey }}{{ fail "serverAuth.passwordKey is required: the key in serverAuth.existingSecret that holds the password" }}{{ end }}
{{- end }}

{{/*
"true" when the FRED key is wired in. Fails when FRED is enabled without the Secret that holds the
key; the key never comes from values.
*/}}
{{- define "market-mcp.fredEnabled" -}}
{{- $f := .Values.fred | default dict }}
{{- if $f.enabled }}
{{- if not $f.existingSecret }}{{ fail "fred.existingSecret is required when fred.enabled=true: name the Secret that holds the FRED API key" }}{{ end }}
{{- if not $f.key }}{{ fail "fred.key is required when fred.enabled=true: the key in fred.existingSecret that holds the FRED API key" }}{{ end -}}
true
{{- end }}
{{- end }}

{{/*
"true" when the SEC User-Agent is wired in. Fails when SEC is enabled without the Secret that holds
the value; the value never comes from values.
*/}}
{{- define "market-mcp.secEnabled" -}}
{{- $s := .Values.sec | default dict }}
{{- if $s.enabled }}
{{- if not $s.existingSecret }}{{ fail "sec.existingSecret is required when sec.enabled=true: name the Secret that holds the SEC User-Agent" }}{{ end }}
{{- if not $s.key }}{{ fail "sec.key is required when sec.enabled=true: the key in sec.existingSecret that holds the SEC User-Agent" }}{{ end -}}
true
{{- end }}
{{- end }}
