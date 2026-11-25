---
status: aceita
date: 2026-11-25
---

# A API de predição com FastAPI e Uvicorn

## Contexto e problema

O modelo em produção só é usado pela linha de comando, sobre um CSV: nenhum outro sistema consegue pedir a predição de um anúncio no momento em que ele é publicado. A interface de inferência (ADR 0014) carrega o modelo do registro, mas não valida o anúncio, e o modelo, que limpa os dados do treino, responde a um anúncio com a idade de -5 meses sem avisar. Como servir o modelo por HTTP, com um contrato que recuse o que o domínio diz inválido, que diga em cada resposta qual modelo e qual código responderam, e que use o mesmo carregamento da linha de comando?

## Opções consideradas

- Uma API própria com o FastAPI, servida pelo Uvicorn.
- Uma API própria com o Flask.
- Uma API própria com o Django REST Framework.
- O servidor de modelos do MLflow (`mlflow models serve`).
- O BentoML.

## Decisão

Uma API própria com o FastAPI, servida pelo Uvicorn. O FastAPI valida o corpo das requisições com o Pydantic, o mesmo da configuração (ADR 0005), e gera a documentação OpenAPI do próprio código; o Uvicorn é o servidor ASGI de referência. O Flask e o Django REST Framework pediriam extensões para a validação e a documentação, e o Django traria o ORM e a administração, que um serviço de modelo não usa. O `mlflow models serve` e o BentoML servem o modelo sem código, mas com um contrato genérico de tabelas, sem as regras do domínio nem as versões na resposta.

O contrato:
- **A validação na borda:** o anúncio é um modelo do Pydantic, com as categorias e os limites de `data/domain.py`; o que o domínio diz inválido (uma espécie desconhecida, a idade negativa ou igual à sentinela, a quantidade e a taxa fora dos limites, uma ninhada de adultos, um campo que o contrato não conhece) é recusado com o 422, com o campo e o motivo. O modelo continua limpando os dados do treino, que vêm do sistema de origem.
- **As rotas:** `POST /v1/predict`, para um anúncio, e `POST /v1/predict/batch`, para um lote de até 100. A versão no caminho é a do contrato, e só muda numa mudança incompatível dele.
- **As versões na resposta:** a do modelo, no registro, e a do pacote que respondeu.
- **O carregamento:** o `@champion`, pela interface de inferência, uma vez, na inicialização da API (o *lifespan*): se ele não carrega, a API não sobe.
- **O início:** o comando `pet-adoption serve`, que chama o Uvicorn com a fábrica da aplicação e sem a configuração própria dos registros dele: os registros do servidor saem no formato do projeto.

### Consequências

- Bom: outro sistema pede uma predição por HTTP e sabe, na hora, o que errou no anúncio.
- Bom: cada resposta leva ao modelo do registro e, por ele, aos dados e ao código que o treinaram.
- Bom: a documentação interativa, em `/docs`, sai do próprio código, e não fica desatualizada.
- Ruim: o contrato da API repete o do modelo em outro formato: uma coluna nova no modelo pede um campo novo no anúncio.
- Ruim: a API precisa do servidor do MLflow ligado para subir.
