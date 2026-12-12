output "urls" {
  description = "Os endereços da API e do Gerador de Anúncios."
  value       = { for key, service in google_cloud_run_v2_service.this : key => service.uri }
}
