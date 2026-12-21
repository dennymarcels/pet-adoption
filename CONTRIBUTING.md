# Como contribuir

## Preparando o ambiente

Siga a seção "Instalação" do [README](README.md) e, em seguida, instale os hooks de pré-commit, que verificam cada commit antes de ele ser criado e rodam os testes rápidos antes de cada push. O hook do código do Terraform pede o Terraform 1.16.5 instalado na máquina:

```bash
uv run pre-commit install
```

## Organização do repositório

- `src/pet_adoption/`: o pacote, onde ficam as regras e os cálculos; a interface pública, a de inferência, fica em `serving/` e é a única listada no `__all__` do pacote; a API de predição fica ao lado dela, em `serving/api.py`, com o contrato em `serving/schemas.py`; o monitoramento do modelo fica em `monitoring/`: o registro das predições, em `predictions.py`, a comparação pelo Evidently, em `report.py`, e o histórico no MLflow, em `history.py`, importados só pelo comando `monitor`, porque o Evidently é do extra `monitoring`.
- `app/`: o Gerador de Anúncios, a interface web, fora do pacote: a página (`listing_generator.py`), o cliente da API, o anúncio e a configuração dela; a do servidor do Streamlit fica em `.streamlit/config.toml`.
- `configs/`: a configuração versionada: `base.yaml`, com os caminhos, os registros e o servidor do MLflow; os experimentos de treino, em `experiments/`; a regra de seleção entre modelos, em `selection.yaml`; a busca de hiperparâmetros, em `tuning.yaml`; as regras do monitoramento do modelo, em `monitoring.yaml`; e a do Gerador de Anúncios, em `listing_generator.yaml`, com o modelo de texto do anúncio, `listing_template.j2`.
- `notebooks/`: o notebook de prova de conceito, que deu origem ao projeto.
- `data/`: os dados, versionados pelo DVC, e não pelo Git: em `raw/`, a extração, que só muda pela ingestão dos lotes novos, sem alterar as linhas que já estão nela; em `prepared/` e `quarantine/`, as saídas da preparação: os anúncios válidos, ainda brutos, e os inválidos; em `incoming/`, fora do Git, a zona de chegada dos lotes.
- `dvc.yaml` e `dvc.lock`: o pipeline e o registro da última execução.
- `artifacts/`: o modelo treinado pelo pipeline, com a limpeza dentro, e o experimento que o treinou, fora do Git.
- `pipelines/`: os fluxos do Prefect, o treino e o monitoramento, fora do pacote: só chamam os comandos do projeto; as métricas de cada execução ficam em `telemetry.py`.
- `tests/`: os testes automatizados.
- `docker/`: os Dockerfiles das imagens de container (a API, o Gerador de Anúncios, os treinos, com o começo de cada um, `run-flow.sh`, o Prometheus, o Grafana e o node_exporter da produção), construídas a partir da raiz do repositório (o Prometheus e o Grafana com a configuração de `monitoring/`); o `.dockerignore`, na raiz, lista o que pode entrar nelas.
- `monitoring/`: a configuração da observabilidade (não confundir com o monitoramento do modelo, em `src/pet_adoption/monitoring/`), que vai para as imagens dela: a do Prometheus, em `prometheus/`, e a do Grafana, em `grafana/`, com a fonte de dados e os alertas em `provisioning/` e o painel em `dashboards/`.
- `compose.yaml` e `compose.override.yaml`: o ambiente local com o Docker Compose, a base e o arquivo do desenvolvimento; o banco das predições é o serviço `postgres`.
- `infra/terraform/`: a infraestrutura de produção no Google Cloud, declarada no Terraform: os módulos, em `modules/`, cada um com os testes de plano, e a produção, em `environments/production/`; a VM da observabilidade sobe os containers pelo `cloud-init` e pelo script do módulo `observability`.
- `infra/configure.sh`: a configuração da aplicação na nuvem, depois do `apply`: os usuários do MLflow, os usuários do banco das predições (pelo Job da migração, com o script `migrate.sh` do módulo `model-monitoring`), os tokens do GitHub e o *work pool* do Prefect.
- `prefect.yaml`: as implantações dos fluxos de treino e de monitoramento no Prefect da nuvem, com a agenda e os gatilhos.
- `scripts/`: o teste de fumaça do deploy e o gerador de lotes, que simula a chegada de anúncios novos.
- `docs/adr/`: os registros de decisões de arquitetura.

## Fluxo de trabalho

O projeto segue o fluxo de trabalho GitHub Flow:

