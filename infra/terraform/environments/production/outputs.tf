output "mlflow_url" {
  description = "O endereço do servidor do MLflow."
  value       = module.model_registry.mlflow_url
}

output "urls" {
  description = "Os endereços da API e do Gerador de Anúncios."
  value       = module.application.urls
}

output "github_variables" {
  description = "Os comandos que criam as variáveis do GitHub Actions, com a CLI gh."
  value = join("\n", [
    "gh variable set GCP_PROJECT_ID --repo=${var.github_repository} --body=${var.project_id}",
    "gh variable set GCP_REGION --repo=${var.github_repository} --body=${var.region}",
    "gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --repo=${var.github_repository} --body=${module.github_federation.provider_name}",
  ])
}
