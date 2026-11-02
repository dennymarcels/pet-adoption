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
    uv run pytest

# Executa só os testes rápidos, sem medir a cobertura
test-fast:
    uv run pytest -m "not slow" --no-cov

# Treina o modelo e o salva em artifacts/
train:
    uv run pet-adoption train

# Avalia o modelo salvo no conjunto de teste
evaluate:
    uv run pet-adoption evaluate

# Calcula as probabilidades dos anúncios de um CSV
predict input output:
    uv run pet-adoption predict {{input}} {{output}}
