# Os testes de plano do orquestrador, com o provedor do Google simulado e o
# random de verdade, como os do registro de modelos

mock_provider "google" {}

variables {
  project_id       = "projeto-de-teste"
  region           = "southamerica-east1"
  sql_instance     = "pet-adoption-mlflow"
  sql_connection   = "projeto-de-teste:southamerica-east1:pet-adoption-mlflow"
  image_repository = "pet-adoption"
  deployer         = "principalSet://quem-implanta"
  network          = "projects/projeto-de-teste/global/networks/pet-adoption"
  subnetwork       = "projects/projeto-de-teste/regions/southamerica-east1/subnetworks/pet-adoption-run"
}

run "o_servidor_pede_senha_e_o_worker_e_privado" {
  command = plan

  assert {
    condition = contains(
      [for env in google_cloud_run_v2_service.server.template[0].containers[0].env : env.name],
      "PREFECT_SERVER_API_AUTH_STRING",
    )
    error_message = "O servidor do Prefect, aberto na internet, pede usuário e senha."
  }

  assert {
    condition     = google_cloud_run_v2_service.worker.invoker_iam_disabled != true
    error_message = "O worker não recebe requisições: a verificação do invocador fica ligada."
  }
}

run "o_servidor_e_o_worker_ficam_ligados" {
  command = plan

  assert {
    condition = alltrue([
      for service in [google_cloud_run_v2_service.server, google_cloud_run_v2_service.worker] :
      service.scaling[0].min_instance_count == 1 && service.template[0].scaling[0].max_instance_count == 1
    ])
    error_message = "O servidor e o worker têm sempre 1 instância, nem mais nem menos."
  }
}

# as contas ainda não existem no plano: as leituras de segredos se separam pelo
# nome, que começa pela conta
run "a_conta_do_treino_le_so_o_bucket_dos_dados_e_os_segredos_dela" {
  command = plan

  assert {
    condition = toset([
      for name, binding in google_secret_manager_secret_iam_member.this : binding.secret_id
      if startswith(name, "training-")
    ]) == toset(["prefect-auth-string", "mlflow-training-password", "github-token"])
    error_message = "A conta do treino lê só os 3 segredos que o Job recebe."
  }

  assert {
    condition     = google_storage_bucket_iam_member.training.bucket == google_storage_bucket.data.name
    error_message = "A conta do treino grava só no bucket dos dados."
  }
}
