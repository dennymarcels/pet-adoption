variable "project_id" {
  description = "O ID do projeto do Google Cloud da produção."
  type        = string
}

variable "region" {
  description = "A região de todos os recursos."
  type        = string
}

variable "github_repository" {
  description = "O repositório do GitHub que implanta, como <usuário>/pet-adoption."
  type        = string
}
