---
status: aceita
date: 2026-11-18
---

# Pydantic Settings e YAML para a configuração dos experimentos

## Contexto e problema

O modelo, os hiperparâmetros e a semente do treino estavam escritos no código: trocar de modelo era editar o código, e nada dizia com que configuração um modelo tinha sido treinado. Como tirar o experimento do código, validá-lo antes do treino, mudar um valor numa execução e saber depois com que configuração cada modelo foi treinado?

## Opções consideradas

- Formato dos arquivos: YAML, TOML e JSON.
- Leitura e validação: Pydantic Settings, o mesmo da configuração do ambiente, e Hydra.
- Sobrescrita pela linha de comando: uma opção do Typer e a leitura de linha de comando do Pydantic Settings.

## Decisão

Um arquivo YAML por experimento, em `configs/experiments/`, com um comentário em cada valor, lido pela classe `ExperimentSettings`, do mesmo Pydantic Settings da configuração do ambiente: um único mecanismo de configuração. A escolha do modelo é uma união discriminada pelo campo `name`, e cada modelo valida os seus hiperparâmetros e recusa um campo desconhecido. O experimento tem só 2 fontes, o arquivo e a linha de comando: o `.env` e as variáveis de ambiente não mudam o resultado do treino. A opção `--set` do comando `train` sobrescreve um valor numa execução; o Typer continua sendo o único leitor da linha de comando, e a classe do experimento valida o valor. A separação em treino e teste fica fora do experimento, fixa, porque faz parte da avaliação: só com o mesmo conjunto de teste os experimentos são comparáveis. O experimento usado, já com as sobrescritas, é gravado ao lado do modelo, e repete o treino.

### Consequências

- Bom: um erro de digitação ou um valor fora do intervalo falha antes do treino, com o nome do campo.
- Bom: o mesmo experimento, com os mesmos dados e no mesmo ambiente, dá o mesmo modelo.
- Bom: um modelo novo é uma classe de configuração, um arquivo e uma linha no dicionário dos estimadores.
- Ruim: a sobrescrita não fica em nenhum arquivo versionado: um experimento que vai ser comparado com outros precisa do seu arquivo.
- Ruim: o registro diz com que configuração o modelo foi treinado, mas não com que versão dos dados.
