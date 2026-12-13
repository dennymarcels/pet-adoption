locals {
  # a imagem oficial do Prefect, na versão do uv.lock, fixada pelo digest: o
  # servidor e o worker; o Cloud Run a busca direto no Docker Hub
  prefect_image  = "docker.io/prefecthq/prefect:3.8.8-python3.12@sha256:57e02b3f63d663e02b06d4127362ea48d92d4b361fbd96c8ba8f01e5702755f4"
  work_pool      = "pet-adoption"
  server_account = google_service_account.this["prefect"].member
  worker_account = google_service_account.this["worker"].member
  training       = google_service_account.this["training"].member
}

# --- O bucket dos dados -------------------------------------------------------

# privado, como o dos artefatos: o remoto do DVC, em dvc/, e a zona de chegada
# dos lotes, em incoming/
resource "google_storage_bucket" "data" {
  project                     = var.project_id
  name                        = "${var.project_id}-data"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
}

# --- O banco do Prefect -------------------------------------------------------

# a mesma instância do MLflow, com uma base e um usuário próprios; o Prefect
# cria as tabelas e a extensão pg_trgm, que ele pede, ao subir
resource "google_sql_database" "prefect" {
  project  = var.project_id
  instance = var.sql_instance
  name     = "prefect"
}

# as senhas, efêmeras, como as do registro de modelos
ephemeral "random_password" "database" {
  length  = 48
  special = false
}

ephemeral "random_password" "server" {
  length  = 32
  special = false
}

ephemeral "random_password" "training" {
  length  = 32
  special = false
}

resource "google_sql_user" "prefect" {
  project             = var.project_id
  instance            = var.sql_instance
  name                = "prefect"
  password_wo         = ephemeral.random_password.database.result
  password_wo_version = var.database_password_version
}

# --- Os segredos --------------------------------------------------------------

resource "google_secret_manager_secret" "this" {
  for_each = toset([
    "prefect-database-url",
    "prefect-auth-string",
    "mlflow-training-password",
    "github-token",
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

# o endereço do banco, com a senha, pelo socket do Cloud SQL
resource "google_secret_manager_secret_version" "database_url" {
  secret                 = google_secret_manager_secret.this["prefect-database-url"].id
  secret_data_wo         = "postgresql+asyncpg://prefect:${ephemeral.random_password.database.result}@/prefect?host=/cloudsql/${var.sql_connection}"
  secret_data_wo_version = var.database_password_version
}

# o usuário e a senha do servidor do Prefect, no formato usuário:senha
resource "google_secret_manager_secret_version" "auth_string" {
  secret                 = google_secret_manager_secret.this["prefect-auth-string"].id
  secret_data_wo         = "admin:${ephemeral.random_password.server.result}"
  secret_data_wo_version = var.server_password_version
}

# a senha do usuário do treino no MLflow, que registra e promove os modelos; o
# usuário é criado no MLflow pelo infra/configure.sh
resource "google_secret_manager_secret_version" "training_password" {
  secret                 = google_secret_manager_secret.this["mlflow-training-password"].id
  secret_data_wo         = ephemeral.random_password.training.result
  secret_data_wo_version = 1
}

# o token do GitHub, que o fluxo usa para clonar o repositório e abrir o pull
# request dos dados, não passa pelo Terraform: ele ficaria nos argumentos de
# quem aplica. O segredo nasce vazio, e o token entra por uma versão nova
# (gcloud secrets versions add, veja o README)

# --- As contas de serviço -----------------------------------------------------

resource "google_service_account" "this" {
  for_each = {
    prefect  = "Servidor do Prefect"
    worker   = "Worker do Prefect"
    training = "Treino do pet-adoption"
  }

  project      = var.project_id
  account_id   = "pet-adoption-${each.key}"
  display_name = each.value
}

# o servidor: conectar-se ao Cloud SQL e ler os 2 segredos dele
resource "google_project_iam_member" "server_sql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = local.server_account
}

# quem lê cada segredo: o servidor, os 2 dele; o worker, a senha do servidor; o
# treino, os que o Job recebe; o GitHub Actions, a senha do servidor, para
# apontar o work pool para a imagem dos treinos de cada versão
resource "google_secret_manager_secret_iam_member" "this" {
  for_each = {
    "server-database-url"        = ["prefect-database-url", local.server_account]
    "server-auth-string"         = ["prefect-auth-string", local.server_account]
    "worker-auth-string"         = ["prefect-auth-string", local.worker_account]
    "training-auth-string"       = ["prefect-auth-string", local.training]
    "training-training-password" = ["mlflow-training-password", local.training]
    "training-github-token"      = ["github-token", local.training]
    "deployer-auth-string"       = ["prefect-auth-string", var.deployer]
  }

  project   = var.project_id
  secret_id = google_secret_manager_secret.this[each.value[0]].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value[1]
}

# o worker: criar e acompanhar os Jobs do Cloud Run, com a imagem dos treinos,
# e rodá-los com a conta do treino
resource "google_project_iam_member" "worker_run" {
  project = var.project_id
  role    = "roles/run.developer"
  member  = local.worker_account
}

resource "google_service_account_iam_member" "worker_uses_training" {
  service_account_id = google_service_account.this["training"].name
  role               = "roles/iam.serviceAccountUser"
  member             = local.worker_account
}

resource "google_artifact_registry_repository_iam_member" "worker" {
  project    = var.project_id
  location   = var.region
  repository = var.image_repository
  role       = "roles/artifactregistry.reader"
  member     = local.worker_account
}

# o treino: ler e gravar os dados no bucket
resource "google_storage_bucket_iam_member" "training" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectUser"
  member = local.training
}

# --- O servidor do Prefect ----------------------------------------------------

# aberto na internet, com usuário e senha (a autenticação básica do Prefect) e
# a proteção contra CSRF; sempre ligado, com a CPU e 1 instância, porque o
# agendador e os gatilhos rodam nele, e não a cada requisição; o banco pelo
# socket do Cloud SQL. Os segredos, na versão que o Terraform gravou: uma
# senha nova sobe uma revisão nova
resource "google_cloud_run_v2_service" "server" {
  project              = var.project_id
  name                 = "pet-adoption-prefect"
  location             = var.region
  invoker_iam_disabled = true
  deletion_protection  = true

  scaling {
    min_instance_count = 1
  }

  # a rotina liga e desliga o serviço pelo gcloud, que grava o nome e a versão
  # dele: o Terraform os ignora, para o plano não mostrar a diferença
  lifecycle {
    ignore_changes = [client, client_version]
  }

  template {
    service_account = google_service_account.this["prefect"].email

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
      max_instance_count = 1
    }

    containers {
      image = local.prefect_image
      args  = ["prefect", "server", "start", "--host", "0.0.0.0", "--port", "4200"]

      ports {
        container_port = 4200
      }

      resources {
        limits = {
          cpu    = "1000m"
          memory = "1Gi"
        }
        cpu_idle          = false
        startup_cpu_boost = true
      }

      dynamic "env" {
        for_each = {
          PREFECT_SERVER_API_CSRF_PROTECTION_ENABLED = "true"
          PREFECT_SERVER_ANALYTICS_ENABLED           = "false"
          PREFECT_UI_API_URL                         = "/api"
        }
        content {
          name  = env.key
          value = env.value
        }
      }

      env {
        name = "PREFECT_SERVER_DATABASE_CONNECTION_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.this["prefect-database-url"].secret_id
            version = google_secret_manager_secret_version.database_url.version
          }
        }
      }

      env {
        name = "PREFECT_SERVER_API_AUTH_STRING"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.this["prefect-auth-string"].secret_id
            version = google_secret_manager_secret_version.auth_string.version
          }
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [var.sql_connection]
      }
    }
  }

  depends_on = [
    google_project_iam_member.server_sql_client,
    google_secret_manager_secret_iam_member.this,
    google_sql_database.prefect,
    google_sql_user.prefect,
  ]
}

