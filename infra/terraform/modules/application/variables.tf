variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "region" {
  description = "A região dos serviços."
  type        = string
}

# no staging, o segredo é o da produção, e a leitura fica na produção, que é a
# dona dele: o valor fica nulo
variable "mlflow_api_password_secret" {
  description = "O segredo da senha da API no MLflow, como projects/<projeto>/secrets/<nome>, ou nulo."
  type        = string
  default     = null
}

variable "deployer" {
  description = "Quem implanta, como membro do IAM: as execuções do GitHub Actions."
  type        = string
}
