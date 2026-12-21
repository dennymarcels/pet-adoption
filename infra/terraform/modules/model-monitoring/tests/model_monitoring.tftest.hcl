# Os testes de plano do monitoramento do modelo: o Terraform monta o plano com
# o provedor do Google simulado, sem a nuvem e sem credenciais, e confere as
# decisões do projeto. O random é o de verdade, como no registro de modelos

mock_provider "google" {}

variables {
  project_id          = "projeto-de-teste"
  region              = "southamerica-east1"
  sql_instance        = "pet-adoption"
  sql_connection      = "projeto-de-teste:southamerica-east1:pet-adoption"
  network             = "projects/projeto-de-teste/global/networks/pet-adoption"
  subnetwork          = "projects/projeto-de-teste/regions/southamerica-east1/subnetworks/pet-adoption-run"
  data_bucket         = "projeto-de-teste-data"
  api_account         = "serviceAccount:pet-adoption-api@projeto-de-teste.iam.gserviceaccount.com"
  worker_account      = "serviceAccount:pet-adoption-worker@projeto-de-teste.iam.gserviceaccount.com"
  prefect_auth_secret = "prefect-auth-string"
  postgres_image      = "imagem-de-teste"
}

run "a_api_le_so_o_endereco_da_gravacao" {
  command = plan

  assert {
    condition = toset([
      for key, reader in google_secret_manager_secret_iam_member.this : reader.secret_id
      if startswith(key, "api-")
    ]) == toset(["predictions-writer-url"])
    error_message = "A API lê só o endereço da gravação."
  }
}

run "o_monitoramento_le_e_nao_grava" {
  command = plan

  assert {
    condition = toset([
      for key, reader in google_secret_manager_secret_iam_member.this : reader.secret_id
      if startswith(key, "monitoring-")
    ]) == toset(["predictions-reader-url", "mlflow-monitoring-password", "github-read-token", "prefect-auth-string"])
    error_message = "O monitoramento lê o endereço da leitura, a senha dele no MLflow, o token só de leitura e a senha do Prefect."
  }

  assert {
    condition     = google_storage_bucket_iam_member.monitoring.role == "roles/storage.objectViewer"
    error_message = "O monitoramento só lê a zona de chegada."
  }
}

run "so_a_migracao_le_o_endereco_do_usuario_da_migracao" {
  command = plan

  assert {
    condition = toset([
      for key, reader in google_secret_manager_secret_iam_member.this : key
      if reader.secret_id == "predictions-admin-url"
    ]) == toset(["migration-admin-url"])
    error_message = "Só a migração lê o endereço do usuário da migração, do papel cloudsqlsuperuser."
  }
}

run "a_migracao_roda_na_rede_privada_pelo_conector" {
  command = plan

  assert {
    condition     = google_cloud_run_v2_job.migration.template[0].template[0].vpc_access[0].egress == "PRIVATE_RANGES_ONLY"
    error_message = "O Job da migração sai para a rede privada, onde fica o banco."
  }

  assert {
    condition     = contains(google_cloud_run_v2_job.migration.template[0].template[0].volumes[0].cloud_sql_instance[0].instances, var.sql_connection)
    error_message = "O Job da migração entra no banco pelo conector do Cloud SQL."
  }
}
