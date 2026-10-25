---
status: aceita
date: 2026-10-23
---

# Pydantic Settings para a configuração

## Contexto e problema

Os caminhos dos dados e do modelo estavam escritos no código, e o notebook dependia de ser executado de uma pasta específica. Como tirar do código os valores que mudam entre ambientes, com validação e uma ordem clara entre as fontes?

## Opções consideradas

- `os.environ`, com o python-dotenv para o `.env`.
- environs.
- python-decouple.
- Dynaconf.
- Pydantic Settings.

## Decisão

Pydantic Settings. A configuração é uma classe com campos tipados, validada ao ser lida, com as fontes em camadas: variáveis de ambiente, `.env`, `configs/base.yaml` e valores padrão, nessa ordem de precedência; a linha de comando sobrescreve tudo. Usa o mesmo Pydantic que vai validar os dados da API e a configuração dos experimentos.

### Consequências

- Bom: um valor inválido falha logo ao ser lido, com uma mensagem clara.
- Bom: os caminhos funcionam de qualquer pasta, porque partem da raiz do repositório.
- Ruim: a configuração depende do Pydantic, uma biblioteca a mais no pacote.
