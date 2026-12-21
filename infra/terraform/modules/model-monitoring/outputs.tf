output "migration_job" {
  description = "O nome do Job que cria os usuários do banco das predições, que o infra/configure.sh executa."
  value       = google_cloud_run_v2_job.migration.name
}

output "monitoring_account" {
  description = "O e-mail da conta de serviço do monitoramento, com que os Jobs dele rodam."
  value       = google_service_account.this["monitoring"].email
}
