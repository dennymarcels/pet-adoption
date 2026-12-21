# Registro de mudanças

Todas as mudanças relevantes deste projeto são registradas neste arquivo.

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e o projeto adota o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

<!-- versões -->

## [0.29.0](../../compare/v0.28.0...v0.29.0) - 2026-12-21

### Adicionado

- Mede os fluxos de treino e de monitoramento com o OpenTelemetry.

## [0.28.0](../../compare/v0.27.0...v0.28.0) - 2026-12-21

### Adicionado

- Retreina o modelo quando o monitoramento pede.

## [0.27.0](../../compare/v0.26.0...v0.27.0) - 2026-12-21

### Adicionado

- Mede o drift e a performance realizada com o Evidently.

## [0.26.0](../../compare/v0.25.0...v0.26.0) - 2026-12-21

### Adicionado

- Registra as predições dos anúncios publicados.

## [0.25.0](../../compare/v0.24.0...v0.25.0) - 2026-12-16

### Adicionado

- Mede as requisições e as predições da API com o OpenTelemetry.

## [0.24.0](../../compare/v0.23.0...v0.24.0) - 2026-12-09

### Adicionado

- Promove o retreino do mesmo experimento com os dados novos.

## [0.23.0](../../compare/v0.22.1...v0.23.0) - 2026-12-09

### Adicionado

- Anexa os lotes novos à extração.

## [0.22.1](../../compare/v0.22.0...v0.22.1) - 2026-12-08

### Corrigido

- Decide a adoção do lote pelo mesmo limiar da rota única.

## [0.22.0](../../compare/v0.21.0...v0.22.0) - 2026-12-08

### Adicionado

- Devolve a predição de adoção pelo limiar da configuração.

## [0.21.0](../../compare/v0.20.0...v0.21.0) - 2026-12-08

### Adicionado

- Implanta a API e a interface no Cloud Run a cada versão.

## [0.20.0](../../compare/v0.19.0...v0.20.0) - 2026-12-01

### Adicionado

- Grava os registros num arquivo, com rotação.

## [0.19.0](../../compare/v0.18.0...v0.19.0) - 2026-11-29

### Adicionado

- Sugere melhorias pelo ganho estimado de cada mudança.

## [0.18.0](../../compare/v0.17.0...v0.18.0) - 2026-11-29

### Adicionado

- Gera o anúncio e o score num formulário com o Streamlit.

## [0.17.0](../../compare/v0.16.0...v0.17.0) - 2026-11-25

### Adicionado

- Acrescenta as sondas de saúde e o identificador de correlação.

## [0.16.0](../../compare/v0.15.0...v0.16.0) - 2026-11-25

### Adicionado

- Serve o modelo por uma API com FastAPI.

## [0.15.0](../../compare/v0.14.0...v0.15.0) - 2026-11-23

### Adicionado

- Carrega o modelo do registro com a conferência do hash.

## [0.14.0](../../compare/v0.13.0...v0.14.0) - 2026-11-23

### Adicionado

- Leva a limpeza e os atributos para dentro do modelo.

## [0.13.0](../../compare/v0.12.0...v0.13.0) - 2026-11-22

### Adicionado

- Busca o algoritmo e os hiperparâmetros com o Optuna.

## [0.12.0](../../compare/v0.11.0...v0.12.0) - 2026-11-22

### Adicionado

- Registra o modelo e o promove pela regra de seleção.

## [0.11.0](../../compare/v0.10.0...v0.11.0) - 2026-11-22

### Adicionado

- Registra cada avaliação do pipeline no MLflow.

## [0.10.0](../../compare/v0.9.0...v0.10.0) - 2026-11-20

### Adicionado

- Prepara os dados num comando próprio e monta o pipeline do DVC.

## [0.9.0](../../compare/v0.8.0...v0.9.0) - 2026-11-18

### Adicionado

- Sobrescreve o experimento pela linha de comando e registra a configuração usada.

## [0.8.0](../../compare/v0.7.0...v0.8.0) - 2026-11-18

### Adicionado

- Treina o modelo a partir de um arquivo de experimento.

## [0.7.0](../../compare/v0.6.2...v0.7.0) - 2026-11-16

### Adicionado

- Mostra a versão instalada com a opção --version.

## [0.6.2] - 2026-11-02

### Corrigido

- A validação dos dados tratados aceita a quantidade inteira, quando nenhuma quantidade passa do limite; antes, um lote assim interrompia o pipeline.

