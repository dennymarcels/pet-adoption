variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "region" {
  description = "A região dos serviços."
  type        = string
}

variable "image_repository" {
  description = "O nome do repositório das imagens, onde o deploy publica."
  type        = string
}

variable "mlflow_api_password_secret" {
  description = "O segredo da senha da API no MLflow, como projects/<projeto>/secrets/<nome>."
  type        = string
}

variable "deployer" {
  description = "Quem implanta, como membro do IAM: as execuções do GitHub Actions."
  type        = string
}
