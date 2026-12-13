# Os testes de plano da rede privada, com o provedor do Google simulado

mock_provider "google" {}

variables {
  project_id = "projeto-de-teste"
  region     = "southamerica-east1"
}

run "a_rede_so_tem_as_sub_redes_do_codigo" {
  command = plan

  assert {
    condition     = google_compute_network.this.auto_create_subnetworks == false
    error_message = "A rede não cria uma sub-rede em cada região: só a dos serviços, no código."
  }
}

run "o_banco_ganha_o_endereco_pelo_acesso_privado" {
  command = plan

  assert {
    condition     = google_compute_global_address.services.purpose == "VPC_PEERING" && google_service_networking_connection.this.service == "servicenetworking.googleapis.com"
    error_message = "A faixa reservada vai para os serviços do Google, pelo peering do acesso privado."
  }
}
