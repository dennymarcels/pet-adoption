# Os testes de plano da aplicação, com o provedor do Google simulado

mock_provider "google" {}

variables {
  project_id                 = "projeto-de-teste"
  region                     = "southamerica-east1"
  image_repository           = "pet-adoption"
  mlflow_api_password_secret = "projects/projeto-de-teste/secrets/mlflow-api-password"
  deployer                   = "principalSet://quem-implanta"
}

run "a_api_e_o_gerador_sao_publicos" {
  command = plan

  assert {
    condition     = alltrue([for service in google_cloud_run_v2_service.this : service.invoker_iam_disabled])
    error_message = "A API e o Gerador de Anúncios são públicos."
  }
}

run "quem_implanta_tem_so_os_papeis_do_deploy" {
  command = plan

  assert {
    condition     = google_project_iam_member.deployer_run.role == "roles/run.developer"
    error_message = "Quem implanta tem só o papel de desenvolvedor do Cloud Run no projeto."
  }

  assert {
    condition     = google_artifact_registry_repository_iam_member.deployer.role == "roles/artifactregistry.writer"
    error_message = "Quem implanta só publica imagens no repositório."
  }
}

run "so_a_conta_da_api_le_a_senha_dela" {
  command = plan

  assert {
    condition     = google_secret_manager_secret_iam_member.api_password.secret_id == var.mlflow_api_password_secret
    error_message = "A conta da API lê a senha dela no MLflow."
  }
}
