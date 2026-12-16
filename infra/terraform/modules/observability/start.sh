#!/bin/bash
# Sobe um dos containers da observabilidade (prometheus, grafana ou
# node-exporter), com a imagem que o deploy.yml grava nos metadados da VM. Roda pelo serviço
# observability@<nome> do systemd, que o cloud-init cria a cada início.
set -euo pipefail

name="$1"
metadata="http://metadata.google.internal/computeMetadata/v1"

# lê um valor do servidor de metadados da VM; vazio, se não existir
read_metadata() {
  curl --silent --fail --header "Metadata-Flavor: Google" "$metadata/$1" || true
}

image="$(read_metadata "instance/attributes/$name-image")"
if [[ -z "$image" ]]; then
  echo "A imagem do $name ainda não foi publicada pelo deploy: nada a subir."
  exit 0
fi

# o Docker entra no Artifact Registry com a conta da VM
export HOME=/var/lib/observability
mkdir --parents "$HOME"
docker-credential-gcr configure-docker --registries="${image%%/*}"

# a rede dos containers: o Grafana chega ao Prometheus, e o Prometheus ao
# node_exporter, pelo nome; os serviços sobem juntos, e os que chegam depois
# do primeiro acham a rede pronta
docker network create observability > /dev/null 2>&1 || true
docker rm --force "$name" > /dev/null 2>&1 || true

case "$name" in
  prometheus)
    port=9090
    options=(--publish 9090:9090 --volume prometheus:/prometheus)
    ;;
  grafana)
    port=3000
    options=(--publish 3000:3000 --volume grafana:/var/lib/grafana --env GF_SECURITY_ADMIN_PASSWORD)
    # a senha do administrador, do Secret Manager, pelo token da conta da VM
    secret="$(read_metadata instance/attributes/grafana-password-secret)"
    token="$(read_metadata instance/service-accounts/default/token \
      | sed --quiet --regexp-extended 's/.*"access_token": *"([^"]+)".*/\1/p')"
    GF_SECURITY_ADMIN_PASSWORD="$(curl --silent --fail \
      --header "Authorization: Bearer $token" \
      "https://secretmanager.googleapis.com/v1/$secret/versions/latest:access" \
      | sed --quiet --regexp-extended 's/.*"data": *"([^"]+)".*/\1/p' | base64 --decode)"
    export GF_SECURITY_ADMIN_PASSWORD
    ;;
  node-exporter)
    # só o Prometheus o lê, pela rede dos containers: nenhuma porta na VM; os
    # processos e o sistema da VM, só para leitura
    port=""
    options=(--pid=host --volume "/:/host:ro,rslave")
    ;;
  *)
    echo "Container desconhecido: $name" >&2
    exit 1
    ;;
esac

# o firewall do Container-Optimized OS só aceita o SSH: libera a porta
if [[ -n "$port" ]]; then
  iptables --wait --check INPUT --protocol tcp --dport "$port" --jump ACCEPT 2> /dev/null \
    || iptables --wait --append INPUT --protocol tcp --dport "$port" --jump ACCEPT
fi

exec docker run --rm --name "$name" --network observability "${options[@]}" "$image"
