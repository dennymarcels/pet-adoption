#!/usr/bin/env bash
# Teste de fumaça: confere uma revisão da API no ar, antes de ela receber o
# tráfego de quem usa a aplicação. Falha (código diferente de 0) se a API não
# ficar pronta, se a predição der erro ou se a versão que responde for outra.
#
# Uso: bash scripts/smoke_test.sh <endereço-da-api> <versão>
#   bash scripts/smoke_test.sh https://v0-21-0---pet-adoption-api-<...>.run.app 0.21.0

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

URL="${1:?Informe o endereço da API.}"
VERSION="${2:?Informe a versão esperada, como 0.21.0.}"

# a revisão nova sobe na primeira requisição e carrega o modelo do servidor do
# MLflow, que também pode estar parado: as novas tentativas cobrem a espera
echo "Esperando a API ficar pronta em $URL..."
curl --fail --silent --show-error --max-time 120 \
    --retry 10 --retry-delay 10 --retry-all-errors \
    "$URL/health/ready"
echo

# uma predição com o anúncio de exemplo do próprio contrato da API; numa
# recusa, a resposta da API diz o campo e o motivo
listing="$(curl --fail --silent --show-error "$URL/openapi.json" |
    jq '.components.schemas.Listing.examples[0]')"
if ! response="$(curl --fail-with-body --silent --show-error \
    --header "Content-Type: application/json" --data "$listing" \
    "$URL/v1/predict")"; then
    echo "A predição com o anúncio de exemplo falhou: $response" >&2
    exit 1
fi
echo "$response"

# quem respondeu é a versão implantada, e não outra revisão
answered="$(jq --raw-output .package_version <<<"$response")"
if [[ "$answered" != "$VERSION" ]]; then
    echo "A API respondeu com a versão $answered, e não com a $VERSION." >&2
    exit 1
fi
echo "Teste de fumaça aprovado: a versão $VERSION responde."
