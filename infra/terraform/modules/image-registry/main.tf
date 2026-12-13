# O repositório das imagens do projeto, na região dos serviços; as etiquetas
# imutáveis: a v0.21.0 publicada é sempre a mesma imagem
resource "google_artifact_registry_repository" "images" {
  project       = var.project_id
  location      = var.region
  repository_id = "pet-adoption"
  description   = "As imagens do pet-adoption"
  format        = "DOCKER"

  docker_config {
    immutable_tags = true
  }

  # a limpeza: guarda as 5 versões mais recentes de cada imagem e apaga as outras
  cleanup_policy_dry_run = false
  cleanup_policies {
    id     = "apaga-as-antigas"
    action = "DELETE"
    condition {
      tag_state = "ANY"
    }
  }
  cleanup_policies {
    id     = "guarda-as-recentes"
    action = "KEEP"
    most_recent_versions {
      keep_count = 5
    }
  }
}

# o deploy publica as imagens de cada versão no repositório
resource "google_artifact_registry_repository_iam_member" "deployer" {
  project    = var.project_id
  location   = var.region
  repository = google_artifact_registry_repository.images.repository_id
  role       = "roles/artifactregistry.writer"
  member     = var.deployer
}

# O Cloud Run só implanta imagens do Google Cloud ou do Docker Hub: um
# repositório remoto espelha o registro do GitHub (ghcr.io), onde ficam as
# imagens oficiais do MLflow, e guarda cada imagem baixada
resource "google_artifact_registry_repository" "ghcr" {
  project       = var.project_id
  location      = var.region
  repository_id = "ghcr"
  description   = "Espelho do registro de imagens do GitHub (ghcr.io)"
  format        = "DOCKER"
  mode          = "REMOTE_REPOSITORY"

  remote_repository_config {
    description = "ghcr.io"
    docker_repository {
      custom_repository {
        uri = "https://ghcr.io"
      }
    }
  }
}
