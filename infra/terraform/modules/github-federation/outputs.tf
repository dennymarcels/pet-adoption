output "provider_name" {
  description = "O nome completo do provedor, para a variável GCP_WORKLOAD_IDENTITY_PROVIDER do GitHub."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "repository_principal" {
  description = "Todas as execuções do GitHub Actions do repositório, como membro do IAM."
  value       = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}
