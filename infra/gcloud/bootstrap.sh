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
# os endereços que o Cloud Run dá ao serviço do MLflow: o novo, com o número do
# projeto, e o antigo, com um código aleatório, que o proxy do gcloud usa
MLFLOW_HOSTS="$MLFLOW_SERVICE-*.run.app"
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
gcloud sql databases create mlflow --instance="$SQL_INSTANCE"
# a senha do usuário do MLflow, gerada aqui: ninguém precisa conhecê-la
DB_PASSWORD="$(openssl rand -hex 24)"
gcloud sql users create mlflow --instance="$SQL_INSTANCE" --password="$DB_PASSWORD"

# o endereço do banco, com a senha, é um segredo: vai para o Secret Manager,
# guardado na região, e o servidor do MLflow o recebe como variável de ambiente
printf '%s' "postgresql+psycopg2://mlflow:$DB_PASSWORD@/mlflow?host=/cloudsql/$SQL_CONNECTION" |
    gcloud secrets create mlflow-backend-store-uri \
        --replication-policy=user-managed \
        --locations="$REGION" \
        --data-file=-

# --- Os artefatos dos modelos -------------------------------------------------

# um bucket privado: sem acesso público e com as permissões só pelo IAM
echo "Criando o bucket dos artefatos..."
gcloud storage buckets create "$BUCKET" \
    --location="$REGION" \
    --uniform-bucket-level-access \
    --public-access-prevention

# --- O servidor do MLflow -----------------------------------------------------

# o que a conta do MLflow pode fazer: conectar-se ao Cloud SQL, ler o segredo
# do banco e ler e gravar os artefatos no bucket
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:$MLFLOW_ACCOUNT" --role=roles/cloudsql.client --condition=None --format=none
gcloud secrets add-iam-policy-binding mlflow-backend-store-uri \
    --member="serviceAccount:$MLFLOW_ACCOUNT" --role=roles/secretmanager.secretAccessor --format=none
gcloud storage buckets add-iam-policy-binding "$BUCKET" \
    --member="serviceAccount:$MLFLOW_ACCOUNT" --role=roles/storage.objectUser --format=none

# o Cloud Run só implanta imagens do Google Cloud ou do Docker Hub: a imagem
# oficial, do GitHub, é copiada para o repositório do projeto
echo "Copiando a imagem do MLflow..."
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker pull --platform linux/amd64 "$MLFLOW_IMAGE"
docker tag "$MLFLOW_IMAGE" "$REGISTRY/mlflow:v3.17.2"
docker push "$REGISTRY/mlflow:v3.17.2"

# o servidor: restrito a quem tem o papel de invocador; escala a zero, com uma
# instância no máximo e um processo só (os 4 do padrão passam dos 2 GiB); sem os
# processos de tarefas de GenAI, que o projeto não usa e que atrasam em meio
# minuto a primeira requisição; o banco pelo Cloud SQL e os artefatos no bucket,
# pelo próprio servidor; aceita só os próprios endereços no cabeçalho Host
echo "Implantando o servidor do MLflow..."
gcloud run deploy "$MLFLOW_SERVICE" \
    --image="$REGISTRY/mlflow:v3.17.2" \
    --region="$REGION" \
    --service-account="$MLFLOW_ACCOUNT" \
    --no-allow-unauthenticated \
    --command=mlflow \
    --args=server \
    --port=5000 \
    --memory=2Gi \
    --min-instances=0 \
    --max-instances=1 \
    --add-cloudsql-instances="$SQL_CONNECTION" \
    --set-secrets=MLFLOW_BACKEND_STORE_URI=mlflow-backend-store-uri:latest \
    --set-env-vars="MLFLOW_HOST=0.0.0.0,MLFLOW_WORKERS=1,MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false,MLFLOW_ARTIFACTS_DESTINATION=$BUCKET,MLFLOW_SERVER_ALLOWED_HOSTS=$MLFLOW_HOSTS,MLFLOW_DISABLE_TELEMETRY=true"

# a API, e só ela, pode chamar o servidor do MLflow
gcloud run services add-iam-policy-binding "$MLFLOW_SERVICE" \
    --region="$REGION" \
    --member="serviceAccount:$API_ACCOUNT" \
    --role=roles/run.invoker \
    --format=none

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
echo "Pronto. No GitHub, crie estas variáveis do repositório (Settings > Secrets and variables > Actions > Variables):"
echo "  GCP_PROJECT_ID: $PROJECT_ID"
echo "  GCP_REGION: $REGION"
echo "  GCP_WORKLOAD_IDENTITY_PROVIDER: projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/pet-adoption"