### Adicionado

- Testes de unidade de todas as regras da validação, da configuração, dos registros e dos eventos registrados pela validação e pela limpeza.
- Teste de integração, a medição da cobertura, com um limite mínimo, e os marcadores `integration` e `slow`.
- Receita `test-fast`, que roda só os testes rápidos.

## [0.6.1] - 2026-11-02

### Corrigido

- Um nome vazio ou só com espaços deixa de contar como nome no atributo `tem_nome`.

### Adicionado

- Testes de unidade da limpeza e uma fábrica de anúncios para os testes.
- Testes de unidade dos atributos derivados e testes baseados em propriedades, com o Hypothesis.

## [0.6.0] - 2026-10-26

### Adicionado

- Validação dos anúncios com o Pandera: um schema para os dados brutos e outro para os tratados.
- Quarentena das linhas inválidas em `data/quarantine/listings.csv`, com o motivo; o comando falha se a quarentena passar de 5% dos anúncios ou se faltar uma coluna.
- Constantes de domínio em `data/domain.py`, a fonte única para os schemas e a limpeza.
- Caminho da quarentena na configuração e registro de decisão sobre a validação.

## [0.5.0] - 2026-10-26

### Adicionado

- Registros estruturados com o structlog: eventos com nível, hora, comando e identificador da execução, legíveis no terminal ou em JSON, conforme a configuração.
- Grupo `logging` na configuração, com o nível mínimo e o formato dos registros.
- Registro de decisão sobre os registros.

### Modificado

- As mensagens sobre a execução saem dos comandos e viram eventos na saída de erro; as métricas da avaliação continuam na saída padrão.

## [0.4.0] - 2026-10-23

### Adicionado

- Configuração em camadas com o Pydantic Settings: `configs/base.yaml`, `.env` e variáveis de ambiente com o prefixo `PET_ADOPTION_`, validadas ao serem lidas.
- `.env.example`, com as variáveis disponíveis, inclusive a chave de acesso da API, um segredo protegido com `SecretStr`.
- Registro de decisão sobre a configuração.

### Modificado

- A linha de comando e o notebook passam a ler os caminhos da configuração; as opções `--data-path` e `--model-path` continuam disponíveis.

## [0.3.0] - 2026-10-21

### Adicionado

- Linha de comando `pet-adoption`, com os comandos `train`, `evaluate` e `predict`.
- Receitas para os comandos do dia a dia no `justfile`.
- Templates de pull request e de issue.
- Fluxo de trabalho com branches e pull requests no guia de contribuição.
- Hooks de pré-commit, gerenciados pelo pre-commit: verificações gerais de arquivos, limpeza dos notebooks com o nbstripout, detecção de segredos com o gitleaks e validação da mensagem de commit com o commitizen.

### Modificado

- O notebook passa a ser versionado sem as saídas e os metadados de execução.
- O notebook de prova de conceito passa a usar as funções do pacote.

## [0.2.0] - 2026-10-14

### Adicionado

- Dependências declaradas no `pyproject.toml`, com as de desenvolvimento no grupo `dev`, e travadas no `uv.lock`.
- Versão do Python do ambiente de desenvolvimento fixada em `.python-version`.
- Registro de decisão sobre o uso do uv.

### Modificado

- Instruções de instalação no README: o ambiente passa a ser criado com o uv.

### Removido

- `requirements.txt`, substituído pelo `pyproject.toml` e pelo `uv.lock`.

## [0.1.0] - 2026-10-14

### Adicionado

- Estrutura do repositório em *src-layout*, com o pacote `pet_adoption` e os subpacotes `data`, `features`, `models` e `serving`.
- Metadados do projeto no `pyproject.toml`, com o pacote instalável e a versão disponível em `pet_adoption.__version__`.
- README, licença MIT, guia de contribuição e este registro de mudanças.
- Registros de decisões de arquitetura em `docs/adr/`.

[0.6.2]: ../../compare/v0.6.1...v0.6.2
[0.6.1]: ../../compare/v0.6.0...v0.6.1
[0.6.0]: ../../compare/v0.5.0...v0.6.0
[0.5.0]: ../../compare/v0.4.0...v0.5.0
[0.4.0]: ../../compare/v0.3.0...v0.4.0
[0.3.0]: ../../compare/v0.2.0...v0.3.0
[0.2.0]: ../../compare/v0.1.0...v0.2.0
[0.1.0]: ../../releases/tag/v0.1.0
