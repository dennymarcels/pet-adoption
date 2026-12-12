# o projeto e a região padrão de todos os recursos; as credenciais são as da
# sua conta (gcloud auth application-default login), ou as da federação no
# GitHub Actions
provider "google" {
  project = var.project_id
  region  = var.region
}
