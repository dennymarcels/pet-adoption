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

output "grafana_tunnel" {
  description = "O comando que abre o túnel do IAP até o Grafana da produção, em http://localhost:3000."
  value       = module.observability.grafana_tunnel
}

output "otlp_endpoint" {
  description = "O destino das métricas da API da produção: o receptor OTLP do Prometheus."
  value       = module.observability.otlp_endpoint
}

output "github_variables" {
  description = "Os comandos que criam as variáveis do GitHub Actions, com a CLI gh."
  value = join("\n", compact([
    "gh variable set GCP_PROJECT_ID --repo=${var.github_repository} --body=${var.project_id}",
    "gh variable set GCP_REGION --repo=${var.github_repository} --body=${var.region}",
    "gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --repo=${var.github_repository} --body=${module.github_federation.provider_name}",
    "gh variable set GCP_TERRAFORM_PLAN_ACCOUNT --repo=${var.github_repository} --body=${module.github_federation.plan_account}",
    "gh variable set GCP_TERRAFORM_APPLY_ACCOUNT --repo=${var.github_repository} --body=${module.github_federation.apply_account}",
    "gh variable set GCP_TERRAFORM_STAGING_APPLY_ACCOUNT --repo=${var.github_repository} --body=${module.github_federation.staging_apply_account}",
    var.staging_project_id == null ? null : "gh variable set GCP_STAGING_PROJECT_ID --repo=${var.github_repository} --body=${var.staging_project_id}",
    length(var.operators) == 0 ? null : "gh variable set GCP_OPERATORS --repo=${var.github_repository} --body='${jsonencode(var.operators)}'",
  ]))
}
