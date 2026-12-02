#!/usr/bin/env bash
# Cria, uma vez, os recursos do pet-adoption no Google Cloud: o registro das
# imagens, as contas de serviço, a entrada do GitHub Actions sem chave, o banco,
# o bucket, o servidor do MLflow e os serviços da API e do Gerador de Anúncios,
# que o GitHub Actions atualiza a cada versão.
#
# Uso, da raiz do repositório, com a CLI gcloud autenticada na sua conta:
#   PROJECT_ID=<seu-projeto> GITHUB_REPOSITORY=<seu-usuario>/pet-adoption \
#     bash infra/gcloud/bootstrap.sh
#
# O script não é idempotente: rode-o uma vez, num projeto novo. Um recurso que
# já existe faz o comando dele falhar, e o script para ali. O Capítulo 5.3 troca
# este script pelo Terraform, que sabe o que já existe.

# para no primeiro erro, numa variável não definida e numa falha no meio de um |
set -euo pipefail

# --- As variáveis -------------------------------------------------------------

# obrigatórias: o projeto do Google Cloud e o repositório do GitHub que implanta
: "${PROJECT_ID:?Defina PROJECT_ID com o ID do seu projeto do Google Cloud.}"
: "${GITHUB_REPOSITORY:?Defina GITHUB_REPOSITORY como <seu-usuario>/pet-adoption.}"
# a região de todos os recursos: São Paulo, se nenhuma outra for pedida
REGION="${REGION:-southamerica-east1}"

# todo comando gcloud deste script usa o projeto, sem mudar a configuração da CLI
export CLOUDSDK_CORE_PROJECT="$PROJECT_ID"
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"

# os nomes dos recursos
REPOSITORY="pet-adoption"
REGISTRY="$REGION-docker.pkg.dev/$PROJECT_ID/$REPOSITORY"
SQL_INSTANCE="pet-adoption"
SQL_CONNECTION="$PROJECT_ID:$REGION:$SQL_INSTANCE"
BUCKET="gs://$PROJECT_ID-mlflow"
MLFLOW_SERVICE="pet-adoption-mlflow"
# os 2 endereços que o Cloud Run dá ao serviço do MLflow: o novo, com o número
# do projeto, e o antigo, com um código aleatório
MLFLOW_HOSTS="$MLFLOW_SERVICE-*.run.app"
# o arquivo de configuração da autenticação do MLflow, montado no container
MLFLOW_AUTH_CONFIG="/secrets/mlflow/basic_auth.ini"
# a imagem oficial do MLflow, na versão do uv.lock, com os pacotes do Cloud
# Storage e do PostgreSQL (a variante -full), fixada pelo digest
MLFLOW_IMAGE="ghcr.io/mlflow/mlflow:v3.17.2-full@sha256:f922dce73c12026ce7e6b8e3e0740a657db3162910d4368f67dddc86af8b3d10"

# as contas de serviço: uma por serviço, cada uma só com os papéis de que precisa
API_ACCOUNT="pet-adoption-api@$PROJECT_ID.iam.gserviceaccount.com"
UI_ACCOUNT="pet-adoption-ui@$PROJECT_ID.iam.gserviceaccount.com"
MLFLOW_ACCOUNT="pet-adoption-mlflow@$PROJECT_ID.iam.gserviceaccount.com"
# quem implanta: as execuções do GitHub Actions do seu repositório, sem uma conta
# de serviço no meio
DEPLOYER="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$GITHUB_REPOSITORY"

# --- As APIs ------------------------------------------------------------------

# só os serviços que o projeto usa: o Cloud Run, o registro das imagens, o
# Cloud SQL, o Secret Manager, o Cloud Storage, o IAM, a troca de tokens do
# GitHub (o STS), que a federação de identidade usa, e os que o próprio gcloud
# consulta: as permissões do projeto (o Resource Manager) e as APIs ativas
# (o Service Usage)
echo "Ativando as APIs..."
gcloud services enable \
    run.googleapis.com \
    artifactregistry.googleapis.com \
    sqladmin.googleapis.com \
    sql-component.googleapis.com \
    secretmanager.googleapis.com \
    storage.googleapis.com \
    iam.googleapis.com \
    sts.googleapis.com \
    cloudresourcemanager.googleapis.com \
    serviceusage.googleapis.com

# as chamadas seguintes contam na cota do seu projeto, e não na do cliente do
# gcloud, dividida com quem mais o usa e às vezes esgotada
export CLOUDSDK_BILLING_QUOTA_PROJECT="$PROJECT_ID"

# --- O registro das imagens ---------------------------------------------------

# um repositório Docker na região dos serviços; as etiquetas imutáveis: a
# v0.21.0 publicada é sempre a mesma imagem
echo "Criando o repositório das imagens..."
gcloud artifacts repositories create "$REPOSITORY" \
    --repository-format=docker \
    --location="$REGION" \
    --immutable-tags \
    --description="As imagens do pet-adoption"
# a limpeza: guarda as 5 versões mais recentes de cada imagem e apaga as outras
gcloud artifacts repositories set-cleanup-policies "$REPOSITORY" \
    --location="$REGION" \
    --policy=infra/gcloud/cleanup-policy.json \
    --no-dry-run

