terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 8.7.0"
    }
    # o random_password efêmero, que alimenta os argumentos só de escrita
    random = {
      source  = "hashicorp/random"
      version = ">= 3.9.0"
    }
  }
}
