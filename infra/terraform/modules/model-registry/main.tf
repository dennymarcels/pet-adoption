locals {
  sql_connection = google_sql_database_instance.this.connection_name
  db_socket      = "host=/cloudsql/${local.sql_connection}"
  bucket         = "gs://${google_storage_bucket.artifacts.name}"
  # o arquivo de configuração da autenticação do MLflow, montado no container
  auth_config_dir = "/secrets/mlflow"
}

# --- O banco do registro de modelos -------------------------------------------

# o PostgreSQL gerenciado, na menor máquina (compartilhada), sempre ligado:
# desligado, ele custa quase o mesmo, pelo endereço IP reservado; leva uns
# 10 minutos para ficar pronto
resource "google_sql_database_instance" "this" {
  project          = var.project_id
  name             = "pet-adoption"
  region           = var.region
  database_version = "POSTGRES_17"
  # a proteção contra exclusão: destruir o banco pede desligá-la antes, num apply
  deletion_protection = true

  settings {
    edition           = "ENTERPRISE"
    tier              = "db-f1-micro"
    activation_policy = "ALWAYS"
    # como o gcloud cria a instância
    enable_dataplex_integration = true

    # as cópias de segurança do registro de modelos e do estado do Prefect: uma
    # por dia, guardadas por 7 dias, e a recuperação a qualquer ponto desses 7
    # dias, pelos registros das transações
    backup_configuration {
      enabled                        = true
      start_time                     = "06:00"
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7

      backup_retention_settings {
        retained_backups = 7
      }
    }

    # uma sessão com uma transação aberta e parada por mais de 1 minuto é
    # encerrada: um cliente que some sem fechar a conexão (uma instância do
    # Cloud Run derrubada) não segura as linhas que travou
    database_flags {
      name  = "idle_in_transaction_session_timeout"
      value = "60000"
    }

    # só o endereço privado, na rede do projeto, sem endereço na internet, e
    # só conexões cifradas: o MLflow e o Prefect entram pelo conector do Cloud
    # SQL, que cifra a conexão com TLS e confere o IAM
    ip_configuration {
      ipv4_enabled    = false
      private_network = var.network
      ssl_mode        = "ENCRYPTED_ONLY"
    }
  }
}

# 2 bases na mesma instância: a do registro e a dos usuários do MLflow
resource "google_sql_database" "mlflow" {
  project  = var.project_id
  instance = google_sql_database_instance.this.name
  name     = "mlflow"
}

resource "google_sql_database" "mlflow_auth" {
  project  = var.project_id
  instance = google_sql_database_instance.this.name
  name     = "mlflow_auth"
}

# as senhas, geradas a cada plano e usadas só quando o número da versão muda:
# um valor efêmero não vai para o plano nem para o estado, e os argumentos só
# de escrita (_wo) o gravam sem guardá-lo. Para trocar uma senha, suba o número
ephemeral "random_password" "database" {
  length  = 48
  special = false
}

ephemeral "random_password" "admin" {
  length  = 32
  special = false
}

ephemeral "random_password" "api" {
  length  = 32
  special = false
}

ephemeral "random_password" "flask_secret_key" {
  length  = 64
  special = false
}

# o usuário do banco: ninguém precisa conhecer a senha dele
resource "google_sql_user" "mlflow" {
  project             = var.project_id
  instance            = google_sql_database_instance.this.name
  name                = "mlflow"
  password_wo         = ephemeral.random_password.database.result
  password_wo_version = var.database_password_version
}

# --- Os segredos --------------------------------------------------------------

# um segredo por valor, guardado na região; o Cloud Run o entrega ao serviço
# que tiver permissão
resource "google_secret_manager_secret" "this" {
  for_each = toset([
    "mlflow-backend-store-uri",
    "mlflow-auth-config",
    "mlflow-admin-password",
    "mlflow-api-password",
    "mlflow-flask-secret-key",
  ])

  project   = var.project_id
  secret_id = each.value

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }
}