# --- As contas de serviço -----------------------------------------------------

# a identidade de cada serviço do Cloud Run, no lugar da conta padrão do
# Compute Engine, que tem o papel de Editor no projeto inteiro
echo "Criando as contas de serviço..."
gcloud iam service-accounts create pet-adoption-api --display-name="API do pet-adoption"
gcloud iam service-accounts create pet-adoption-ui --display-name="Gerador de Anúncios"
gcloud iam service-accounts create pet-adoption-mlflow --display-name="Servidor do MLflow"

# --- A entrada do GitHub Actions, sem chave -----------------------------------

# o pool de identidades e o provedor do GitHub: o Google aceita o token OIDC que
# o GitHub emite para cada execução, e só os do seu repositório (a condição)
echo "Criando a federação de identidade do GitHub..."
gcloud iam workload-identity-pools create github \
    --location=global \
    --display-name="GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc pet-adoption \
    --location=global \
    --workload-identity-pool=github \
    --display-name="pet-adoption" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository == '$GITHUB_REPOSITORY'"

# o que o GitHub Actions pode fazer: implantar revisões e mover o tráfego no
# Cloud Run, publicar imagens no repositório e implantar com as contas da API e
# da interface
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="$DEPLOYER" --role=roles/run.developer --condition=None --format=none
gcloud artifacts repositories add-iam-policy-binding "$REPOSITORY" \
    --location="$REGION" --member="$DEPLOYER" --role=roles/artifactregistry.writer --format=none
for account in "$API_ACCOUNT" "$UI_ACCOUNT"; do
    gcloud iam service-accounts add-iam-policy-binding "$account" \
        --member="$DEPLOYER" --role=roles/iam.serviceAccountUser --format=none
done

# --- O banco do registro de modelos -------------------------------------------

# o PostgreSQL gerenciado, na menor máquina (compartilhada): o único recurso
# cobrado mesmo sem uso; leva uns 10 minutos para ficar pronto
echo "Criando o Cloud SQL (leva alguns minutos)..."
gcloud sql instances create "$SQL_INSTANCE" \
    --database-version=POSTGRES_17 \
    --edition=enterprise \
    --tier=db-f1-micro \
    --region="$REGION"
# 2 bases na mesma instância: a do registro e a dos usuários do MLflow
gcloud sql databases create mlflow --instance="$SQL_INSTANCE"
gcloud sql databases create mlflow_auth --instance="$SQL_INSTANCE"
# a senha do usuário do banco, gerada aqui: ninguém precisa conhecê-la
DB_PASSWORD="$(openssl rand -hex 24)"
gcloud sql users create mlflow --instance="$SQL_INSTANCE" --password="$DB_PASSWORD"
DB_SOCKET="host=/cloudsql/$SQL_CONNECTION"

# --- Os segredos --------------------------------------------------------------

# cria um segredo no Secret Manager, guardado na região, com o valor que chega
# pela entrada padrão; o Cloud Run o entrega ao serviço que tiver permissão
create_secret() {
    gcloud secrets create "$1" \
        --replication-policy=user-managed \
        --locations="$REGION" \
        --data-file=-
}

# o endereço do banco do registro, com a senha
printf '%s' "postgresql+psycopg2://mlflow:$DB_PASSWORD@/mlflow?$DB_SOCKET" |
    create_secret mlflow-backend-store-uri
# a configuração da autenticação do MLflow: a base dos usuários, também com a
# senha do banco; o administrador, admin; e quem não é administrador só lê
printf '%s\n' \
    "[mlflow]" \
    "default_permission = READ" \
    "database_uri = postgresql+psycopg2://mlflow:$DB_PASSWORD@/mlflow_auth?$DB_SOCKET" \
    "admin_username = admin" |
    create_secret mlflow-auth-config
# as senhas do administrador, que você usa, e da API, que só lê o registro
ADMIN_PASSWORD="$(openssl rand -hex 16)"
API_PASSWORD="$(openssl rand -hex 16)"
printf '%s' "$ADMIN_PASSWORD" | create_secret mlflow-admin-password
printf '%s' "$API_PASSWORD" | create_secret mlflow-api-password
# a chave com que o servidor assina os formulários da interface (a proteção
# contra CSRF)
openssl rand -hex 32 | tr -d '\n' | create_secret mlflow-flask-secret-key

# --- Os artefatos dos modelos -------------------------------------------------

# um bucket privado: sem acesso público e com as permissões só pelo IAM
echo "Criando o bucket dos artefatos..."
gcloud storage buckets create "$BUCKET" \
    --location="$REGION" \
    --uniform-bucket-level-access \
    --public-access-prevention

# --- O servidor do MLflow -----------------------------------------------------

# o que a conta do MLflow pode fazer: conectar-se ao Cloud SQL, ler os segredos
# do servidor e ler e gravar os artefatos no bucket
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:$MLFLOW_ACCOUNT" --role=roles/cloudsql.client --condition=None --format=none
for secret in mlflow-backend-store-uri mlflow-auth-config mlflow-admin-password mlflow-flask-secret-key; do
    gcloud secrets add-iam-policy-binding "$secret" \
        --member="serviceAccount:$MLFLOW_ACCOUNT" --role=roles/secretmanager.secretAccessor --format=none
