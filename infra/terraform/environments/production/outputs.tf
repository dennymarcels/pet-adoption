output "mlflow_url" {
  description = "O endereço do servidor do MLflow."
  value       = module.model_registry.mlflow_url
}

output "prefect_url" {
  description = "O endereço do servidor do Prefect."
  value       = module.orchestrator.server_url
}

output "data_bucket" {
  description = "O bucket dos dados: o remoto do DVC e a zona de chegada dos lotes."
  value       = module.orchestrator.data_bucket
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
    "gh variable set GCP_TERRAFORM_PLAN_ACCOUNT --repo=${var.github_repository} --body=${module.github_federation.plan_account}",
    "gh variable set GCP_TERRAFORM_APPLY_ACCOUNT --repo=${var.github_repository} --body=${module.github_federation.apply_account}",
  ])
}
