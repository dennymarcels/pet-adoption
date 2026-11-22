---
status: aceita
date: 2026-11-22
---

# Optuna para a busca de hiperparâmetros

## Contexto e problema

Os hiperparâmetros dos experimentos vinham do notebook, escolhidos à mão, "razoáveis, sem otimização extensiva", e o algoritmo também. Testar outras combinações à mão é lento e não deixa registro do que foi tentado. Como buscar o algoritmo e os hiperparâmetros de forma sistemática, sem usar o conjunto de teste para escolher, e com cada tentativa registrada?

## Opções consideradas

- `GridSearchCV` e `RandomizedSearchCV`, do scikit-learn.
- Hyperopt.
- Ray Tune.
- Optuna.

## Decisão

Optuna. O espaço de busca é definido pelo próprio código, à medida que a tentativa roda (*define-by-run*): o algoritmo é um hiperparâmetro, e o espaço de cada um fica dentro do ramo dele. O amostrador TPE concentra as tentativas nas regiões promissoras, e a poda interrompe, a cada dobra da validação cruzada, a tentativa que fica abaixo da mediana das anteriores. O estudo fica num banco SQLite e continua de onde parou. A busca só vê o conjunto de treino, com a métrica, as dobras e a semente da regra de seleção, a mesma da promoção; cada tentativa é uma execução aninhada no MLflow, e o resultado é um arquivo de experimento, treinado pelo pipeline e promovido pela regra, como qualquer outro. O `GridSearchCV` e o `RandomizedSearchCV` não pedem dependência, mas não podam nem guardam o estudo, e a grade cresce com cada hiperparâmetro; o Hyperopt tem um TPE parecido, com o espaço declarado antes e menos ativo; o Ray Tune distribui a busca entre máquinas, o que o projeto não precisa.

### Consequências

- Bom: a busca é reprodutível pela semente e registrada tentativa por tentativa.
- Bom: o resultado só substitui o modelo em produção se vencer a regra de seleção.
- Ruim: o estudo do Optuna e o MLflow guardam, cada um, uma parte da busca: o estado do amostrador e o histórico comparável das tentativas.
- Ruim: a busca completa leva alguns minutos, e por isso fica fora do pipeline.
