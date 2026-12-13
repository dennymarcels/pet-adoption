output "project_number" {
  description = "O número do projeto, que a federação de identidade usa nos nomes."
  value       = data.google_project.this.number
}

output "services" {
  description = "As APIs ligadas no projeto."
  value       = var.services
}
