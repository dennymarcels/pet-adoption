variable "project_id" {
  description = "O ID do projeto do Google Cloud da produção."
  type        = string
}

variable "region" {
  description = "A região de todos os recursos."
  type        = string
}

# o projeto do staging, que lê o registro de imagens e a senha da API daqui;
# nulo, sem staging
variable "staging_project_id" {
  description = "O ID do projeto do Google Cloud do staging, ou nulo."
  type        = string
  default     = null
}

variable "github_repository" {
  description = "O repositório do GitHub que implanta, como <usuário>/pet-adoption."
  type        = string
}

# quem abre o túnel do IAP até o Grafana; vazio, ninguém
variable "operators" {
  description = "Quem opera a observabilidade, como membros do IAM (user:<e-mail>)."
  type        = list(string)
  default     = []
}