# --- O worker -----------------------------------------------------------------

# consulta o work pool e cria um Job para cada execução; sempre ligado, como o
# servidor; não recebe requisições (a verificação do invocador continua
# ligada), só responde à sonda de saúde do Cloud Run, na porta 8080; o pacote
# do Google Cloud do Prefect, que só o worker usa, é instalado ao subir, pelo
# começo da imagem oficial (por isso, os argumentos começam com o comando
# prefect, em vez de trocar o comando da imagem), com o Prefect fixado na
# versão do uv.lock
resource "google_cloud_run_v2_service" "worker" {
  project             = var.project_id
  name                = "pet-adoption-worker"
  location            = var.region
  deletion_protection = true

  scaling {
    min_instance_count = 1
  }

  # a rotina liga e desliga o serviço pelo gcloud, que grava o nome e a versão
  # dele: o Terraform os ignora, para o plano não mostrar a diferença
  lifecycle {
    ignore_changes = [client, client_version]
  }

  template {
    service_account = google_service_account.this["worker"].email

    scaling {
      max_instance_count = 1
    }

    containers {
      image = local.prefect_image
      args = [
        "prefect", "worker", "start", "--pool", local.work_pool, "--type", "cloud-run-v2",
        "--with-healthcheck", "--install-policy", "never",
      ]

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1000m"
          memory = "1Gi"
        }
        cpu_idle          = false
        startup_cpu_boost = true
      }

      env {
        name  = "PREFECT_API_URL"
        value = "${google_cloud_run_v2_service.server.uri}/api"
      }

      env {
        name  = "EXTRA_PIP_PACKAGES"
        value = "prefect-gcp==0.6.22 prefect==3.8.8"
      }

      env {
        name = "PREFECT_API_AUTH_STRING"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.this["prefect-auth-string"].secret_id
            version = google_secret_manager_secret_version.auth_string.version
          }
        }
      }
    }
  }

  depends_on = [google_secret_manager_secret_iam_member.this]
}
