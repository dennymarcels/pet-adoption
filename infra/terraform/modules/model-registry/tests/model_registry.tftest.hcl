# Os testes de plano do registro de modelos: o Terraform monta o plano com o
# provedor do Google simulado, sem a nuvem e sem credenciais, e confere as
# decisões do projeto. O random, que gera as senhas na própria máquina, é o de
# verdade: os provedores simulados ainda não aceitam os recursos efêmeros

mock_provider "google" {}

variables {
  project_id   = "projeto-de-teste"
  region       = "southamerica-east1"
  mlflow_image = "imagem-de-teste"
  network      = "projects/projeto-de-teste/global/networks/pet-adoption"
  subnetwork   = "projects/projeto-de-teste/regions/southamerica-east1/subnetworks/pet-adoption-run"
}

run "o_mlflow_e_aberto_com_a_autenticacao_dele" {
  command = plan

  assert {
    condition     = google_cloud_run_v2_service.mlflow.invoker_iam_disabled
    error_message = "O MLflow é aberto na internet, com a autenticação do próprio MLflow."
  }
}

run "o_banco_e_o_servidor_tem_protecao_contra_exclusao" {
  command = plan

  assert {
    condition     = google_sql_database_instance.this.deletion_protection
    error_message = "O Cloud SQL precisa da proteção contra exclusão."
  }

  assert {
    condition     = google_cloud_run_v2_service.mlflow.deletion_protection
    error_message = "O servidor do MLflow precisa da proteção contra exclusão."
  }

  assert {
    condition     = google_storage_bucket.artifacts.force_destroy != true
    error_message = "O bucket dos artefatos não pode ser apagado com os objetos dentro."
  }
}

run "o_banco_fica_sempre_ligado" {
  command = plan

  assert {
    condition     = google_sql_database_instance.this.settings[0].activation_policy == "ALWAYS"
    error_message = "O Cloud SQL fica sempre ligado: desligado, ele custa quase o mesmo."
  }
}

run "o_banco_e_os_modelos_tem_copias" {
  command = plan

  assert {
    condition     = google_sql_database_instance.this.settings[0].backup_configuration[0].enabled
    error_message = "O Cloud SQL precisa das cópias de segurança diárias."
  }

  assert {
    condition     = google_sql_database_instance.this.settings[0].backup_configuration[0].point_in_time_recovery_enabled
    error_message = "O Cloud SQL precisa da recuperação a um ponto no tempo."
  }

  assert {
    condition     = google_storage_bucket.artifacts.versioning[0].enabled
    error_message = "O bucket dos artefatos guarda as versões antigas dos modelos."
  }
}

run "a_conta_do_mlflow_le_so_os_segredos_do_servidor" {
  command = plan

  assert {
    condition     = !contains(keys(google_secret_manager_secret_iam_member.mlflow), "mlflow-api-password")
    error_message = "A conta do MLflow não lê a senha da API."
  }
}

run "o_banco_fica_so_na_rede_privada" {
  command = plan

  assert {
    condition     = google_sql_database_instance.this.settings[0].ip_configuration[0].ipv4_enabled == false
    error_message = "O banco não tem endereço na internet."
  }

  assert {
    condition     = google_cloud_run_v2_service.mlflow.template[0].vpc_access[0].egress == "PRIVATE_RANGES_ONLY"
    error_message = "O MLflow chega ao banco pela rede privada."
  }
}
