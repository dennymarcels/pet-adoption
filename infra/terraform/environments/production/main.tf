# A produção: as APIs, a rede privada, a entrada do GitHub Actions, os registros
# de imagens e de modelos, o orquestrador e os serviços da API e do Gerador de
# Anúncios, a observabilidade e o monitoramento do modelo

locals {
  # a imagem oficial do MLflow, na versão do uv.lock, com os pacotes do Cloud
  # Storage e do PostgreSQL (a variante -full), fixada pelo digest
  mlflow_image = "mlflow/mlflow:v3.17.2-full@sha256:f922dce73c12026ce7e6b8e3e0740a657db3162910d4368f67dddc86af8b3d10"
  # a imagem oficial do PostgreSQL, na versão do Cloud SQL, a mesma do Compose,
  # fixada pelo digest; o Cloud Run a busca direto no Docker Hub
  postgres_image = "docker.io/library/postgres:17.12@sha256:1b1eb5b6a5814539681da4115da7c68dba070af277f94e0a771b05d3b2ff4b3a"
}

module "project" {
  source     = "../../modules/project"
  project_id = var.project_id
}

module "github_federation" {
  source            = "../../modules/github-federation"
  project_id        = var.project_id
  github_repository = var.github_repository
  # o bucket do estado, criado à mão antes do Terraform, pelo nome do README
  state_bucket = "${var.project_id}-tfstate"

  depends_on = [module.project]
}

module "image_registry" {
  source     = "../../modules/image-registry"
  project_id = var.project_id
  region     = var.region
  deployer   = module.github_federation.deployer_principal

  depends_on = [module.project]
}

module "network" {
  source     = "../../modules/network"
  project_id = var.project_id
  region     = var.region

  depends_on = [module.project]
}

module "model_registry" {
  source       = "../../modules/model-registry"
  project_id   = var.project_id
  region       = var.region
  mlflow_image = "${module.image_registry.ghcr_mirror}/${local.mlflow_image}"
  network      = module.network.network
  subnetwork   = module.network.subnetwork

  # o banco só ganha o endereço privado depois do acesso privado aos serviços
  depends_on = [module.project, module.network]
}

module "orchestrator" {
  source           = "../../modules/orchestrator"
  project_id       = var.project_id
  region           = var.region
  sql_instance     = module.model_registry.sql_instance
  sql_connection   = module.model_registry.sql_connection
  network          = module.network.network
  subnetwork       = module.network.subnetwork
  image_repository = module.image_registry.repository_id
  deployer         = module.github_federation.deployer_principal

  depends_on = [module.project]
}

module "application" {
  source                     = "../../modules/application"
  project_id                 = var.project_id
  region                     = var.region
  mlflow_api_password_secret = module.model_registry.api_password_secret
  deployer                   = module.github_federation.deployer_principal
}

module "model_monitoring" {
  source              = "../../modules/model-monitoring"
  project_id          = var.project_id
  region              = var.region
  sql_instance        = module.model_registry.sql_instance
  sql_connection      = module.model_registry.sql_connection
  network             = module.network.network
  subnetwork          = module.network.subnetwork
  data_bucket         = trimprefix(module.orchestrator.data_bucket, "gs://")
  api_account         = module.application.api_account
  worker_account      = module.orchestrator.worker_account
  prefect_auth_secret = module.orchestrator.auth_string_secret
  postgres_image      = local.postgres_image

  depends_on = [module.project]
}

module "observability" {
  source            = "../../modules/observability"
  project_id        = var.project_id
  region            = var.region
  zone              = "${var.region}-a"
  network           = module.network.network
  subnetwork        = module.network.subnetwork
  otlp_source_range = module.network.subnetwork_range
  image_repository  = module.image_registry.repository_id
  deployer          = module.github_federation.deployer_principal
  operators         = var.operators

  # a VM, o firewall e o papel do túnel esperam os papéis do apply que os cria
  depends_on = [module.project, module.github_federation]
}

# a leitura da senha da API ganhou a condição do staging (decisão do módulo)
moved {
  from = module.application.google_secret_manager_secret_iam_member.api_password
  to   = module.application.google_secret_manager_secret_iam_member.api_password[0]
}

# --- O que o staging lê da produção ---------------------------------------------

# o staging usa as imagens e o modelo da produção: o Cloud Run do staging puxa
# as imagens deste registro, e a API do staging entra no MLflow daqui com o
# usuário só de leitura dela. A produção, dona dos recursos, concede as
# leituras, e a conta do apply do staging não tem papel aqui, além de ler o
# número do projeto
data "google_project" "staging" {
  count      = var.staging_project_id == null ? 0 : 1
  project_id = var.staging_project_id
}

resource "google_artifact_registry_repository_iam_member" "staging_images" {
  count      = var.staging_project_id == null ? 0 : 1
  project    = var.project_id
  location   = var.region
  repository = module.image_registry.repository_id
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:service-${data.google_project.staging[0].number}@serverless-robot-prod.iam.gserviceaccount.com"
}

resource "google_secret_manager_secret_iam_member" "staging_api_password" {
  count     = var.staging_project_id == null ? 0 : 1
  secret_id = module.model_registry.api_password_secret
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:pet-adoption-api@${var.staging_project_id}.iam.gserviceaccount.com"
}

resource "google_project_iam_member" "staging_apply_browser" {
  count   = var.staging_project_id == null ? 0 : 1
  project = var.project_id
  role    = "roles/browser"
  member  = "serviceAccount:${module.github_federation.staging_apply_account}"
}

# a publicação das imagens passou do módulo da aplicação para o do registro,
# que o staging não usa: a mesma ligação, sem recriá-la
moved {
  from = module.application.google_artifact_registry_repository_iam_member.deployer
  to   = module.image_registry.google_artifact_registry_repository_iam_member.deployer
}
