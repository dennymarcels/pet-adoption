# A importação dos recursos que o infra/prefect/bootstrap.sh do Capítulo 5.2
# criou: o orquestrador. Os blocos dos recursos do Capítulo 5.1 saíram, depois
# do apply do pull request anterior; estes saem no próximo. As versões dos
# segredos não são importadas: o Terraform grava versões novas, com senhas que
# ele gera e que não vão para o estado, e o infra/configure.sh acerta o usuário
# do treino no MLflow. O valor do token do GitHub continua o mesmo: ele não
# passa pelo Terraform

locals {
  p        = var.project_id
  r        = var.region
  account  = "projects/${local.p}/serviceAccounts/pet-adoption-%s@${local.p}.iam.gserviceaccount.com"
  member   = "serviceAccount:pet-adoption-%s@${local.p}.iam.gserviceaccount.com"
  accessor = "roles/secretmanager.secretAccessor"
}

import {
  to = module.orchestrator.google_storage_bucket.data
  id = "${local.p}/${local.p}-data"
}

import {
  to = module.orchestrator.google_sql_database.prefect
  id = "projects/${local.p}/instances/pet-adoption/databases/prefect"
}

import {
  to = module.orchestrator.google_sql_user.prefect
  id = "${local.p}/pet-adoption/prefect"
}

import {
  for_each = toset(["prefect-database-url", "prefect-auth-string", "mlflow-training-password", "github-token"])
  to       = module.orchestrator.google_secret_manager_secret.this[each.value]
  id       = "projects/${local.p}/secrets/${each.value}"
}

import {
  for_each = toset(["prefect", "worker", "training"])
  to       = module.orchestrator.google_service_account.this[each.value]
  id       = format(local.account, each.value)
}

import {
  to = module.orchestrator.google_project_iam_member.server_sql_client
  id = "${local.p} roles/cloudsql.client ${format(local.member, "prefect")}"
}

import {
  for_each = {
    "server-database-url"        = ["prefect-database-url", "prefect"]
    "server-auth-string"         = ["prefect-auth-string", "prefect"]
    "worker-auth-string"         = ["prefect-auth-string", "worker"]
    "training-auth-string"       = ["prefect-auth-string", "training"]
    "training-training-password" = ["mlflow-training-password", "training"]
    "training-github-token"      = ["github-token", "training"]
  }
  to = module.orchestrator.google_secret_manager_secret_iam_member.this[each.key]
  id = "projects/${local.p}/secrets/${each.value[0]} ${local.accessor} ${format(local.member, each.value[1])}"
}

import {
  to = module.orchestrator.google_project_iam_member.worker_run
  id = "${local.p} roles/run.developer ${format(local.member, "worker")}"
}

import {
  to = module.orchestrator.google_service_account_iam_member.worker_uses_training
  id = "${format(local.account, "training")} roles/iam.serviceAccountUser ${format(local.member, "worker")}"
}

import {
  to = module.orchestrator.google_artifact_registry_repository_iam_member.worker
  id = "projects/${local.p}/locations/${local.r}/repositories/pet-adoption roles/artifactregistry.reader ${format(local.member, "worker")}"
}

import {
  to = module.orchestrator.google_storage_bucket_iam_member.training
  id = "b/${local.p}-data roles/storage.objectUser ${format(local.member, "training")}"
}

import {
  to = module.orchestrator.google_cloud_run_v2_service.server
  id = "projects/${local.p}/locations/${local.r}/services/pet-adoption-prefect"
}

import {
  to = module.orchestrator.google_cloud_run_v2_service.worker
  id = "projects/${local.p}/locations/${local.r}/services/pet-adoption-worker"
}
