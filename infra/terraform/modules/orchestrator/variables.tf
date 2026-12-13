variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "region" {
  description = "A região do bucket, dos segredos e dos serviços."
  type        = string
}

variable "sql_instance" {
  description = "O nome da instância do Cloud SQL do registro de modelos, onde fica a base do Prefect."
  type        = string
}

variable "sql_connection" {
  description = "O nome da conexão do Cloud SQL, para o socket do servidor."
  type        = string
}

variable "image_repository" {
  description = "O nome do repositório das imagens, de onde o worker lê a imagem dos treinos."
  type        = string
}

variable "deployer" {
  description = "Quem implanta as versões (o GitHub Actions), como membro do IAM: lê a senha do servidor."
  type        = string
}

variable "database_password_version" {
  description = "O número da senha do usuário do banco do Prefect: subir o número gera e grava uma senha nova."
  type        = number
  default     = 1
}

variable "server_password_version" {
  description = "O número da senha do servidor do Prefect: subir o número gera e grava uma senha nova."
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
