# As APIs do Google Cloud que o projeto usa: o Cloud Run, o registro das
# imagens, o Cloud SQL, o Secret Manager, o Cloud Storage, o IAM, a troca de
# tokens do GitHub (o STS), que a federação de identidade usa, e as que o
# próprio Terraform e o gcloud consultam: as permissões do projeto (o Resource
# Manager) e as APIs ativas (o Service Usage); a rede privada (o Compute
# Engine) e o acesso privado do banco a ela (o Service Networking)
locals {
  services = toset([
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
  ])
}

resource "google_project_service" "this" {
  for_each = local.services

  project = var.project_id
  service = each.value
  # desligar uma API apaga os recursos dela: retirar a API do código não a
  # desliga no projeto
  disable_on_destroy = false
}

# o projeto, para o número dele
data "google_project" "this" {
  project_id = var.project_id
}
