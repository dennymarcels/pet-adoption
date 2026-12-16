variable "project_id" {
  description = "O ID do projeto do Google Cloud."
  type        = string
}

# o padrão é a lista da produção: o Cloud Run, o registro das imagens, o Cloud
# SQL, o Secret Manager, o Cloud Storage, o IAM, a troca de tokens do GitHub (o
# STS), que a federação de identidade usa, e as que o próprio Terraform e o
# gcloud consultam: as permissões do projeto (o Resource Manager) e as APIs
# ativas (o Service Usage); a rede privada (o Compute Engine) e o acesso
# privado do banco a ela (o Service Networking); o túnel até a VM da
# observabilidade (o IAP)
variable "services" {
  description = "As APIs do Google Cloud ligadas no projeto."
  type        = set(string)
  default = [
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "sqladmin.googleapis.com",
    "sql-component.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
    "iam.googleapis.com",
    "sts.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "serviceusage.googleapis.com",
    "compute.googleapis.com",
    "servicenetworking.googleapis.com",
    "iap.googleapis.com",
  ]
}
