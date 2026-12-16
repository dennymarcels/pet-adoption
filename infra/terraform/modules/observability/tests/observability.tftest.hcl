# Os testes de plano da observabilidade, com o provedor do Google simulado

mock_provider "google" {}

variables {
  project_id        = "projeto-de-teste"
  region            = "southamerica-east1"
  zone              = "southamerica-east1-a"
  network           = "projects/projeto-de-teste/global/networks/pet-adoption"
  subnetwork        = "projects/projeto-de-teste/regions/southamerica-east1/subnetworks/pet-adoption-run"
  otlp_source_range = "10.10.0.0/24"
  image_repository  = "pet-adoption"
  deployer          = "principalSet://quem-implanta"
}

run "a_vm_e_a_menor_e_roda_containers" {
  command = plan

  assert {
    condition     = google_compute_instance.this.machine_type == "e2-micro" && google_compute_instance.this.boot_disk[0].initialize_params[0].image == "cos-cloud/cos-stable"
    error_message = "A VM é a e2-micro, com o Container-Optimized OS."
  }
}

run "a_vm_nao_tem_endereco_publico" {
  command = plan

  assert {
    condition     = alltrue([for interface in google_compute_instance.this.network_interface : length(interface.access_config) == 0])
    error_message = "A VM fica só na rede privada, sem endereço público."
  }
}

run "o_firewall_so_abre_o_iap_e_o_cloud_run" {
  command = plan

  assert {
    condition     = google_compute_firewall.iap.source_ranges == toset(["35.235.240.0/20"]) && google_compute_firewall.otlp.source_ranges == toset([var.otlp_source_range])
    error_message = "O Grafana e o SSH só pelo túnel do IAP; o receptor OTLP só a partir da sub-rede do Cloud Run."
  }

  assert {
    condition     = tolist(one(google_compute_firewall.otlp.allow).ports) == tolist(["9090"])
    error_message = "A sub-rede do Cloud Run só chega à porta do Prometheus."
  }
}

run "o_tunel_e_so_de_quem_opera" {
  command = plan

  variables {
    operators = ["user:quem-opera@example.com"]
  }

  assert {
    condition     = keys(google_iap_tunnel_instance_iam_member.operators) == ["user:quem-opera@example.com"]
    error_message = "O papel do túnel do IAP vai só para quem opera, na VM da observabilidade."
  }
}
