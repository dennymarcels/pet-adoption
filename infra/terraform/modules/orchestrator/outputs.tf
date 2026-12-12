output "server_url" {
  description = "O endereço do servidor do Prefect."
  value       = google_cloud_run_v2_service.server.uri
}

output "data_bucket" {
  description = "O bucket dos dados: o remoto do DVC e a zona de chegada dos lotes."
  value       = "gs://${google_storage_bucket.data.name}"
}
