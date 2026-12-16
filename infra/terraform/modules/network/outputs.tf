output "network" {
  description = "O ID da rede privada, onde fica o banco."
  value       = google_compute_network.this.id
}

output "subnetwork" {
  description = "O ID da sub-rede por onde os serviços do Cloud Run saem para a rede privada."
  value       = google_compute_subnetwork.run.id
}

output "subnetwork_range" {
  description = "A faixa de endereços da sub-rede dos serviços do Cloud Run."
  value       = google_compute_subnetwork.run.ip_cidr_range
}
