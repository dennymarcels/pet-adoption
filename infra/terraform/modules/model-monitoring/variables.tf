variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "region" {
  description = "A região dos segredos e do Job da migração."
  type        = string
}

variable "sql_instance" {
  description = "O nome da instância do Cloud SQL do registro de modelos, onde fica o banco das predições."
  type        = string
}

variable "sql_connection" {
  description = "O nome da conexão do Cloud SQL, para o socket da API, do monitoramento e da migração."
  type        = string
}

variable "network" {
  description = "O ID da rede privada, onde fica o banco."
  type        = string
}

variable "subnetwork" {
  description = "O ID da sub-rede por onde o Job da migração sai para a rede privada."
  type        = string
}

variable "data_bucket" {
  description = "O nome do bucket dos dados, de onde o monitoramento lê os rótulos dos lotes."
  type        = string
}

variable "api_account" {
  description = "A conta de serviço da API, como membro do IAM: grava as predições."
  type        = string
}

variable "worker_account" {
  description = "A conta de serviço do worker do Prefect, como membro do IAM: roda os Jobs do monitoramento."
  type        = string
}

variable "postgres_image" {
  description = "A imagem oficial do PostgreSQL, com o psql, para o Job da migração, fixada pelo digest."
  type        = string
}

variable "database_password_version" {
  description = "O número das senhas dos usuários do banco das predições: subir o número gera e grava senhas novas."
  type        = number
  default     = 1
}

variable "prefect_auth_secret" {
  description = "O segredo da senha do servidor do Prefect, que o Job do monitoramento usa para emitir o evento do retreino."
  type        = string
}
