# As versões travadas: a do Terraform, a da Aula de instalação, e as dos
# provedores; o .terraform.lock.hcl guarda os hashes de cada sistema
terraform {
  required_version = "1.16.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "8.7.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "3.9.1"
    }
  }
}
