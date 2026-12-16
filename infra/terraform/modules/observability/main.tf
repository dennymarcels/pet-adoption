# A observabilidade da produção: o Prometheus e o Grafana numa VM da rede
# privada, sem endereço público. A API do Cloud Run envia as métricas ao
# receptor OTLP do Prometheus pela saída direta para a VPC; quem opera abre o
# Grafana pelo túnel do IAP. As imagens são as do projeto, com a configuração
# dentro, publicadas pelo deploy.yml, que grava os endereços delas nos
# metadados da VM e a reinicia; o Terraform cria a VM e ignora o que o deploy
# muda

locals {
  name = "pet-adoption-observability"
}

# --- A identidade da VM -------------------------------------------------------

# a conta da VM, no lugar da conta padrão do Compute Engine: busca as imagens,
# lê a senha do Grafana e escreve os registros dos containers
resource "google_service_account" "this" {
  project      = var.project_id
  account_id   = local.name
  display_name = "Observabilidade do pet-adoption"
}

resource "google_artifact_registry_repository_iam_member" "images" {
  project    = var.project_id
  location   = var.region
  repository = var.image_repository
  role       = "roles/artifactregistry.reader"
  member     = google_service_account.this.member
}

resource "google_project_iam_member" "logging" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = google_service_account.this.member
}

# --- A senha do Grafana -------------------------------------------------------

# efêmera, como as do registro de modelos: não passa pelo estado; a VM a lê do
# Secret Manager ao subir o Grafana, que só a usa no primeiro início (depois,
# ela fica no disco)
ephemeral "random_password" "grafana" {
  length  = 32
  special = false
}

resource "google_secret_manager_secret" "grafana_password" {
  project   = var.project_id
  secret_id = "grafana-admin-password"

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }
}

resource "google_secret_manager_secret_version" "grafana_password" {
  secret                 = google_secret_manager_secret.grafana_password.id
  secret_data_wo         = ephemeral.random_password.grafana.result
  secret_data_wo_version = var.grafana_password_version
}

resource "google_secret_manager_secret_iam_member" "grafana_password" {
  secret_id = google_secret_manager_secret.grafana_password.id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.this.member
}

# --- A VM ---------------------------------------------------------------------

# o endereço interno fixo, na sub-rede do Cloud Run: o destino das métricas da
# API não muda quando a VM é recriada
resource "google_compute_address" "this" {
  project      = var.project_id
  name         = local.name
  region       = var.region
  subnetwork   = var.subnetwork
  address_type = "INTERNAL"
}

# o Container-Optimized OS: o sistema do Google para rodar containers, com o
# Docker instalado e as atualizações automáticas; o cloud-init dos metadados
# cria, a cada início, os serviços que sobem os 2 containers
resource "google_compute_instance" "this" {
  project      = var.project_id
  name         = local.name
  zone         = var.zone
  machine_type = var.machine_type
  tags         = [local.name]

  # a troca do tipo da VM a para e a liga de novo
  allow_stopping_for_update = true

  boot_disk {
    initialize_params {
      image = "cos-cloud/cos-stable"
      size  = 10
      type  = "pd-standard"
    }
  }

  # sem access_config: sem endereço público; o acesso privado do Google da
  # sub-rede leva a VM ao Artifact Registry e ao Secret Manager
  network_interface {
    subnetwork = var.subnetwork
    network_ip = google_compute_address.this.address
  }

  service_account {
    email  = google_service_account.this.email
    scopes = ["cloud-platform"]
  }

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  metadata = {
    user-data = templatefile("${path.module}/cloud-init.yaml.tftpl", {
      start_script = file("${path.module}/start.sh")
    })
    grafana-password-secret = google_secret_manager_secret.grafana_password.id
    # os registros dos containers no Cloud Logging
    google-logging-enabled = "true"
    # o SSH só pelo IAM (OS Login), sem chaves do projeto
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "true"
  }

  lifecycle {
    # as imagens, que o deploy.yml grava; a versão do sistema, que a família
    # cos-stable renova
    ignore_changes = [
      metadata["prometheus-image"],
      metadata["grafana-image"],
      metadata["node-exporter-image"],
      boot_disk[0].initialize_params[0].image,
    ]
  }

  depends_on = [
    google_artifact_registry_repository_iam_member.images,
    google_secret_manager_secret_iam_member.grafana_password,
  ]
}

# --- O firewall ---------------------------------------------------------------

# o túnel do IAP: o SSH e o Grafana, só a partir dos endereços do IAP
resource "google_compute_firewall" "iap" {
  project                 = var.project_id
  name                    = "${local.name}-iap"
  network                 = var.network
  direction               = "INGRESS"
  source_ranges           = ["35.235.240.0/20"]
  target_service_accounts = [google_service_account.this.email]

  allow {
    protocol = "tcp"
    ports    = ["22", "3000"]
  }
}

# o receptor OTLP do Prometheus, só a partir da sub-rede do Cloud Run
resource "google_compute_firewall" "otlp" {
  project                 = var.project_id
  name                    = "${local.name}-otlp"
  network                 = var.network
  direction               = "INGRESS"
  source_ranges           = [var.otlp_source_range]
  target_service_accounts = [google_service_account.this.email]

  allow {
    protocol = "tcp"
    ports    = ["9090"]
  }
}

# --- Quem usa a VM ------------------------------------------------------------

# quem opera abre o túnel do IAP até a VM
resource "google_iap_tunnel_instance_iam_member" "operators" {
  for_each = toset(var.operators)

  project  = var.project_id
  zone     = var.zone
  instance = google_compute_instance.this.name
  role     = "roles/iap.tunnelResourceAccessor"
  member   = each.value
}

# o deploy.yml: lê o endereço interno, a VM e a rede (para a saída da API para
# a VPC); grava as imagens nos metadados da VM e a reinicia, agindo como a
# conta dela
resource "google_project_iam_member" "deployer_viewer" {
  project = var.project_id
  role    = "roles/compute.viewer"
  member  = var.deployer
}

resource "google_compute_instance_iam_member" "deployer" {
  project       = var.project_id
  zone          = var.zone
  instance_name = google_compute_instance.this.name
  role          = "roles/compute.instanceAdmin.v1"
  member        = var.deployer
}

resource "google_service_account_iam_member" "deployer" {
  service_account_id = google_service_account.this.name
  role               = "roles/iam.serviceAccountUser"
  member             = var.deployer
}