1. Crie uma branch a partir da `main` atualizada, com o tipo de mudança como prefixo. Os tipos são os mesmos das mensagens de commit: `feat`, `fix`, `docs`, `test`, `refactor`, `style`, `perf`, `build`, `ci` e `chore`; o significado de cada um está na [configuração convencional do commitlint](https://github.com/conventional-changelog/commitlint/tree/master/%40commitlint/config-conventional). Exemplos: `feat/train-command`, `fix/fee-limit`.
2. Faça os commits na branch, com mensagens no padrão [Conventional Commits](https://www.conventionalcommits.org/pt-br/v1.0.0/): `tipo(escopo opcional): descrição`. Exemplos: `feat(cli): adiciona o comando de treino`, `fix(data): corrige o limite da taxa de adoção`.
3. Se a mudança alterou os dados, o código das etapas do pipeline ou um experimento, rode o pipeline com `uv run just train`, com o servidor do MLflow ligado (`uv run just up`), para o `dvc.lock` entrar no commit e a avaliação ficar registrada (a promoção do modelo, com `uv run just promote`, é uma decisão à parte, depois da integração), e envie os dados e o modelo ao remoto com `uv run dvc push`. Envie a branch e abra um pull request para a `main`, preenchendo o template. O título do pull request segue o mesmo padrão das mensagens, porque vira a mensagem do commit na `main`.
4. A integração contínua, no GitHub Actions, confere o pull request a cada push: os hooks do pre-commit, a suíte nas versões do Python que o projeto aceita, as vulnerabilidades das dependências, as imagens de container (a construção, o teste de fumaça e as vulnerabilidades) e o título.
5. Depois da revisão, com a integração contínua verde, o pull request é integrado por squash, e a branch é apagada.
6. Se o título lança uma versão, a tag dela dispara o deploy: o canário, com o teste de fumaça e 10% do tráfego, e a produção, com a aprovação do ambiente `production`. Só uma versão lançada vai para a produção, nunca uma branch.

Um defeito em produção segue o mesmo fluxo, sem atalho: primeiro o rollback, à mão, pelo comando do [README](README.md#produção); depois a correção, numa branch `fix/` a partir da `main`, com um teste que reproduz o defeito, que lança uma versão de correção e passa pelo mesmo canário.

O treino de produção, no Prefect da nuvem, segue o mesmo fluxo: cada execução com anúncios novos abre um pull request dos dados, de uma branch `data/<execução>`, com o título `chore(data): anexa os anúncios novos e retreina o modelo` e o resumo da execução (a ingestão, a quarentena e a promoção). Ele só muda os ponteiros do DVC, o `dvc.lock` e o da extração; os dados já estão no remoto. O fluxo pede a integração automática, por squash: o GitHub integra o pull request sozinho quando a integração contínua passa, sem a revisão de uma pessoa, porque o treino só roda quando o monitoramento pede e a promoção segue a regra de seleção, depois dos testes do modelo. O resumo fica no pull request, para examinar a quarentena quando ela tiver anúncios. Depois, na sua máquina, traga os dados com a `main`:

```bash
git switch main && git pull
uv run dvc pull
```

A infraestrutura, em `infra/terraform/`, também muda por pull request: rode `uv run just tf-test` antes de abrir o pull request; o workflow Terraform comenta nele o resumo dos planos do staging e da produção, que quem revisa confere, e, depois da integração, aplica o do staging e, com a aprovação do ambiente `infrastructure`, o da produção. Ninguém aplica um ambiente da própria máquina, menos no primeiro `apply` de um projeto novo.

A branch `main` é protegida: nenhuma mudança entra nela sem um pull request com a integração contínua verde.

## Regras

- Nomes de pacotes, módulos, funções, variáveis, pastas e arquivos em inglês; documentação, comentários e mensagens em português.
- Toda decisão de arquitetura nova ganha um registro em `docs/adr/`, no formato MADR.
- A interface, em `app/`, só fala com a API, por HTTP: nunca importa o pacote `pet_adoption` nem as bibliotecas do modelo, e as dependências dela ficam no grupo `ui`. O Ruff recusa a importação (`app/ruff.toml`).
- As versões, o [registro de mudanças](CHANGELOG.md) e as tags de versão saem do release automatizado, a cada push na `main`, a partir das mensagens dos commits: `feat` lança uma versão com funcionalidade nova, `fix` e `perf`, uma de correção, e os outros tipos não lançam versão. Por isso, escreva o título do pull request para quem usa o projeto: ele vira a entrada do registro.
- Toda dependência nova de execução, no pacote ou no grupo `ui`, entra numa imagem de container e passa pela varredura dela: prefira a que traz menos dependências, como o `mlflow-skinny` no lugar do `mlflow`.
- Uma métrica nova fica em `src/pet_adoption/serving/metrics.py`, com o nome no padrão do OpenTelemetry (minúsculas, separadas por pontos, com a unidade no `unit`) e só com atributos de poucos valores, como a versão do modelo: nunca o identificador da requisição nem um dado do anúncio, que criariam uma série por valor. As métricas do processo vêm do instrumentador oficial, configurado no mesmo arquivo: só as do processo, nunca as da máquina, que no Cloud Run é da plataforma.
- O painel e os alertas do Grafana só mudam pelos arquivos de `monitoring/grafana/`, pelo pull request: o que muda na interface se perde na troca do container.
- Todo código novo vem com testes. A cobertura do pacote e da interface não pode cair: quando ela subir, suba o limite `fail_under`, no `pyproject.toml`, para logo abaixo dela.
