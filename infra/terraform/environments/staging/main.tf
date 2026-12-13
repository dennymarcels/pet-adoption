# O staging: a API e o Gerador de Anúncios num projeto só deles, onde cada
# versão é conferida antes da produção. As imagens e o modelo são os da
# produção (os registros de imagens e de modelos ficam lá, e a produção concede
# as leituras); o staging não tem banco, MLflow nem orquestrador próprios

# a federação de identidade fica na produção: as contas do Terraform e as
# execuções do workflow Deploy entram aqui pelos papéis deste arquivo
data "google_project" "production" {
  project_id = var.production_project_id
}

locals {
  pool          = "principalSet://iam.googleapis.com/projects/${data.google_project.production.number}/locations/global/workloadIdentityPools/github"
  accounts      = "iam.gserviceaccount.com"
  plan_account  = "serviceAccount:pet-adoption-tf-plan@${var.production_project_id}.${local.accounts}"
  apply_account = "serviceAccount:pet-adoption-tf-apply-staging@${var.production_project_id}.${local.accounts}"
  # o apply da produção lê o número deste projeto, para as leituras que concede
  production_apply_account = "serviceAccount:pet-adoption-tf-apply@${var.production_project_id}.${local.accounts}"
  # o bucket do estado, criado à mão antes do Terraform, pelo nome do README
  state_bucket = "${var.project_id}-tfstate"
}

# só as APIs que o staging usa: o Cloud Run, o IAM, o Cloud Storage (o estado) e
# as que o Terraform e o gcloud consultam
module "project" {
  source     = "../../modules/project"
  project_id = var.project_id
  services = [
    "run.googleapis.com",
    "iam.googleapis.com",
    "storage.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "serviceusage.googleapis.com",
  ]
}

# a API e o Gerador de Anúncios, como na produção; a senha da API no MLflow é a
# da produção, e a leitura dela fica lá
module "application" {
  source     = "../../modules/application"
  project_id = var.project_id
  region     = var.region
  deployer   = "${local.pool}/attribute.access/deploy"

  depends_on = [module.project]
}

# --- O Terraform no staging ----------------------------------------------------

# o plano só lê, como na produção
resource "google_project_iam_member" "plan" {
  for_each = toset(["roles/viewer", "roles/iam.securityReviewer"])

  project = var.project_id
  role    = each.value
  member  = local.plan_account
}

resource "google_storage_bucket_iam_member" "plan_state" {
  bucket = local.state_bucket
  role   = "roles/storage.objectViewer"
  member = local.plan_account
}

# o apply do staging administra cada serviço do staging, sem o papel de dono,
# e não tem papel na produção
resource "google_project_iam_member" "apply" {
  for_each = toset([
    "roles/iam.serviceAccountAdmin",
    "roles/iam.serviceAccountUser",
    "roles/resourcemanager.projectIamAdmin",
    "roles/run.admin",
    "roles/serviceusage.serviceUsageAdmin",
    "roles/storage.admin",
  ])

  project = var.project_id
  role    = each.value
  member  = local.apply_account
}

resource "google_project_iam_member" "production_apply_browser" {
  project = var.project_id
  role    = "roles/browser"
  member  = local.production_apply_account
}
