# O estado fica num bucket do Cloud Storage, com o bloqueio: 2 execuções não o
# alteram ao mesmo tempo. O bucket é criado antes, uma vez (veja o README), e o
# nome dele chega pelo init: terraform init -backend-config="bucket=<o-bucket>"
terraform {
  backend "gcs" {
    prefix = "terraform/state"
  }
}
