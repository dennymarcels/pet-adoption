#!/usr/bin/env bash
# Liga, desliga e confere o orquestrador do pet-adoption no Google Cloud: o
# Cloud SQL, que guarda o banco do MLflow e o do Prefect, o servidor do Prefect
# e o worker. Desligados, o agendador e os gatilhos param, e o custo é só o do
# disco do banco; o MLflow da nuvem também fica sem o banco até religar.
#
# Uso, pelas receitas do justfile (just orch-up, just orch-down e
# just orch-status), com a CLI gcloud autenticada e o projeto dela, ou o de
# PROJECT_ID:
#   bash infra/prefect/orch.sh up|down|status

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-southamerica-east1}"
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"

SQL_INSTANCE="pet-adoption"
SERVER="pet-adoption-prefect"
WORKER="pet-adoption-worker"

# o número mínimo de instâncias de um serviço: 1 o mantém ligado, mesmo sem
# requisições; 0 o deixa parar, porque nenhum dos 2 recebe requisições sozinho
scale() {
    gcloud run services update "$1" --region="$REGION" --min-instances="$2" --quiet --format=none
}

case "${1:-}" in
up)
    # nesta ordem: o banco, o servidor, que precisa dele, e o worker, que
    # precisa do servidor
    echo "Ligando o Cloud SQL (alguns minutos)..."
    gcloud sql instances patch "$SQL_INSTANCE" --activation-policy=ALWAYS --quiet --format=none
    echo "Ligando o servidor e o worker do Prefect..."
    scale "$SERVER" 1
    scale "$WORKER" 1
    ;;
down)
    # na ordem inversa
    echo "Desligando o worker e o servidor do Prefect..."
    scale "$WORKER" 0
    scale "$SERVER" 0
    echo "Desligando o Cloud SQL..."
    gcloud sql instances patch "$SQL_INSTANCE" --activation-policy=NEVER --quiet --format=none
    ;;
status)
    printf 'Cloud SQL: %s\n' \
        "$(gcloud sql instances describe "$SQL_INSTANCE" --format='value[separator=", "](settings.activationPolicy,state)')"
    for service in "$SERVER" "$WORKER"; do
        printf '%s: mínimo de %s instância(s)\n' "$service" \
            "$(gcloud run services describe "$service" --region="$REGION" \
                --format='value(spec.template.metadata.annotations."autoscaling.knative.dev/minScale")')"
    done
    ;;
*)
    echo "Uso: bash infra/prefect/orch.sh up|down|status" >&2
    exit 2
    ;;
esac
