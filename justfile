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

# Testa o modelo gravado pelo treino: rode depois de `just train`
test-model:
    uv run pytest -m model --no-cov

# Prepara os dados e treina o modelo pelo pipeline do DVC
train:
    uv run dvc repro

# Avalia o modelo salvo no conjunto de teste
evaluate:
    uv run pet-adoption evaluate

# Calcula as probabilidades dos anúncios de um CSV
predict input output:
    uv run pet-adoption predict {{input}} {{output}}