done
gcloud storage buckets add-iam-policy-binding "$BUCKET" \
    --member="serviceAccount:$MLFLOW_ACCOUNT" --role=roles/storage.objectUser --format=none
# a conta da API lê só a senha dela
gcloud secrets add-iam-policy-binding mlflow-api-password \
    --member="serviceAccount:$API_ACCOUNT" --role=roles/secretmanager.secretAccessor --format=none

# o Cloud Run só implanta imagens do Google Cloud ou do Docker Hub: a imagem
# oficial, do GitHub, é copiada para o repositório do projeto
echo "Copiando a imagem do MLflow..."
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker pull --platform linux/amd64 "$MLFLOW_IMAGE"
docker tag "$MLFLOW_IMAGE" "$REGISTRY/mlflow:v3.17.2"
docker push "$REGISTRY/mlflow:v3.17.2"

# o servidor: aberto na internet, com a autenticação do próprio MLflow (o app
# basic-auth), que pede usuário e senha na interface e na API; escala a zero,
# com uma instância no máximo e um processo só (os 4 do padrão passam dos
# 2 GiB); sem os processos de tarefas de GenAI, que o projeto não usa e que
# atrasam em meio minuto a primeira requisição; o banco pelo Cloud SQL e os
# artefatos no bucket, pelo próprio servidor; aceita só os próprios endereços
# no cabeçalho Host. Os segredos chegam como variáveis de ambiente, e a
# configuração da autenticação, como arquivo
echo "Implantando o servidor do MLflow..."
gcloud run deploy "$MLFLOW_SERVICE" \
    --image="$REGISTRY/mlflow:v3.17.2" \
    --region="$REGION" \
    --service-account="$MLFLOW_ACCOUNT" \
    --no-invoker-iam-check \
    --command=mlflow \
    --args=server,--app-name=basic-auth \
    --port=5000 \
    --memory=2Gi \
    --min-instances=0 \
    --max-instances=1 \
    --add-cloudsql-instances="$SQL_CONNECTION" \
    --set-secrets="MLFLOW_BACKEND_STORE_URI=mlflow-backend-store-uri:latest,MLFLOW_AUTH_ADMIN_PASSWORD=mlflow-admin-password:latest,MLFLOW_FLASK_SERVER_SECRET_KEY=mlflow-flask-secret-key:latest,$MLFLOW_AUTH_CONFIG=mlflow-auth-config:latest" \
    --set-env-vars="MLFLOW_HOST=0.0.0.0,MLFLOW_WORKERS=1,MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false,MLFLOW_ARTIFACTS_DESTINATION=$BUCKET,MLFLOW_SERVER_ALLOWED_HOSTS=$MLFLOW_HOSTS,MLFLOW_DISABLE_TELEMETRY=true,MLFLOW_AUTH_CONFIG_PATH=$MLFLOW_AUTH_CONFIG"

# o usuário da API, criado pelo administrador na API do MLflow: com a permissão
# padrão, só lê o registro. A primeira chamada espera o servidor subir
MLFLOW_URL="$(gcloud run services describe "$MLFLOW_SERVICE" --region="$REGION" --format='value(status.url)')"
curl --fail --silent --show-error \
    --user "admin:$ADMIN_PASSWORD" \
    --json "{\"username\": \"pet-adoption-api\", \"password\": \"$API_PASSWORD\"}" \
    "$MLFLOW_URL/api/2.0/mlflow/users/create"
echo

# --- A API e o Gerador de Anúncios -------------------------------------------

# os 2 serviços públicos, criados aqui com a imagem de exemplo do Google: tornar
# um serviço público pede o papel de administrador do Cloud Run, que o GitHub
# Actions não tem; cada deploy só troca a imagem e a configuração
echo "Criando os serviços da API e do Gerador de Anúncios..."
for service in api ui; do
    gcloud run deploy "pet-adoption-$service" \
        --image=us-docker.pkg.dev/cloudrun/container/hello \
        --region="$REGION" \
        --service-account="pet-adoption-$service@$PROJECT_ID.iam.gserviceaccount.com" \
        --no-invoker-iam-check \
        --max-instances=2
done

# --- O que falta fazer no GitHub ----------------------------------------------

echo
echo "Pronto. O MLflow está em $MLFLOW_URL, com o usuário admin e a senha que este comando mostra:"
echo "  gcloud secrets versions access latest --secret=mlflow-admin-password --project=$PROJECT_ID"
echo
echo "Crie as variáveis que o GitHub Actions usa para implantar, com a CLI gh:"
echo "  gh variable set GCP_PROJECT_ID --repo=$GITHUB_REPOSITORY --body=$PROJECT_ID"
echo "  gh variable set GCP_REGION --repo=$GITHUB_REPOSITORY --body=$REGION"
echo "  gh variable set GCP_WORKLOAD_IDENTITY_PROVIDER --repo=$GITHUB_REPOSITORY --body=projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/pet-adoption"
