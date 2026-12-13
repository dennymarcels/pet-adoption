variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "deployer" {
  description = "Quem publica as imagens, como membro do IAM: as execuções do GitHub Actions."
  type        = string
}

variable "region" {
  description = "A região dos repositórios, a mesma dos serviços."
  type        = string
}
