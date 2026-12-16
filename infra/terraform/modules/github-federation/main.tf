# A entrada do GitHub Actions, sem chave: o Google aceita o token OIDC que o
# GitHub emite para cada execução, só os do repositório do projeto (a
# condição), e dá a cada execução o acesso que o workflow, a referência e o
# ambiente dela pedem, e nenhum outro

locals {
  workflows = "${var.github_repository}/.github/workflows"
  # o acesso de cada execução, pelo token: o plano, a qualquer execução do
  # workflow do Terraform; o apply da produção, só a dele na main, no ambiente
  # infrastructure, que pede a aprovação; o do staging, só a dele na main, no
  # ambiente staging, sem aprovação; o deploy, só o workflow Deploy, nas
  # tags de versão e no botão, que roda da main; nenhum, o resto (outro
  # workflow, outra branch). O assertion.sub termina com o ambiente do job; o
  # começo dele muda com o formato do repositório (com ou sem os IDs), e o
  # repositório já é conferido pela condição do provedor
  access = join(" : ", [
    "assertion.workflow_ref.startsWith('${local.workflows}/terraform.yml@refs/heads/main') && assertion.sub.endsWith(':environment:infrastructure') ? 'apply'",
    "assertion.workflow_ref.startsWith('${local.workflows}/terraform.yml@refs/heads/main') && assertion.sub.endsWith(':environment:staging') ? 'apply-staging'",
    "assertion.workflow_ref.startsWith('${local.workflows}/terraform.yml@') ? 'plan'",
    "assertion.workflow_ref.startsWith('${local.workflows}/deploy.yml@refs/tags/v') || assertion.workflow_ref.startsWith('${local.workflows}/deploy.yml@refs/heads/main') ? 'deploy'",
    "'none'",
  ])
  principal = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.access"
}

resource "google_iam_workload_identity_pool" "github" {
  project                   = var.project_id
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "pet-adoption"
  display_name                       = "pet-adoption"
  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
    "attribute.access"     = local.access
  }
  attribute_condition = "assertion.repository == '${var.github_repository}'"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

# --- As contas do Terraform -----------------------------------------------------

# o plano e o apply de cada ambiente entram como contas de serviço, cada uma com
# os papéis dela; só as execuções com o acesso certo as usam. Os papéis do
# apply do staging ficam no ambiente do staging, que o declara
resource "google_service_account" "terraform" {
  for_each = {
    plan          = "Plano do Terraform"
    apply         = "Apply do Terraform: produção"
    apply-staging = "Apply do Terraform: staging"
  }

  project      = var.project_id
  account_id   = "pet-adoption-tf-${each.key}"
  display_name = each.value
}

resource "google_service_account_iam_member" "terraform" {
  for_each = google_service_account.terraform

  service_account_id = each.value.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "${local.principal}/${each.key}"
}

# o plano só lê: o projeto, as políticas do IAM e o estado, sem os valores dos
# segredos (o leitor não os lê) e sem gravar o bloqueio (o plano da integração
# contínua roda com -lock=false; o apply confere se o estado mudou desde ele)
resource "google_project_iam_member" "plan" {
  for_each = toset(["roles/viewer", "roles/iam.securityReviewer"])

  project = var.project_id
  role    = each.value
  member  = google_service_account.terraform["plan"].member
}

resource "google_storage_bucket_iam_member" "plan_state" {
  bucket = var.state_bucket
  role   = "roles/storage.objectViewer"
  member = google_service_account.terraform["plan"].member
}

# o apply administra cada serviço que o código declara, sem o papel de dono;
# o administrador das políticas do projeto é o mais forte deles: quem o tem
# pode se dar outros papéis, e por isso só o apply aprovado o usa
resource "google_project_iam_member" "apply" {
  for_each = toset([
    "roles/artifactregistry.admin",
    "roles/cloudsql.admin",
    "roles/compute.instanceAdmin.v1",
    "roles/compute.networkAdmin",
    "roles/compute.securityAdmin",
    "roles/iam.serviceAccountAdmin",
    "roles/iam.serviceAccountUser",
    "roles/iam.workloadIdentityPoolAdmin",
    "roles/iap.admin",
    "roles/resourcemanager.projectIamAdmin",
    "roles/run.admin",
    "roles/secretmanager.admin",
    "roles/servicenetworking.networksAdmin",
    "roles/serviceusage.serviceUsageAdmin",
    "roles/storage.admin",
  ])

  project = var.project_id
  role    = each.value
  member  = google_service_account.terraform["apply"].member
}
