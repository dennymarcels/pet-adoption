variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "github_repository" {
  description = "O repositório do GitHub que pode entrar, como <usuário>/pet-adoption."
  type        = string
}

variable "state_bucket" {
  description = "O bucket do estado do Terraform, que a conta do plano lê."
  type        = string
}