# o endereço do banco do registro, com a senha
resource "google_secret_manager_secret_version" "backend_store_uri" {
  secret                 = google_secret_manager_secret.this["mlflow-backend-store-uri"].id
  secret_data_wo         = "postgresql+psycopg2://mlflow:${ephemeral.random_password.database.result}@/mlflow?${local.db_socket}"
  secret_data_wo_version = var.database_password_version
}

# a configuração da autenticação do MLflow: a base dos usuários, também com a
# senha do banco; o administrador, admin; e quem não é administrador só lê
resource "google_secret_manager_secret_version" "auth_config" {
  secret = google_secret_manager_secret.this["mlflow-auth-config"].id
  secret_data_wo = join("\n", [
    "[mlflow]",
    "default_permission = READ",
    "database_uri = postgresql+psycopg2://mlflow:${ephemeral.random_password.database.result}@/mlflow_auth?${local.db_socket}",
    "admin_username = admin",
    "",
  ])
  secret_data_wo_version = var.database_password_version
}

# a senha do administrador vale só na primeira subida do servidor, que cria o
# usuário admin: trocá-la depois quebra o acesso
resource "google_secret_manager_secret_version" "admin_password" {
  secret                 = google_secret_manager_secret.this["mlflow-admin-password"].id
  secret_data_wo         = ephemeral.random_password.admin.result
  secret_data_wo_version = 1
}

# a senha da API, que só lê o registro; o usuário é criado no MLflow pelo
# infra/configure.sh
resource "google_secret_manager_secret_version" "api_password" {
  secret                 = google_secret_manager_secret.this["mlflow-api-password"].id
  secret_data_wo         = ephemeral.random_password.api.result
  secret_data_wo_version = 1
}

# a chave com que o servidor assina os formulários da interface (a proteção
# contra CSRF)
resource "google_secret_manager_secret_version" "flask_secret_key" {
  secret                 = google_secret_manager_secret.this["mlflow-flask-secret-key"].id
  secret_data_wo         = ephemeral.random_password.flask_secret_key.result
  secret_data_wo_version = 1
}

# --- Os artefatos dos modelos -------------------------------------------------

# um bucket privado: sem acesso público e com as permissões só pelo IAM; sem o
# force_destroy, o Terraform não apaga um bucket com objetos
resource "google_storage_bucket" "artifacts" {
  project                     = var.project_id
  name                        = "${var.project_id}-mlflow"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # um modelo apagado ou sobrescrito fica guardado como uma versão antiga, que
  # pode ser recuperada por 30 dias, e depois é apagada
  versioning {
    enabled = true
  }

  lifecycle_rule {
    condition {
      days_since_noncurrent_time = 30
    }
    action {
      type = "Delete"
    }
  }
}

# --- O servidor do MLflow -----------------------------------------------------

resource "google_service_account" "mlflow" {
  project      = var.project_id
  account_id   = "pet-adoption-mlflow"
  display_name = "Servidor do MLflow"
}

# o que a conta do MLflow pode fazer: conectar-se ao Cloud SQL, ler os segredos
# do servidor e ler e gravar os artefatos no bucket
resource "google_project_iam_member" "mlflow_sql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = google_service_account.mlflow.member
}

resource "google_secret_manager_secret_iam_member" "mlflow" {
  for_each = toset([
    "mlflow-backend-store-uri",
    "mlflow-auth-config",
    "mlflow-admin-password",
    "mlflow-flask-secret-key",
  ])

  project   = var.project_id
  secret_id = google_secret_manager_secret.this[each.value].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.mlflow.member
}

resource "google_storage_bucket_iam_member" "mlflow" {
  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectUser"
  member = google_service_account.mlflow.member
}

