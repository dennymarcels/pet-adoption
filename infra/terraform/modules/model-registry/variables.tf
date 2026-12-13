variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "region" {
  description = "A região do banco, do bucket, dos segredos e do servidor."
  type        = string
}

variable "mlflow_image" {
  description = "A imagem do servidor do MLflow, pelo espelho do ghcr.io, fixada pelo digest."
  type        = string
}

variable "database_password_version" {
  description = "O número da senha do usuário do banco: subir o número gera e grava uma senha nova."
  type        = number
  default     = 1
}

variable "network" {
  description = "O ID da rede privada, onde fica o banco."
  type        = string
}

variable "subnetwork" {
  description = "O ID da sub-rede por onde o serviço sai para a rede privada."
  type        = string
}
