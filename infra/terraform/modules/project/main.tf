# As APIs do Google Cloud que o ambiente usa, da lista da variável services
resource "google_project_service" "this" {
  for_each = var.services

  project = var.project_id
  service = each.value
  # desligar uma API apaga os recursos dela: retirar a API do código não a
  # desliga no projeto
  disable_on_destroy = false
}

# o projeto, para o número dele
data "google_project" "this" {
  project_id = var.project_id
}
