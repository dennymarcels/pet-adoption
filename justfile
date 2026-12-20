# O MLflow se configura por variáveis de ambiente, que valem para todas as receitas:
# sem enviar dados de uso, com os registros no formato do projeto, com poucas novas
# tentativas de uma requisição que falha (o padrão, 7, com esperas crescentes,
# prende o comando por minutos se o servidor está desligado) e com tempo para o
# servidor da nuvem, que escala a zero, subir (cerca de meio minuto); um servidor
# local desligado recusa a conexão na hora, sem esperar o tempo limite
export MLFLOW_DISABLE_TELEMETRY := "true"
export MLFLOW_CONFIGURE_LOGGING := "false"
export MLFLOW_HTTP_REQUEST_MAX_RETRIES := "2"
export MLFLOW_HTTP_REQUEST_TIMEOUT := "60"

# O Evidently, do monitoramento, não envia dados de uso: só o serviço da
# interface dele os envia, mas a variável desliga o envio em todo o pacote
export DO_NOT_TRACK := "1"

# Lista as receitas
default:
    @just --list

# Formata o código e verifica o lint
lint:
    uv run ruff check --fix
    uv run ruff format

# Verifica os tipos
typecheck:
    uv run mypy

# Executa os testes
test:
    uv run pytest -m "not model"

# Executa só os testes rápidos, sem medir a cobertura
test-fast:
    uv run pytest -m "not slow and not model" --no-cov

# Testa o candidato (@challenger) do registro: rode depois de `just train`
test-model:
    uv run pytest -m model --no-cov

# Prepara os dados, treina e avalia o modelo pelo pipeline do DVC; precisa do servidor do MLflow (just up)
train:
    uv run dvc repro

# Roda o fluxo de treino na sua máquina, com um lote ou com a zona de chegada; precisa do Prefect e do MLflow (just up)
pipeline source="":
    uv run python -m pipelines.flows {{source}}

# Roda o fluxo de monitoramento na sua máquina, com o lote completo que chegou ou sem ele; precisa do Prefect, do MLflow e do banco das predições (just up)
monitor labels="":
    uv run python -m pipelines.flows monitor {{labels}}

# Aplica as implantações dos fluxos (prefect.yaml) no Prefect da nuvem, com as agendas, os gatilhos e a imagem dos treinos
deploy-flow image:
    PIPELINE_IMAGE={{image}} uv run prefect --no-prompt deploy --all

# Testa o candidato e, se ele passar, o promove a @champion pela regra de seleção
promote: test-model
    uv run pet-adoption promote

# Busca o algoritmo e os hiperparâmetros; o melhor vai para configs/experiments/tuned.yaml
tune:
    uv run pet-adoption tune

# Calcula as probabilidades dos anúncios de um CSV
predict input output:
    uv run pet-adoption predict {{input}} {{output}}

# Sobe o ambiente local pelo Docker Compose, com os perfis do .env, e espera os serviços saudáveis
up:
    docker compose up --build --detach --wait

# Para e remove os containers do ambiente local
down:
    docker compose down

# Acompanha os registros dos containers, de todos ou dos serviços indicados
logs *services:
    docker compose logs --follow {{services}}

# Prepara o Terraform de um ambiente: os provedores e o estado, no bucket dado
tf-init bucket env="production":
    terraform -chdir=infra/terraform/environments/{{env}} init -backend-config="bucket={{bucket}}"

# Mostra o que o Terraform mudaria na nuvem, num ambiente
tf-plan env="production":
    terraform -chdir=infra/terraform/environments/{{env}} plan

# Aplica as mudanças num ambiente, depois de mostrar o plano e pedir a confirmação
tf-apply env="production":
    terraform -chdir=infra/terraform/environments/{{env}} apply

# Roda os testes de plano dos módulos e dos ambientes do Terraform, sem a nuvem
tf-test:
    #!/usr/bin/env bash
    set -euo pipefail
    for tests in infra/terraform/modules/*/tests infra/terraform/environments/*/tests; do
        dir="$(dirname "$tests")"
        terraform -chdir="$dir" init -backend=false -input=false > /dev/null
        terraform -chdir="$dir" test
    done
