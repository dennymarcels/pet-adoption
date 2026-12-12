output "project_number" {
  description = "O número do projeto, que a federação de identidade usa nos nomes."
  value       = data.google_project.this.number
}
