---
status: aceita
date: 2026-10-14
---

# O notebook de prova de conceito como ponto de partida

## Contexto e problema

O estudo que originou o projeto está em `notebooks/pet_adoption_poc.ipynb`: ele define o problema, explora os dados, compara modelos e chega a um resultado validado. O produto deve ser reescrito do zero ou construído a partir desse notebook?

## Opções consideradas

- Reescrever o projeto do zero, descartando o notebook.
- Partir do notebook, levando o código dele aos poucos para o pacote.

## Decisão

Partir do notebook. As decisões de método dele (separação do teste, critério de avaliação, tratamento dos dados) já foram validadas, e o código do pacote deve reproduzir os mesmos resultados. O notebook fica no repositório como registro do estudo.

### Consequências

- Bom: o comportamento esperado do produto já é conhecido, e pode ser verificado.
- Ruim: o notebook tem limitações de formato, que precisam ser resolvidas uma a uma.
