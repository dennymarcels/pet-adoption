# O MLflow se configura por variáveis de ambiente, que valem para todas as receitas:
# sem enviar dados de uso, com os registros no formato do projeto e, como o servidor
# é local, com poucas novas tentativas de uma requisição que falha (o padrão, 7,
# com esperas crescentes, prende o comando por minutos se o servidor está desligado)
export MLFLOW_DISABLE_TELEMETRY := "true"
export MLFLOW_CONFIGURE_LOGGING := "false"
export MLFLOW_HTTP_REQUEST_MAX_RETRIES := "2"
export MLFLOW_HTTP_REQUEST_TIMEOUT := "10"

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

# Prepara os dados, treina e avalia o modelo pelo pipeline do DVC; precisa do servidor do MLflow
train:
    uv run dvc repro

# Inicia o servidor do MLflow em http://127.0.0.1:5000, com o banco em mlflow.db
mlflow:
    uv run mlflow server --backend-store-uri sqlite:///mlflow.db

# Testa o candidato e, se ele passar, o promove a @champion pela regra de seleção
promote: test-model
    uv run pet-adoption promote

# Busca o algoritmo e os hiperparâmetros; o melhor vai para configs/experiments/tuned.yaml
tune:
    uv run pet-adoption tune

# Calcula as probabilidades dos anúncios de um CSV
predict input output:
    uv run pet-adoption predict {{input}} {{output}}

# Serve o modelo em produção pela API, em http://127.0.0.1:8000; precisa do servidor do MLflow
serve *options:
    uv run pet-adoption serve {{options}}

# Inicia o Gerador de Anúncios em http://127.0.0.1:8501; precisa da API no ar (just serve)
ui:
    uv run streamlit run app/listing_generator.py
