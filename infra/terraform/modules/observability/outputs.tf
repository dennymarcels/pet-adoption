output "instance" {
  description = "O nome da VM da observabilidade."
  value       = google_compute_instance.this.name
}

output "otlp_endpoint" {
  description = "O receptor OTLP do Prometheus, pelo endereço interno fixo da VM: o destino das métricas da API."
  value       = "http://${google_compute_address.this.address}:9090/api/v1/otlp/v1/metrics"
}

output "grafana_tunnel" {
  description = "O comando que abre o túnel do IAP até o Grafana, em http://localhost:3000."
  value       = "gcloud compute start-iap-tunnel ${google_compute_instance.this.name} 3000 --local-host-port=localhost:3000 --zone=${var.zone} --project=${var.project_id}"
}

output "grafana_password_secret" {
  description = "O segredo da senha do administrador do Grafana."
  value       = google_secret_manager_secret.grafana_password.secret_id
}
