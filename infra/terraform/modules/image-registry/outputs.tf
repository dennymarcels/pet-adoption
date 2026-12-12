output "repository_id" {
  description = "O nome do repositório das imagens do projeto."
  value       = google_artifact_registry_repository.images.repository_id
}

output "ghcr_mirror" {
  description = "O endereço do espelho do ghcr.io, que prefixa o nome de uma imagem dele."
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.ghcr.repository_id}"
}
