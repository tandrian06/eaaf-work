{{- define "work.fullname" -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 45 | trimSuffix "-" -}}
{{- end -}}
{{- define "work.image" -}}
{{- $repository := required "Set image.repository to the built Work image" .repository -}}
{{- if .digest -}}
{{- printf "%s@%s" $repository .digest -}}
{{- else -}}
{{- printf "%s:%s" $repository (required "Set image.tag or image.digest" .tag) -}}
{{- end -}}
{{- end -}}
