output "urls" {
  description = "Os endereços da API e do Gerador de Anúncios."
  value       = { for key, service in google_cloud_run_v2_service.this : key => service.uri }
}

output "api_account" {
  description = "A conta de serviço da API, como membro do IAM."
  value       = google_service_account.this["api"].member
}
