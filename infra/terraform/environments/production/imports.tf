# A importação dos recursos que o infra/gcloud/bootstrap.sh do Capítulo 5.1
# criou: cada bloco liga um endereço do código a um recurso que já existe, e o
# plan mostra o que entra no estado, sem recriar nada. Depois do apply, os
# blocos saem no pull request seguinte: o histórico guarda o registro, e o
# código da main serve a um projeto novo. As versões dos segredos não são
# importadas: o Terraform grava versões novas, com senhas que ele gera e que
# não vão para o estado, e o infra/configure.sh acerta os usuários do MLflow

data "google_project" "this" {
  project_id = var.project_id
}

locals {
  p        = var.project_id
  r        = var.region
  deployer = "principalSet://iam.googleapis.com/projects/${data.google_project.this.number}/locations/global/workloadIdentityPools/github/attribute.repository/${var.github_repository}"
  services = [
    "run.googleapis.com", "artifactregistry.googleapis.com", "sqladmin.googleapis.com",
    "sql-component.googleapis.com", "secretmanager.googleapis.com", "storage.googleapis.com",
    "iam.googleapis.com", "sts.googleapis.com", "cloudresourcemanager.googleapis.com",
    "serviceusage.googleapis.com",
  ]
  mlflow_secrets = [
    "mlflow-backend-store-uri", "mlflow-auth-config", "mlflow-admin-password",
    "mlflow-api-password", "mlflow-flask-secret-key",
  ]
  mlflow_account = "serviceAccount:pet-adoption-mlflow@${local.p}.iam.gserviceaccount.com"
}

# --- As APIs ------------------------------------------------------------------

import {
  for_each = toset(local.services)
  to       = module.project.google_project_service.this[each.value]
  id       = "${local.p}/${each.value}"
}

# --- A federação de identidade ------------------------------------------------

import {
  to = module.github_federation.google_iam_workload_identity_pool.github
  id = "projects/${local.p}/locations/global/workloadIdentityPools/github"
}

import {
  to = module.github_federation.google_iam_workload_identity_pool_provider.github
  id = "projects/${local.p}/locations/global/workloadIdentityPools/github/providers/pet-adoption"
}

# --- O registro das imagens ---------------------------------------------------

import {
  to = module.image_registry.google_artifact_registry_repository.images
  id = "projects/${local.p}/locations/${local.r}/repositories/pet-adoption"
}

# --- O registro de modelos ----------------------------------------------------

import {
  to = module.model_registry.google_sql_database_instance.this
  id = "projects/${local.p}/instances/pet-adoption"
}

import {
  to = module.model_registry.google_sql_database.mlflow
  id = "projects/${local.p}/instances/pet-adoption/databases/mlflow"
}

import {
  to = module.model_registry.google_sql_database.mlflow_auth
  id = "projects/${local.p}/instances/pet-adoption/databases/mlflow_auth"
}

import {
  to = module.model_registry.google_sql_user.mlflow
  id = "${local.p}/pet-adoption/mlflow"
}

import {
  for_each = toset(local.mlflow_secrets)
  to       = module.model_registry.google_secret_manager_secret.this[each.value]
  id       = "projects/${local.p}/secrets/${each.value}"
}

import {
  to = module.model_registry.google_storage_bucket.artifacts
  id = "${local.p}/${local.p}-mlflow"
}

import {
  to = module.model_registry.google_service_account.mlflow
  id = "projects/${local.p}/serviceAccounts/pet-adoption-mlflow@${local.p}.iam.gserviceaccount.com"
}

import {
  to = module.model_registry.google_project_iam_member.mlflow_sql_client
  id = "${local.p} roles/cloudsql.client ${local.mlflow_account}"
}

import {
  for_each = toset(["mlflow-backend-store-uri", "mlflow-auth-config", "mlflow-admin-password", "mlflow-flask-secret-key"])
  to       = module.model_registry.google_secret_manager_secret_iam_member.mlflow[each.value]
  id       = "projects/${local.p}/secrets/${each.value} roles/secretmanager.secretAccessor ${local.mlflow_account}"
}

import {
  to = module.model_registry.google_storage_bucket_iam_member.mlflow
  id = "b/${local.p}-mlflow roles/storage.objectUser ${local.mlflow_account}"
}

import {
  to = module.model_registry.google_cloud_run_v2_service.mlflow
  id = "projects/${local.p}/locations/${local.r}/services/pet-adoption-mlflow"
}

# --- A API e o Gerador de Anúncios --------------------------------------------

import {
  for_each = toset(["api", "ui"])
  to       = module.application.google_service_account.this[each.value]
  id       = "projects/${local.p}/serviceAccounts/pet-adoption-${each.value}@${local.p}.iam.gserviceaccount.com"
}

import {
  to = module.application.google_secret_manager_secret_iam_member.api_password
  id = "projects/${local.p}/secrets/mlflow-api-password roles/secretmanager.secretAccessor serviceAccount:pet-adoption-api@${local.p}.iam.gserviceaccount.com"
}

import {
  for_each = toset(["api", "ui"])
  to       = module.application.google_cloud_run_v2_service.this[each.value]
  id       = "projects/${local.p}/locations/${local.r}/services/pet-adoption-${each.value}"
}

import {
  to = module.application.google_project_iam_member.deployer_run
  id = "${local.p} roles/run.developer ${local.deployer}"
}

import {
  to = module.application.google_artifact_registry_repository_iam_member.deployer
  id = "projects/${local.p}/locations/${local.r}/repositories/pet-adoption roles/artifactregistry.writer ${local.deployer}"
}

import {
  for_each = toset(["api", "ui"])
  to       = module.application.google_service_account_iam_member.deployer[each.value]
  id       = "projects/${local.p}/serviceAccounts/pet-adoption-${each.value}@${local.p}.iam.gserviceaccount.com roles/iam.serviceAccountUser ${local.deployer}"
}
