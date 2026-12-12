locals {
  services = {
    api = "API do pet-adoption"
    ui  = "Gerador de Anúncios"
  }
}

# a identidade de cada serviço, no lugar da conta padrão do Compute Engine, que
# tem o papel de Editor no projeto inteiro
resource "google_service_account" "this" {
  for_each = local.services

  project      = var.project_id
  account_id   = "pet-adoption-${each.key}"
  display_name = each.value
}

# a conta da API lê só a senha dela no MLflow
resource "google_secret_manager_secret_iam_member" "api_password" {
  secret_id = var.mlflow_api_password_secret
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.this["api"].member
}

# Os 2 serviços públicos, criados com a imagem de exemplo do Google. Cada
# atributo tem um dono só: o Terraform cria o serviço, a conta, o acesso
# público e o teto de instâncias; o deploy.yml troca, a cada versão, a imagem,
# as variáveis, as sondas e a memória (os containers), a revisão e o tráfego do
# canário, e o Terraform ignora o que ele muda
resource "google_cloud_run_v2_service" "this" {
  for_each = local.services

  project              = var.project_id
  name                 = "pet-adoption-${each.key}"
  location             = var.region
  invoker_iam_disabled = true
  deletion_protection  = true

  template {
    service_account = google_service_account.this[each.key].email

    scaling {
      max_instance_count = 2
    }

    containers {
      image = "us-docker.pkg.dev/cloudrun/container/hello"
    }
  }

  lifecycle {
    ignore_changes = [
      template[0].containers,
      template[0].revision,
      template[0].labels,
      template[0].annotations,
      traffic,
      client,
      client_version,
    ]
  }
}

# o que o GitHub Actions pode fazer: implantar revisões e mover o tráfego no
# Cloud Run, publicar imagens no repositório e implantar com as contas da API e
# da interface
resource "google_project_iam_member" "deployer_run" {
  project = var.project_id
  role    = "roles/run.developer"
  member  = var.deployer
}

resource "google_artifact_registry_repository_iam_member" "deployer" {
  project    = var.project_id
  location   = var.region
  repository = var.image_repository
  role       = "roles/artifactregistry.writer"
  member     = var.deployer
}

resource "google_service_account_iam_member" "deployer" {
  for_each = local.services

  service_account_id = google_service_account.this[each.key].name
  role               = "roles/iam.serviceAccountUser"
  member             = var.deployer
}
