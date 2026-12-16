variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

variable "region" {
  description = "A região da VM e do endereço interno dela."
  type        = string
}

variable "zone" {
  description = "A zona da VM, dentro da região."
  type        = string
}

variable "machine_type" {
  description = "O tipo da VM: a e2-micro, com 1 GB de memória, a menor que comporta o Prometheus e o Grafana."
  type        = string
  default     = "e2-micro"
}

variable "network" {
  description = "O ID da rede privada."
  type        = string
}

variable "subnetwork" {
  description = "O ID da sub-rede dos serviços do Cloud Run, onde a VM fica."
  type        = string
}

variable "otlp_source_range" {
  description = "A faixa de endereços que envia as métricas ao Prometheus: a sub-rede do Cloud Run."
  type        = string
}

variable "image_repository" {
  description = "O repositório das imagens do projeto no Artifact Registry, de onde a VM busca as do Prometheus e do Grafana."
  type        = string
}

variable "deployer" {
  description = "Quem implanta, como membro do IAM: as execuções do GitHub Actions."
  type        = string
}

variable "operators" {
  description = "Quem abre o túnel do IAP até o Grafana, como membros do IAM (user:<e-mail>)."
  type        = list(string)
  default     = []
}

variable "grafana_password_version" {
  description = "O número da senha do administrador do Grafana: subir o número gera e grava uma senha nova."
  type        = number
  default     = 1
}
