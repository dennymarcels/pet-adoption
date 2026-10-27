---
status: aceita
date: 2026-10-26
---

# Pandera para a validação dos dados

## Contexto e problema

O pipeline aplicava regras de limpeza, mas nunca conferia se os dados de entrada tinham o formato esperado: uma coluna renomeada ou uma espécie desconhecida passariam sem aviso. Como recusar dados inválidos de forma explícita e rastreável?

## Opções consideradas

- Great Expectations.
- Validação linha a linha com o Pydantic.
- Pandera.

## Decisão

Pandera. Os schemas são classes em Python puro, que validam direto o DataFrame do pandas: o dos dados brutos, o contrato com a fonte, e o dos dados tratados, que confere a limpeza. Um problema estrutural interrompe o pipeline; as linhas com problemas pontuais vão para a quarentena, com o motivo, graças à validação preguiçosa. As constantes de domínio ficam em `data/domain.py`, a fonte única para os schemas e a limpeza.

### Consequências

- Bom: dados inválidos são recusados na entrada, com o motivo registrado.
- Bom: o Pandera gera dados de teste a partir dos schemas, o que os testes vão aproveitar.
- Ruim: os schemas precisam acompanhar as mudanças da fonte.
