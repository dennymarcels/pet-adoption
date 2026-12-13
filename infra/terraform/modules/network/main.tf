# A rede privada do projeto: o banco fica só nela, sem endereço na internet, e
# os serviços do Cloud Run que falam com ele saem por ela

resource "google_compute_network" "this" {
  project                 = var.project_id
  name                    = "pet-adoption"
  auto_create_subnetworks = false
}

# a sub-rede dos serviços do Cloud Run na região: cada instância ganha um
# endereço dela (a saída direta para a VPC, sem conector); o acesso privado do
# Google deixa as instâncias chegarem às APIs do Google sem endereço público
resource "google_compute_subnetwork" "run" {
  project                  = var.project_id
  name                     = "pet-adoption-run"
  region                   = var.region
  network                  = google_compute_network.this.id
  ip_cidr_range            = "10.10.0.0/24"
  private_ip_google_access = true
}

# o acesso privado aos serviços: uma faixa de endereços da rede reservada para
# os serviços do Google, como o Cloud SQL, ligada à rede por um peering
resource "google_compute_global_address" "services" {
  project       = var.project_id
  name          = "pet-adoption-services"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 20
  network       = google_compute_network.this.id
}

resource "google_service_networking_connection" "this" {
  network                 = google_compute_network.this.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.services.name]
}