# o servidor: aberto na internet, com a autenticação do próprio MLflow (o app
# basic-auth), que pede usuário e senha na interface e na API; escala a zero,
# com uma instância no máximo e um processo só (os 4 do padrão passam dos
# 2 GiB); sem os processos de tarefas de GenAI, que o projeto não usa e que
# atrasam em meio minuto a primeira requisição; o banco pelo Cloud SQL e os
# artefatos no bucket, pelo próprio servidor; aceita só os próprios endereços
# no cabeçalho Host. Os segredos chegam como variáveis de ambiente, e a
# configuração da autenticação, como arquivo
resource "google_cloud_run_v2_service" "mlflow" {
  project              = var.project_id
  name                 = "pet-adoption-mlflow"
  location             = var.region
  invoker_iam_disabled = true
  deletion_protection  = true

  template {
    service_account = google_service_account.mlflow.email

    # a saída para a rede privada, onde fica o banco, direto da instância; o
    # resto (o Cloud Storage, a internet) continua pelo caminho de sempre
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = var.network
        subnetwork = var.subnetwork
      }
    }

    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }

    containers {
      image   = var.mlflow_image
      command = ["mlflow"]
      args    = ["server", "--app-name=basic-auth"]

      ports {
        container_port = 5000
      }

      resources {
        limits = {
          cpu    = "1000m"
          memory = "2Gi"
        }
        # a CPU só durante as requisições, o padrão do Cloud Run
        cpu_idle          = true
        startup_cpu_boost = false
      }

      dynamic "env" {
        for_each = {
          MLFLOW_HOST                        = "0.0.0.0"
          MLFLOW_WORKERS                     = "1"
          MLFLOW_SERVER_ENABLE_JOB_EXECUTION = "false"
          MLFLOW_ARTIFACTS_DESTINATION       = local.bucket
          # os 2 endereços que o Cloud Run dá ao serviço: o novo, com o número
          # do projeto, e o antigo, com um código aleatório
          MLFLOW_SERVER_ALLOWED_HOSTS = "pet-adoption-mlflow-*.run.app"
          MLFLOW_DISABLE_TELEMETRY    = "true"
          MLFLOW_AUTH_CONFIG_PATH     = "${local.auth_config_dir}/basic_auth.ini"
        }
        content {
          name  = env.key
          value = env.value
        }
      }

      # os segredos, na versão que o Terraform gravou: uma senha nova sobe uma
      # revisão nova, que a lê
      dynamic "env" {
        for_each = {
          MLFLOW_BACKEND_STORE_URI       = ["mlflow-backend-store-uri", google_secret_manager_secret_version.backend_store_uri.version]
          MLFLOW_AUTH_ADMIN_PASSWORD     = ["mlflow-admin-password", google_secret_manager_secret_version.admin_password.version]
          MLFLOW_FLASK_SERVER_SECRET_KEY = ["mlflow-flask-secret-key", google_secret_manager_secret_version.flask_secret_key.version]
        }
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.this[env.value[0]].secret_id
              version = env.value[1]
            }
          }
        }
      }

      volume_mounts {
        name       = "auth-config"
        mount_path = local.auth_config_dir
      }
      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }
    }

    volumes {
      name = "auth-config"
      secret {
        secret = google_secret_manager_secret.this["mlflow-auth-config"].secret_id
        items {
          version = google_secret_manager_secret_version.auth_config.version
          path    = "basic_auth.ini"
        }
      }
    }
    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [local.sql_connection]
      }
    }
  }

  # os papéis, a senha do banco e as versões dos segredos antes da revisão
  depends_on = [
    google_sql_user.mlflow,
    google_project_iam_member.mlflow_sql_client,
    google_secret_manager_secret_iam_member.mlflow,
    google_secret_manager_secret_version.backend_store_uri,
    google_secret_manager_secret_version.auth_config,
    google_secret_manager_secret_version.admin_password,
    google_secret_manager_secret_version.flask_secret_key,
  ]
}
