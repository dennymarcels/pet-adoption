output "provider_name" {
  description = "O nome completo do provedor, para a variável GCP_WORKLOAD_IDENTITY_PROVIDER do GitHub."
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "deployer_principal" {
  description = "As execuções do workflow Deploy nas tags de versão e no botão, como membro do IAM."
  value       = "${local.principal}/deploy"
}

output "plan_account" {
  description = "A conta do plano do Terraform, para a variável GCP_TERRAFORM_PLAN_ACCOUNT do GitHub."
  value       = google_service_account.terraform["plan"].email
}

output "apply_account" {
  description = "A conta do apply do Terraform na produção, para a variável GCP_TERRAFORM_APPLY_ACCOUNT do GitHub."
  value       = google_service_account.terraform["apply"].email
}

output "staging_apply_account" {
  description = "A conta do apply do Terraform no staging, para a variável GCP_TERRAFORM_STAGING_APPLY_ACCOUNT do GitHub."
  value       = google_service_account.terraform["apply-staging"].email
}
