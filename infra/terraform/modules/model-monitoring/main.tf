locals {
  db_socket = "host=/cloudsql/${var.sql_connection}"
  # o que cada conta lê: a API, o endereço da gravação; o monitoramento, o da
  # leitura, a senha dele no MLflow, o token do GitHub só de leitura, com que o
  # Job clona o projeto, e a senha do Prefect, com que ele emite o evento do
  # retreino; a migração, os 3 endereços do banco
  secret_readers = {
    "api-writer-url"        = ["predictions-writer-url", var.api_account]
    "monitoring-reader-url" = ["predictions-reader-url", google_service_account.this["monitoring"].member]
    "monitoring-mlflow"     = ["mlflow-monitoring-password", google_service_account.this["monitoring"].member]
    "monitoring-github"     = ["github-read-token", google_service_account.this["monitoring"].member]
    "migration-admin-url"   = ["predictions-admin-url", google_service_account.this["migration"].member]
    "migration-writer-url"  = ["predictions-writer-url", google_service_account.this["migration"].member]
    "migration-reader-url"  = ["predictions-reader-url", google_service_account.this["migration"].member]
  }
}

# --- O banco das predições ----------------------------------------------------

# na mesma instância do MLflow e do Prefect, com uma base própria: o banco
# novo não muda a máquina nem o custo
resource "google_sql_database" "predictions" {
  project  = var.project_id
  instance = var.sql_instance
  name     = "predictions"
}

# as senhas, efêmeras, como as do registro de modelos: a da migração, a da
# gravação, a da leitura e a do monitoramento no MLflow
ephemeral "random_password" "admin" {
  length  = 48
  special = false
}

ephemeral "random_password" "writer" {
  length  = 48
  special = false
}

ephemeral "random_password" "reader" {
  length  = 48
  special = false
}

ephemeral "random_password" "monitoring" {
  length  = 32
  special = false
}

# o usuário da migração, que cria os outros 2: o Cloud SQL dá a todo usuário
# criado pela API o papel cloudsqlsuperuser, que lê os bancos do MLflow e do
# Prefect. Por isso, a API e o monitoramento usam os usuários que a migração
# cria pelo SQL, só com o que cada um precisa
resource "google_sql_user" "migration" {
  project             = var.project_id
  instance            = var.sql_instance
  name                = "predictions_migration"
  password_wo         = ephemeral.random_password.admin.result
  password_wo_version = var.database_password_version
}

# --- Os segredos --------------------------------------------------------------

resource "google_secret_manager_secret" "this" {
  for_each = toset([
    "predictions-admin-url",
    "predictions-writer-url",
    "predictions-reader-url",
    "mlflow-monitoring-password",
    "github-read-token",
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

# os endereços do banco, com as senhas, pelo socket do Cloud SQL: o da
# migração, no formato do psql; os da API e do monitoramento, no do SQLAlchemy
resource "google_secret_manager_secret_version" "admin_url" {
  secret                 = google_secret_manager_secret.this["predictions-admin-url"].id
  secret_data_wo         = "postgresql://predictions_migration:${ephemeral.random_password.admin.result}@/predictions?${local.db_socket}"
  secret_data_wo_version = var.database_password_version
}

resource "google_secret_manager_secret_version" "writer_url" {
  secret                 = google_secret_manager_secret.this["predictions-writer-url"].id
  secret_data_wo         = "postgresql+psycopg://predictions_writer:${ephemeral.random_password.writer.result}@/predictions?${local.db_socket}"
  secret_data_wo_version = var.database_password_version
}

resource "google_secret_manager_secret_version" "reader_url" {
  secret                 = google_secret_manager_secret.this["predictions-reader-url"].id
  secret_data_wo         = "postgresql+psycopg://predictions_reader:${ephemeral.random_password.reader.result}@/predictions?${local.db_socket}"
  secret_data_wo_version = var.database_password_version
}

# a senha do usuário do monitoramento no MLflow, que lê o modelo e grava no
# experimento do monitoramento; o usuário é criado pelo infra/configure.sh
resource "google_secret_manager_secret_version" "monitoring_password" {
  secret                 = google_secret_manager_secret.this["mlflow-monitoring-password"].id
  secret_data_wo         = ephemeral.random_password.monitoring.result
  secret_data_wo_version = 1
}

# o token do GitHub do monitoramento, só de leitura, que o Job usa para clonar
# o projeto, não passa pelo Terraform, como o do treino: o segredo nasce
# vazio, e o infra/configure.sh grava o valor

# --- As contas de serviço -----------------------------------------------------

resource "google_service_account" "this" {
  for_each = {
    monitoring = "Monitoramento do pet-adoption"
    migration  = "Migração do banco das predições"
  }

  project      = var.project_id
  account_id   = "pet-adoption-${each.key}"
  display_name = each.value
}

resource "google_secret_manager_secret_iam_member" "this" {
  for_each = merge(local.secret_readers, {
    "monitoring-prefect-string" = [var.prefect_auth_secret, google_service_account.this["monitoring"].member]
  })

  project   = var.project_id
  secret_id = each.value[0]
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value[1]

  depends_on = [google_secret_manager_secret.this]
}

# quem se conecta ao Cloud SQL pelo conector: a API, o monitoramento e a
# migração
resource "google_project_iam_member" "sql_client" {
  for_each = {
    api        = var.api_account
    monitoring = google_service_account.this["monitoring"].member
    migration  = google_service_account.this["migration"].member
  }

  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = each.value
}

# o monitoramento lê os lotes da zona de chegada, com os rótulos, e não grava
resource "google_storage_bucket_iam_member" "monitoring" {
  bucket = var.data_bucket
  role   = "roles/storage.objectViewer"
  member = google_service_account.this["monitoring"].member
}

# o worker cria os Jobs do monitoramento com a conta dele
resource "google_service_account_iam_member" "worker_uses_monitoring" {
  service_account_id = google_service_account.this["monitoring"].name
  role               = "roles/iam.serviceAccountUser"
  member             = var.worker_account
}

# --- A migração ---------------------------------------------------------------

# o Job que cria os usuários do banco, executado pelo infra/configure.sh: o
# banco só tem o endereço privado, e nem a sua máquina nem o GitHub Actions o
# alcançam. Com o psql da imagem oficial do PostgreSQL, pelo conector do Cloud
# SQL, como o MLflow e o Prefect, e o script migrate.sh; os segredos, na
# versão que o Terraform gravou
resource "google_cloud_run_v2_job" "migration" {
  project             = var.project_id
  name                = "pet-adoption-predictions-migration"
  location            = var.region
  deletion_protection = false

  template {
    template {
      service_account = google_service_account.this["migration"].email
      max_retries     = 0
      timeout         = "120s"

      vpc_access {
        egress = "PRIVATE_RANGES_ONLY"
        network_interfaces {
          network    = var.network
          subnetwork = var.subnetwork
        }
      }

      containers {
        image   = var.postgres_image
        command = ["bash", "-c"]
        args    = [file("${path.module}/migrate.sh")]

        dynamic "env" {
          for_each = {
            ADMIN_URL  = ["predictions-admin-url", google_secret_manager_secret_version.admin_url.version]
            WRITER_URL = ["predictions-writer-url", google_secret_manager_secret_version.writer_url.version]
            READER_URL = ["predictions-reader-url", google_secret_manager_secret_version.reader_url.version]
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
  }

  depends_on = [
    google_sql_database.predictions,
    google_sql_user.migration,
    google_secret_manager_secret_iam_member.this,
    google_project_iam_member.sql_client,
  ]
}
