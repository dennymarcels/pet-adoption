# pet-adoption

Estima, no momento em que um anúncio de adoção é publicado, a probabilidade de o pet ser adotado em até 30 dias.

O projeto parte de um notebook de prova de conceito (`notebooks/pet_adoption_poc.ipynb`) e está sendo transformado num pacote Python pronto para produção.

## Instalação

Requer o [uv](https://docs.astral.sh/uv/). Clone este repositório e, na pasta dele, crie o ambiente:

```bash
uv sync
```

O uv instala a versão do Python indicada em `.python-version`, cria o ambiente virtual na pasta `.venv` e instala o projeto e as dependências, nas versões travadas no `uv.lock`.

Em seguida, baixe os dados, que ficam fora do Git (seção "Dados"):

```bash
uv run dvc pull
```

## Execução

Prepare os dados e treine o modelo pelo pipeline do DVC, avalie o modelo no conjunto de teste e calcule as probabilidades de adoção rápida dos anúncios de um CSV:

```bash
uv run dvc repro
uv run pet-adoption evaluate
uv run pet-adoption predict data/raw/pets_adoption_br.csv artifacts/predictions.csv
```

O pipeline, em `dvc.yaml`, tem 2 etapas, cada uma com um comando do pacote: `prepare`, que valida e trata os anúncios brutos e grava os dados tratados, em `data/prepared/listings.csv`, e a quarentena; e `train`, que treina o experimento de `configs/experiments/logistic_regression.yaml` com os dados tratados. O `dvc repro` só roda de novo a etapa cujos dados, código ou experimento mudaram, e registra no `dvc.lock` a versão de cada um, o que liga o modelo aos dados que o treinaram. Depois de rodar o pipeline, envie os dados e o modelo ao remoto com `uv run dvc push`.

Cada comando mostra as suas opções com `--help`, e `uv run pet-adoption --version` mostra a versão instalada. Os comandos do dia a dia também estão no `justfile`: `uv run just --list` lista todas as receitas.

O notebook de prova de conceito, em `notebooks/pet_adoption_poc.ipynb`, usa as funções do pacote: abra-o no VS Code, selecione o ambiente `.venv` como kernel e execute todas as células.

## Testes

A suíte fica em `tests/`: testes de unidade em `tests/unit/`, de integração e de ponta a ponta em `tests/integration/`, os testes do modelo treinado em `tests/model/` e o teste de regressão, que compara o pipeline com as saídas do notebook, em `tests/characterization/`. Rode tudo, com a medição da cobertura, com `uv run just test`; a suíte falha se a cobertura do pacote ficar abaixo do limite. No dia a dia, `uv run just test-fast` roda só os testes rápidos, sem a cobertura; um hook do pre-commit os roda antes de cada push. Os testes do modelo rodam depois do treino, sobre o modelo gravado e os dados tratados: `uv run just train`, que roda o pipeline, e, em seguida, `uv run just test-model`.

## Configuração

Os caminhos usados pelo projeto ficam em `configs/base.yaml`. Para mudá-los na sua máquina, copie o `.env.example` para `.env` e ajuste os valores; em outros ambientes, use variáveis de ambiente com o prefixo `PET_ADOPTION_`, como `PET_ADOPTION_PATHS__DATA`. As opções da linha de comando, como `--data-path`, valem só para aquela execução e sobrescrevem tudo.

O modelo, os hiperparâmetros e a semente do treino ficam num arquivo de experimento, em `configs/experiments/`: um arquivo para cada modelo, validado antes do treino. O comando `train` treina o experimento de `paths.experiment`, a regressão logística, e a opção `--experiment-path` escolhe outro, fora do pipeline:

```bash
uv run pet-adoption train --experiment-path configs/experiments/random_forest.yaml
```

A opção `--set` sobrescreve um valor do experimento só naquela execução, e pode se repetir:

```bash
uv run pet-adoption train --set model.C=0.5 --set seed=7
```

Os valores do experimento só vêm do arquivo e da linha de comando: o `.env` e as variáveis de ambiente podem trocar o caminho do arquivo, como os outros caminhos, mas não um valor dele. O experimento usado, já com as sobrescritas, é gravado ao lado do modelo, em `artifacts/model.yaml`; com `--experiment-path artifacts/model.yaml`, ele repete o treino.

## Dados

Os dados ficam fora do Git, versionados pelo [DVC](https://dvc.org/): o Git guarda só um arquivo pequeno para cada um, como `data/raw/pets_adoption_br.csv.dvc`, com o hash do conteúdo, e o conteúdo fica no remoto do DVC, configurado no `.dvc/config`, a pasta `dvc-storage` ao lado do repositório. O `uv run dvc pull` traz os dados da versão do commit atual; depois de mudar os dados, o `uv run dvc push` os envia ao remoto.

## Validação dos dados

Na preparação dos dados, os anúncios são validados por schemas do Pandera, em `src/pet_adoption/data/schemas.py`. Um problema estrutural, como uma coluna que falta, interrompe o comando `prepare`. As linhas com problemas pontuais, como uma espécie desconhecida ou uma identificação repetida, vão para a quarentena, em `data/quarantine/listings.csv`, com o motivo na coluna `motivo`, e o comando segue com as válidas; se a quarentena passar de 5% dos anúncios, o comando falha. A quarentena é uma saída do pipeline, versionada pelo DVC com os dados tratados.

## Registros

Os comandos registram o que acontece na saída de erro, e o resultado, como as métricas da avaliação, na saída padrão. O nível mínimo e o formato ficam no grupo `logging` do `configs/base.yaml`: `console`, legível no terminal, ou `json`, uma linha por evento, para ferramentas de observabilidade. Para ver os detalhes de uma execução, use `PET_ADOPTION_LOGGING__LEVEL=DEBUG`.

## Saiba mais

- [Registro de mudanças](CHANGELOG.md)
- [Como contribuir](CONTRIBUTING.md)
- [Decisões de arquitetura](docs/adr/)
- [Licença](LICENSE)
