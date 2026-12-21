output "server_url" {
  description = "O endereço do servidor do Prefect."
  value       = google_cloud_run_v2_service.server.uri
}

output "data_bucket" {
  description = "O bucket dos dados: o remoto do DVC e a zona de chegada dos lotes."
  value       = "gs://${google_storage_bucket.data.name}"
}

output "auth_string_secret" {
  description = "O segredo da senha do servidor do Prefect, que os Jobs dos fluxos leem."
  value       = google_secret_manager_secret.this["prefect-auth-string"].secret_id
}

output "worker_account" {
  description = "A conta de serviço do worker, como membro do IAM: roda os Jobs com as contas dos fluxos."
  value       = local.worker_account
}
