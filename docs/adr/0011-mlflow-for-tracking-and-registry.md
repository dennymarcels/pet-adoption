---
status: aceita
date: 2026-11-22
---

# MLflow para o rastreamento dos experimentos e o registro de modelos

## Contexto e problema

O comando `evaluate` imprimia as métricas no terminal, e elas se perdiam: nenhum lugar guardava o histórico das avaliações, para comparar um modelo com os anteriores, nem dizia qual modelo está em uso. O DVC liga o modelo aos dados e ao código, mas só para a versão atual de cada commit, e não compara execuções. Onde guardar as execuções de treino, com os parâmetros, as métricas e o modelo, e como dar ao modelo um ciclo de vida, de candidato a modelo em produção?

## Opções consideradas

- Weights & Biases.
- Neptune, que encerrou o serviço em março de 2026.
- ClearML.
- O rastreamento do próprio DVC (`dvc exp` e `dvc metrics`).
- MLflow.

## Decisão

MLflow, com um servidor local (`just mlflow`), com o banco num arquivo SQLite e os artefatos numa pasta. Ele é aberto e auto-hospedável, e reúne o rastreamento das execuções, com a interface para compará-las, e o registro de modelos, com versões numeradas e *aliases* (`@challenger`, `@champion`) no lugar dos *stages* descontinuados. A etapa `evaluate` do pipeline do DVC registra cada avaliação como uma execução, com o hash dos dados e o do modelo, iguais aos do DVC, que ligam a execução às versões dos dados e ao commit que integrou o `dvc.lock`. O modelo só passa a `@champion` por uma regra de seleção escrita antes de ver os resultados. As funções não se repetem: o DVC guarda os dados, o modelo e o cache das etapas, e o MLflow, o histórico das execuções e o ciclo de vida do modelo; a cópia do modelo no registro é a que a API vai carregar. O Weights & Biases é um serviço, com a melhor colaboração e os melhores painéis, mas os dados ficam fora da nossa infraestrutura; o ClearML é aberto, mas traz a orquestração, que o projeto não precisa; o rastreamento do DVC não precisa de servidor, mas não tem registro de modelos nem uma interface de comparação.

### Consequências

- Bom: toda avaliação fica guardada e comparável, com o caminho de volta aos dados e ao código.
- Bom: quem usa o modelo pede o `@champion` e não muda quando o modelo troca.
- Ruim: o `dvc repro` precisa do servidor ligado.
- Ruim: o MLflow traz muitas dependências (o servidor, o banco), que o projeto passa a instalar.
