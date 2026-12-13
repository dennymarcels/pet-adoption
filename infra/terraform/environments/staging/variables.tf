variable "project_id" {
  description = "O ID do projeto do Google Cloud do staging."
  type        = string
}

variable "region" {
  description = "A região de todos os recursos, a mesma da produção."
  type        = string
}

variable "production_project_id" {
  description = "O ID do projeto da produção, onde ficam a federação de identidade e os registros de imagens e de modelos."
  type        = string
}
