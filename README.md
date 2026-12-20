# pet-adoption

Estima, no momento em que um anúncio de adoção é publicado, a probabilidade de o pet ser adotado em até 30 dias.

O projeto parte de um notebook de prova de conceito (`notebooks/pet_adoption_poc.ipynb`) e está sendo transformado num pacote Python pronto para produção.

## Instalação

Requer o [uv](https://docs.astral.sh/uv/). Clone este repositório e, na pasta dele, crie o ambiente:

```bash
uv sync --all-extras
```

O uv instala a versão do Python indicada em `.python-version`, cria o ambiente virtual na pasta `.venv` e instala o projeto e as dependências, nas versões travadas no `uv.lock`, com os grupos do desenvolvimento (`dev`) e do Gerador de Anúncios (`ui`). A opção `--all-extras` instala também as funcionalidades opcionais do pacote, como a API de predição (o extra `serving`) e o monitoramento do modelo (o extra `monitoring`).

Em seguida, baixe os dados, que ficam fora do Git (seção "Dados"):

```bash
uv run dvc pull
```

## Execução

O pipeline registra cada avaliação no servidor do MLflow: suba o ambiente local, com o servidor, pelo Docker Compose (seção "Ambiente local com o Docker Compose"):

```bash
uv run just up
```

Em seguida, prepare os dados, treine e avalie o modelo pelo pipeline do DVC, promova-o (seção "Rastreamento") e calcule as probabilidades de adoção rápida dos anúncios de um CSV com o modelo em produção:

```bash
uv run just train
uv run just promote
uv run pet-adoption predict data/raw/pets_adoption_br.csv artifacts/predictions.csv
```

O pipeline, em `dvc.yaml`, tem 3 etapas, cada uma com um comando do pacote: `prepare`, que valida os anúncios brutos e grava os válidos, com o alvo, em `data/prepared/listings.csv`, e a quarentena; `train`, que treina o experimento de `configs/experiments/logistic_regression.yaml` com esses anúncios e grava o modelo em `artifacts/model.skops`; e `evaluate`, que avalia o modelo no conjunto de teste e registra a avaliação no MLflow. A receita `train` roda o `dvc repro`, que só roda de novo a etapa cujos dados, código ou experimento mudaram, e registra no `dvc.lock` a versão de cada um, o que liga o modelo aos dados que o treinaram. Depois de rodar o pipeline, envie os dados e o modelo ao remoto com `uv run dvc push`.

O modelo recebe o anúncio bruto, só com os campos que existem na publicação: a limpeza (os valores inválidos, o porte normalizado) e os atributos derivados do nome e da descrição são o primeiro passo dele, e por isso o treino e a predição aplicam as mesmas regras. Ele é gravado com o [skops](https://skops.readthedocs.io/), que só lê os tipos da lista de confiáveis do projeto, em `src/pet_adoption/models/persist.py`.

O comando `predict` usa o modelo em produção, o `@champion` do registro do MLflow, e nunca um arquivo local: o arquivo do modelo é baixado, o hash dele é conferido com o gravado na versão, e só então ele é lido. O mesmo carregamento está disponível para outros programas Python, pela interface do pacote:

```python
from pet_adoption import load_inference_model

model = load_inference_model("http://127.0.0.1:5000", "pet-adoption")
probabilities = model.predict_proba(listings)  # um DataFrame de anúncios brutos
```

Cada comando mostra as suas opções com `--help`, e `uv run pet-adoption --version` mostra a versão instalada. Os comandos do dia a dia também estão no `justfile`: `uv run just --list` lista todas as receitas.

O notebook de prova de conceito, em `notebooks/pet_adoption_poc.ipynb`, usa as funções do pacote: abra-o no VS Code, selecione o ambiente `.venv` como kernel e execute todas as células.

## API

A API serve o modelo em produção, o `@champion` do registro, por HTTP, com o [FastAPI](https://fastapi.tiangolo.com/). Ela é uma funcionalidade opcional do pacote, o extra `serving`, e sobe com o ambiente local (`uv run just up`), num container; fora dele, com o servidor do MLflow ligado, o comando é `uv run pet-adoption serve`.

A documentação interativa fica em http://127.0.0.1:8000/docs. A rota `POST /v1/predict` recebe um anúncio e devolve a probabilidade de adoção em até 30 dias e a predição (`prediction`, verdadeira quando a probabilidade chega ao limiar `serving.threshold` de `configs/base.yaml`), com a versão do modelo e a do pacote que responderam:

```bash
curl -X POST http://127.0.0.1:8000/v1/predict \
  -H "Content-Type: application/json" \
  -d '{"tipo": "Cachorro", "raca": "Vira-lata", "cor": "Caramelo", "porte": "Medio",
       "sexo": "Macho", "idade_meses": 4, "quantidade": 1}'
```

A rota `POST /v1/predict/batch` recebe um lote de até 100 anúncios, no campo `listings`, e devolve as probabilidades e as predições, na ordem deles. A predição de um anúncio publicado leva o identificador dele, o `id_pet`: no parâmetro da consulta, em `/v1/predict?id_pet=P23000`, e, no lote, no campo `id_pets`, um por anúncio, na mesma ordem; com ele, a API registra a predição para o monitoramento (seção "Monitoramento do modelo"). Sem ele, como nas simulações do Gerador de Anúncios, a predição não é registrada. O anúncio é validado antes do modelo, com as categorias e os limites do domínio, em `src/pet_adoption/serving/schemas.py`: um valor fora deles, ou um campo que o contrato não conhece, é recusado com o código 422, que diz o campo e o motivo. O modelo é carregado uma vez, quando a API sobe: sem o `@champion`, ela não sobe. A opção `--reload` (`uv run pet-adoption serve --reload`) reinicia a API quando o código muda, no desenvolvimento.

As sondas de saúde ficam fora da versão do contrato e da documentação: `GET /health/live` responde enquanto o processo atende, e `GET /health/ready`, quando o modelo está carregado, com a versão dele, ou com o código 503, quando não está. Cada requisição recebe um identificador, devolvido no cabeçalho `X-Request-ID` da resposta e presente em todos os registros dela, com uma linha por requisição (o método, o caminho, o código e a duração); quem chama pode mandar o próprio identificador no mesmo cabeçalho, com até 64 letras, números e hífens. Um erro inesperado é registrado com o identificador e respondido com o código 500, sem os detalhes internos.

## Gerador de Anúncios

O Gerador de Anúncios é uma página web, feita com o [Streamlit](https://streamlit.io/), para quem anuncia um pet para adoção: preenche os dados do anúncio e recebe o anúncio pronto para publicar, a chance de adoção em até 30 dias e uma orientação. A página só fala com a API, por HTTP: fica em `app/`, fora do pacote, com o grupo de dependências `ui`, sem as bibliotecas do modelo. Ela precisa da API no ar, e a API, do servidor do MLflow: os 3 sobem juntos com o `uv run just up` (seção "Ambiente local com o Docker Compose").

A página fica em http://127.0.0.1:8501. O formulário é montado com o contrato da API (as categorias e os limites, da documentação `/openapi.json`), e a validação é a dela: um anúncio recusado volta ao formulário com o motivo. A descrição que a pessoa escreve segue para a API; o anúncio é gerado pelo modelo de texto `configs/listing_template.j2`, com os dados e a descrição. A partir do limiar da configuração (0,5), a página diz "Está ótimo!"; abaixo dele, "Pode melhorar!", com as sugestões de melhoria. Cada envio leva um identificador, no cabeçalho `X-Request-ID`, que aparece na página e nos registros da interface e da API.

As sugestões só mexem no que quem anuncia controla: o nome, a taxa e as informações de saúde (a vacinação, a vermifugação e a castração). Para cada um em que o anúncio pode melhorar, a página cria uma variação dele, com essa mudança só: o nome ausente ganha um nome, a taxa cai pela metade, a saúde não informada ou "Não" passa a "Sim". O original e as variações vão à API num lote só, pela rota `/v1/predict/batch`, e cada sugestão mostra o ganho estimado na chance de adoção, em pontos percentuais, da maior para a menor, só as de pelo menos 1 ponto. O ganho é uma estimativa do modelo, e não uma garantia. A descrição fica de fora das sugestões.

O cliente da API é criado uma vez e reaproveitado, e as respostas da API (o contrato e as predições) ficam em cache por 10 minutos: o mesmo anúncio, enviado de novo, não chama a API, e um modelo novo promovido a `@champion` só aparece na página depois do prazo (ou do "Clear cache", no menu da página).

A configuração da página fica em `configs/listing_generator.yaml`: a URL da API, o tempo limite das chamadas, o modelo de texto, o limiar, o prazo do cache, as sugestões (os atributos, o nome de exemplo, a fração da taxa e o ganho mínimo) e os registros. Como a do pacote, ela pode ser sobrescrita pelo `.env` ou por variáveis de ambiente, com o prefixo `LISTING_GENERATOR_`, como `LISTING_GENERATOR_API_URL`. A do servidor do Streamlit fica em `.streamlit/config.toml`: a página só atende nesta máquina, sem abrir o navegador e sem o envio de dados de uso.

## Imagens de container

A API tem uma imagem de container, construída pelo [Docker](https://docs.docker.com/) a partir do `docker/api.Dockerfile`, na raiz do repositório:

```bash
docker build -f docker/api.Dockerfile -t pet-adoption-api .
```

A imagem tem o Python, o projeto com o extra `serving` e o `configs/`, sem os grupos de dependências, sem o uv e sem o `.env`; o processo roda com um usuário sem privilégios. A configuração vem do `configs/base.yaml`, e as variáveis de ambiente a sobrescrevem, como fora do container. Com o servidor do MLflow ligado na máquina, o container usa a rede dela:

```bash
docker run --rm --network host pet-adoption-api
```

A API fica em http://127.0.0.1:8000. O `docker ps` mostra o estado de saúde do container, pela sonda `/health/ready`: `healthy` quando o modelo está carregado.

O Gerador de Anúncios tem a imagem dele, a partir do `docker/ui.Dockerfile`, só com o grupo `ui`, sem o projeto e sem as bibliotecas do modelo:

```bash
docker build -f docker/ui.Dockerfile -t pet-adoption-ui .
```

No container, a página atende na rede dele, pela variável `STREAMLIT_SERVER_ADDRESS`, e não só no `127.0.0.1`, como fixa o `.streamlit/config.toml`. A integração contínua constrói as 2 imagens a cada pull request, confere que cada uma roda e as varre, com o sistema da imagem base e os pacotes instalados. As decisões estão no [ADR 0017](docs/adr/0017-container-images.md).

## Ambiente local com o Docker Compose

O servidor do MLflow, a API e o Gerador de Anúncios sobem juntos, cada um num container, pelo [Docker Compose](https://docs.docker.com/compose/), descritos no `compose.yaml`. Copie o `.env.example` para `.env` (seção "Configuração"): a variável `COMPOSE_PROFILES` diz os perfis que sobem, `app` (a API, o banco das predições e o Gerador de Anúncios), `mlops` (o servidor do MLflow), `orch` (o servidor do Prefect, seção "Orquestração") e `obs` (o Prometheus e o Grafana, seção "Observabilidade"). Depois:

```bash
uv run just up
```

A receita constrói as imagens, sobe os containers e espera cada um ficar saudável, na ordem: o servidor do MLflow e o banco das predições, a API, que carrega o modelo e cria a tabela das predições, e o Gerador de Anúncios, que monta o formulário com o contrato da API. As páginas ficam em http://127.0.0.1:5000 (o MLflow), http://127.0.0.1:8000/docs (a API) e http://127.0.0.1:8501 (o Gerador de Anúncios), só nesta máquina. Na rede do Compose, cada serviço encontra o outro pelo nome: a API chama `http://mlflow:5000`, e a página, `http://api:8000`. O servidor do MLflow usa o registro da raiz do repositório, o `mlflow.db` e o `mlartifacts/`; o treino, a promoção e os testes continuam nesta máquina, com o uv, e chegam a ele em `127.0.0.1:5000`.

Num registro vazio, como o de um clone novo, a API não sobe sem o `@champion`, e o `uv run just up` para nela, com o servidor do MLflow no ar: treine e promova o modelo (`uv run just train` e `uv run just promote`) e suba de novo, com `uv run just down` e `uv run just up`.

O `docker compose ps` mostra os containers e a saúde de cada um; `uv run just logs` acompanha os registros de todos, e `uv run just logs api`, os de um serviço; `uv run just down` para e remove os containers. O Docker guarda os registros de cada container com limite de tamanho (o bloco `x-logging` do `compose.yaml`).

As variáveis de cada container ficam no `compose.yaml`, como os endereços da rede do Compose, e valem sobre o `.env`, que os containers também recebem. O `compose.override.yaml`, lido junto do `compose.yaml`, é o do desenvolvimento: o código desta máquina (`src/` e `app/`) fica montado nos containers, e a API e a página recarregam quando ele muda, sem construir as imagens de novo. Para subir só a base, como em outro ambiente, use `docker compose -f compose.yaml up`. As decisões estão no [ADR 0018](docs/adr/0018-local-environment-with-compose.md).

## Orquestração

O fluxo de treino, em `pipelines/flows.py`, roda o pipeline inteiro pelo [Prefect](https://docs.prefect.io/): a ingestão dos lotes da zona de chegada, o `dvc repro` até o treino, a avaliação, os testes do modelo e a promoção, cada passo numa tarefa que roda o comando do projeto e leva a saída dele aos registros da tarefa. As tarefas que falam com a rede tentam de novo, com esperas que dobram; depois de uma falha, a execução seguinte só roda as etapas que faltam, pelo cache do DVC. Com o servidor do Prefect (o perfil `orch`) e o do MLflow ligados:

```bash
uv run just pipeline
uv run just pipeline data/incoming/batch_23000.csv  # só um lote
```

A interface do Prefect, em http://127.0.0.1:4200, mostra cada execução, com o estado, os registros de cada tarefa e o resumo (a aba *Artifacts*): os anúncios novos, a quarentena e a promoção. O cliente encontra o servidor pela variável `PREFECT_API_URL` do `.env`. Os fluxos ficam fora do pacote, e o Prefect, no grupo de dependências `orch`. As decisões estão no [ADR 0021](docs/adr/0021-pipeline-orchestration.md).

O fluxo de monitoramento, no mesmo arquivo, roda o comando `monitor` (veja [Monitoramento do modelo](#monitoramento-do-modelo)), resume o resultado na aba *Artifacts* e, quando a evidência pede o retreino, emite o evento `pet-adoption.retrain.requested`, que dispara o treino na produção. Com o servidor do Prefect, o do MLflow e o banco das predições ligados:

```bash
uv run just monitor
uv run just monitor data/incoming/batch_23000.csv  # com os rótulos do lote
```

## Produção

A produção fica no [Google Cloud](https://cloud.google.com/), na região `southamerica-east1` (São Paulo), e é declarada no [Terraform](https://developer.hashicorp.com/terraform), em `infra/terraform/`: os módulos, em `modules/`, e a produção, em `environments/production/`. São as APIs do projeto, a entrada do GitHub Actions sem chave (a federação de identidade), o repositório das imagens no Artifact Registry, com um espelho do registro do GitHub de onde vem a imagem do MLflow, uma conta de serviço para cada serviço, a rede privada, o banco do MLflow no Cloud SQL, só com um endereço nessa rede, sem endereço na internet, e com as cópias de segurança diárias, os segredos, o bucket dos artefatos, o servidor do MLflow no Cloud Run, o orquestrador (o bucket dos dados, o banco, o servidor e o *worker* do Prefect), os serviços da API e do Gerador de Anúncios, públicos, com uma imagem de exemplo até o primeiro deploy, e a observabilidade, numa VM da rede privada (veja "Observabilidade", abaixo). Precisa de um projeto com o faturamento ativo, da CLI `gcloud` autenticada na sua conta, também para o Terraform (`gcloud auth application-default login`), e do Terraform 1.16.5.

O estado do Terraform, que liga o código aos recursos da nuvem, fica num bucket do projeto, com o bloqueio: 2 execuções não o alteram ao mesmo tempo. O bucket é criado uma vez, antes de tudo, com o versionamento ligado, para recuperar um estado estragado:

```bash
gcloud storage buckets create gs://<seu-projeto>-tfstate --location=southamerica-east1 --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://<seu-projeto>-tfstate --versioning
```

Copie o `infra/terraform/environments/production/terraform.tfvars.example` para `terraform.tfvars`, na mesma pasta, fora do Git, com o seu projeto e o seu repositório. Da raiz do repositório:

```bash
uv run just tf-init <seu-projeto>-tfstate   # os provedores e o estado
uv run just tf-plan                         # o que vai mudar na nuvem
uv run just tf-apply                        # o plano de novo, com a confirmação
PROJECT_ID=<seu-projeto> GITHUB_REPOSITORY=<seu-usuario>/pet-adoption bash infra/configure.sh
```

O primeiro `apply`, num projeto novo, leva uns 15 minutos, a maior parte no Cloud SQL, e termina com os endereços e com os comandos que criam, com a CLI `gh`, as variáveis do repositório que o GitHub Actions usa para implantar (a saída `github_variables`). As senhas são geradas pelo Terraform e gravadas nos segredos sem passar pelo plano nem pelo estado; para trocar uma, suba o número da versão dela no código. O `infra/configure.sh` configura o que fica fora do Terraform, que cuida só da infraestrutura: os usuários do MLflow, com as senhas dos segredos, os tokens do GitHub e o *work pool* do Prefect (veja "O orquestrador na nuvem", abaixo). Ele pode rodar de novo, e roda depois de cada `apply` que troca uma senha. Os testes do código do Terraform rodam sem a nuvem: `uv run just tf-test`. O Cloud SQL fica sempre ligado, porque desligado custa quase o mesmo; o servidor e o *worker* do Prefect também (veja abaixo); os outros serviços do Cloud Run escalam a zero. As decisões estão no [ADR 0023](docs/adr/0023-infrastructure-as-code.md).

Depois do primeiro `apply`, na sua máquina, a infraestrutura muda só por pull request, pelo workflow Terraform (`.github/workflows/terraform.yml`). Em cada pull request que muda `infra/terraform/`, o job Plano confere a formatação, a validade e os testes do código e mostra o que ele muda na nuvem: o resumo num comentário do pull request, atualizado a cada push, e o plano inteiro no resumo da execução. Como o repositório é público, o plano mostra os nomes dos recursos e o ID do projeto, nenhum segredo. O plano cobre os 2 ambientes, o staging e a produção (veja "O staging", abaixo). Depois da integração, o Plano roda de novo na `main`; o job Apply do staging aplica o plano dele, sem aprovação, e o job Apply da produção espera a aprovação de quem revisa o ambiente `infrastructure` (*Settings > Environments*, só para a `main`) e aplica exatamente aquele plano. Um ambiente sem mudança não é aplicado. Cada execução entra no Google Cloud com o acesso que o workflow, a branch e o ambiente dela pedem, e nenhum outro: o plano, com uma conta que só lê (sem os valores dos segredos e sem gravar no estado); o `apply` da produção, com uma conta que administra cada serviço, sem o papel de dono, só no job Apply aprovado; o do staging, com uma conta só dele, que não alcança a produção, só no job Apply do staging, no ambiente `staging` (sem revisores, só para a `main`); o deploy, só o workflow Deploy, nas tags de versão e no botão. Um workflow de outra branch, ou outro workflow, não recebe acesso nenhum. As variáveis das contas, `GCP_TERRAFORM_PLAN_ACCOUNT`, `GCP_TERRAFORM_APPLY_ACCOUNT` e `GCP_TERRAFORM_STAGING_APPLY_ACCOUNT`, estão na saída `github_variables`.

### O staging

Cada versão passa por um ambiente de homologação, o staging, antes da produção: a API e o Gerador de Anúncios num projeto do Google Cloud só deles, em `infra/terraform/environments/staging/`. O staging usa as imagens e o modelo da produção (o registro de imagens e o do MLflow são os dela, e a produção concede as leituras) e não tem banco, MLflow nem orquestrador próprios; os 2 serviços escalam a zero, e o staging parado custa quase nada. Ele precisa de um segundo projeto, com o faturamento ativo, e do bucket do estado dele, criado como o da produção. A opção `--billing-project` conta a criação do projeto na cota do seu projeto da produção, e não na de um projeto do Google que o `gcloud` usa por padrão, dividida entre todas as pessoas que usam o `gcloud`, e que às vezes se esgota:

```bash
gcloud projects create <seu-projeto-do-staging> --billing-project=<seu-projeto>
gcloud billing projects link <seu-projeto-do-staging> --billing-account=<sua-conta-de-faturamento>
gcloud storage buckets create gs://<seu-projeto-do-staging>-tfstate --project=<seu-projeto-do-staging> --location=southamerica-east1 --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://<seu-projeto-do-staging>-tfstate --versioning
```

O primeiro `apply` do staging é na sua máquina, entre 2 da produção: a produção cria a conta do `apply` do staging; o staging cria os serviços e dá às contas do Terraform os papéis no projeto dele; a produção, com o `staging_project_id` no `terraform.tfvars` dela, concede ao staging as leituras do registro de imagens e da senha da API:

```bash
uv run just tf-apply                                      # a produção, sem o staging_project_id
uv run just tf-init <seu-projeto-do-staging>-tfstate staging
uv run just tf-apply staging                              # o staging, com o terraform.tfvars dele
uv run just tf-apply                                      # a produção, com o staging_project_id
```

No GitHub, o ambiente `staging` (*Settings > Environments*, sem revisores, só para a `main`) e as variáveis `GCP_STAGING_PROJECT_ID` e `GCP_TERRAFORM_STAGING_APPLY_ACCOUNT`, da saída `github_variables` da produção. Daí em diante, o staging muda pelo workflow Terraform, como a produção.

O servidor do MLflow na nuvem pede usuário e senha, na interface e na API. Abra o endereço dele no navegador e entre com o usuário `admin` e a senha que o Terraform gravou no Secret Manager:

```bash
gcloud secrets versions access latest --secret=mlflow-admin-password
```

Para que o treino e a promoção desta máquina usem o registro da nuvem, defina o endereço do servidor e as 2 variáveis que o cliente do MLflow lê, no terminal em que vai rodar os comandos:

```bash
export PET_ADOPTION_MLFLOW__TRACKING_URI="$(gcloud run services describe pet-adoption-mlflow --region=southamerica-east1 --format='value(status.url)')"
export MLFLOW_TRACKING_USERNAME=admin
export MLFLOW_TRACKING_PASSWORD="$(gcloud secrets versions access latest --secret=mlflow-admin-password)"
```

Num registro vazio, o primeiro `@champion` vem do modelo desta máquina: `uv run dvc repro --force --single-item evaluate`, que registra o modelo treinado como `@challenger`, e `uv run just promote`.

Cada versão lançada vai para a produção por um canário: a tag `vX.Y.Z`, que o Release empurra, dispara o workflow Deploy (`.github/workflows/deploy.yml`), com 4 jobs:

1. **Homologação:** publica as imagens da API, do Gerador de Anúncios e dos treinos no Artifact Registry, com a versão, implanta a API e o Gerador de Anúncios no staging, com as mesmas imagens, e roda o teste de fumaça na API do staging; se ele falha, nada chega à produção.
2. **Canário:** sobe a revisão nova da API na produção sem tráfego, com a etiqueta da versão (`v0-21-0`, por exemplo) e um endereço só dela. O teste de fumaça (`scripts/smoke_test.sh`) confere a revisão por esse endereço: a API pronta, uma predição e a versão que responde. Se ele falha, a revisão perde a etiqueta, e o tráfego fica onde estava (o rollback automático); se passa, a revisão recebe 10% do tráfego.
3. **Produção:** espera a aprovação de quem revisa o ambiente `production` (*Settings > Environments*), que aceita as tags de versão e a `main`, de onde roda o botão; aprovado, passa todo o tráfego à revisão nova, implanta o Gerador de Anúncios e aplica a implantação do fluxo de treino, com a imagem dos treinos da versão.
4. **Retira o canário:** se a produção é recusada, vence (a aprovação espera até 30 dias) ou falha, devolve todo o tráfego à revisão que o tinha antes do deploy, e a revisão nova perde a etiqueta.

Um deploy roda de cada vez. Para implantar de novo uma versão já lançada, use o botão *Run workflow* do workflow Deploy, na aba *Actions*, com a tag: as imagens da versão, construídas uma vez só, são reaproveitadas. O workflow entra no Google Cloud sem chave, pela federação de identidade, e lê o projeto das variáveis do repositório que o `apply` mostra no fim: `GCP_PROJECT_ID`, `GCP_REGION` e `GCP_WORKLOAD_IDENTITY_PROVIDER`. O histórico dos deploys fica no ambiente `production`, na página inicial do repositório.

Diante de um defeito em produção, primeiro o rollback, à mão, devolvendo o tráfego a uma revisão anterior, sem construir nada; depois, a correção, pelo fluxo de sempre (veja o [CONTRIBUTING.md](CONTRIBUTING.md)):

```bash
gcloud run revisions list --region=southamerica-east1 --service=pet-adoption-api
gcloud run services update-traffic --region=southamerica-east1 --to-revisions=<revisão>=100 pet-adoption-api
```

Na nuvem, a API carrega o `@champion` do servidor do MLflow com o usuário `pet-adoption-api`, só de leitura, e a senha dele, que o Cloud Run lê do Secret Manager (as variáveis `MLFLOW_TRACKING_USERNAME` e `MLFLOW_TRACKING_PASSWORD`), e os registros saem em JSON, uma linha por evento, com a gravidade no campo `severity`, que o Cloud Logging lê. Os serviços escalam a zero: a primeira visita depois de um tempo sem uso espera a API e o servidor do MLflow subirem, em até um minuto, e o Gerador de Anúncios espera até 90 segundos (`LISTING_GENERATOR_TIMEOUT`). Os endereços da API e do Gerador de Anúncios aparecem no fim de cada deploy e no console do Cloud Run.

### O orquestrador na nuvem

O treino de produção roda no Prefect da nuvem, declarado no Terraform com o resto da produção: o bucket dos dados, com o remoto do DVC (`dvc/`) e a zona de chegada dos lotes (`incoming/`); o banco do Prefect, no mesmo Cloud SQL do MLflow; os segredos; as contas de serviço; o servidor do Prefect, com usuário e senha; e o *worker*, que cria um Cloud Run Job para cada execução. O `infra/configure.sh` cria o usuário `pet-adoption-training` no MLflow, que registra e promove os modelos, e o *work pool*, que diz como cada fluxo roda. A imagem dos treinos (`docker/pipeline.Dockerfile`) traz as dependências que os fluxos usam, travadas no `uv.lock` da versão, mas não o código: os extras, o grupo `orch` e o grupo `pipeline` (o DVC e os testes do modelo, que o grupo `dev` inclui), sem as ferramentas de desenvolvimento. Cada execução clona o repositório e instala só o projeto no ambiente da imagem. No Cloud Run, o que um Job escreve ocupa a memória dele, e as camadas da imagem, não: instaladas a cada execução, as dependências e o cache do uv passariam de 2 GB, dos 4 GiB do Job. A imagem é publicada pelo workflow Deploy a cada versão, que aplica a implantação do fluxo com ela. O fluxo precisa de um token *fine-grained* do GitHub, só deste repositório, com a permissão de escrita no conteúdo e nos pull requests, para clonar o repositório e abrir o pull request dos dados: o Terraform cria o segredo `github-token` vazio, para o token não passar pelo estado, e a primeira execução do `infra/configure.sh` grava o valor, da raiz do repositório:

```bash
read -rs GITHUB_TOKEN && export GITHUB_TOKEN
PROJECT_ID=<seu-projeto> GITHUB_REPOSITORY=<seu-usuario>/pet-adoption bash infra/configure.sh
```

O token do GitHub tem validade. Antes do vencimento, crie um novo, com as mesmas permissões, e acrescente-o ao segredo `github-token` como uma versão nova: o Job de cada treino lê a mais recente, e nenhum script muda. Depois, desative a versão anterior do segredo e apague o token antigo no GitHub:

```bash
read -rs GITHUB_TOKEN && printf '%s' "$GITHUB_TOKEN" | gcloud secrets versions add github-token --data-file=-
gcloud secrets versions disable <a-versão-anterior> --secret=github-token
```

O servidor e o *worker* ficam sempre ligados, porque o agendador e os gatilhos rodam neles, e não a cada requisição: são o maior custo da produção.

A interface do Prefect pede o usuário `admin` e a senha do segredo `prefect-auth-string` (`gcloud secrets versions access latest --secret=prefect-auth-string`, a parte depois de `admin:`). Para que o DVC desta máquina use o bucket como remoto, sem mudar o `.dvc/config` versionado, e encontre as credenciais da sua conta:

```bash
uv run dvc remote add --local --default cloud gs://<seu-projeto>-data/dvc
gcloud auth application-default login
gcloud auth application-default set-quota-project <seu-projeto>
```

Com o remoto no bucket, envie a ele, uma vez, os dados e o cache das etapas desta máquina, de onde o primeiro treino da nuvem começa:

```bash
uv run dvc push --run-cache
```

As implantações dos fluxos, no `prefect.yaml`, dizem como e quando eles rodam: em Cloud Run Jobs, pelo *work pool* `pet-adoption`. O monitoramento roda toda segunda às 6h de São Paulo, só com o *drift*, e a cada lote que chega, pelo evento `pet-adoption.batch.arrived`, com os rótulos do lote; o treino roda só quando o monitoramento pede, pelo evento `pet-adoption.retrain.requested`, com tudo o que chegou à zona de chegada. Cada treino traz os dados do bucket, treina, avalia, testa e promove o modelo (o `dvc repro --pull` busca no bucket as saídas de uma etapa que já rodou com as mesmas entradas, pelo cache das etapas), leva os dados e o cache de volta ao bucket e, se havia anúncios novos, abre o pull request dos dados e pede a integração automática (veja o [CONTRIBUTING.md](CONTRIBUTING.md#fluxo-de-trabalho)). Cada implantação roda uma execução de cada vez: um pedido de retreino durante um treino espera a vez dele. O workflow Deploy aplica as implantações a cada versão, com a imagem dos treinos dela. Para usar o Prefect da nuvem desta máquina (a interface, os comandos e o gerador de lotes), aponte o cliente para o servidor, no terminal em que vai rodar os comandos; para aplicar a implantação à mão, informe a imagem dos treinos, com a etiqueta de uma versão publicada:

```bash
export PREFECT_API_URL="$(gcloud run services describe pet-adoption-prefect --region=southamerica-east1 --format='value(status.url)')/api"
export PREFECT_API_AUTH_STRING="$(gcloud secrets versions access latest --secret=prefect-auth-string)"
uv run just deploy-flow southamerica-east1-docker.pkg.dev/<seu-projeto>/pet-adoption/pipeline:<a-versão>
```

No mesmo terminal, um lote gravado na zona de chegada da nuvem dispara o monitoramento, que dispara o treino se a evidência pedir:

```bash
uv run scripts/generate_batch.py --seed 7 --first-id 23000 --n 500 --output gs://<seu-projeto>-data/incoming/batch_23000.csv
```

Com o orquestrador fora do ar, o evento se perde, sem erro no gerador: o lote fica na zona de chegada até o próximo treino, e os rótulos dele ficam fora do monitoramento, que roda toda semana só com o *drift*.

A integração automática precisa estar ligada no repositório, uma vez, e a `main` exige a integração contínua, pelo *ruleset*:

```bash
gh repo edit --enable-auto-merge
```

O treino deixou de ter agenda, mas o `prefect deploy` só muda as agendas de uma implantação quando o `prefect.yaml` declara alguma: a agenda semanal que o treino tinha fica no servidor. Depois do deploy desta versão, apague-a uma vez, no terminal apontado para o Prefect da nuvem:

```bash
uv run prefect deployment schedule clear train-pipeline/production -y
```

As decisões estão no [ADR 0022](docs/adr/0022-orchestration-in-production.md) e, o disparo pelo monitoramento e a integração automática, no [ADR 0025](docs/adr/0025-model-monitoring.md).

## Observabilidade

A API mede o que atende e o que o modelo prevê, pelo [OpenTelemetry](https://opentelemetry.io/), e envia as métricas ao [Prometheus](https://prometheus.io/), que as guarda. As métricas das requisições vêm da telemetria nativa do FastAPI: a duração (`http_server_request_duration_seconds`, um histograma, com a rota, o método e o código da resposta, que dá também o volume e os erros) e as requisições em andamento (`http_server_active_requests`); as sondas de saúde ficam de fora. As de domínio vêm de `src/pet_adoption/serving/metrics.py`: a probabilidade prevista (`pet_adoption_prediction_probability`, um histograma com faixas de 0,1) e as predições por decisão (`pet_adoption_predictions_total`, com o rótulo `adopted`), as 2 com a versão do modelo; num lote, cada anúncio conta. A saturação, o quanto a API usa do que tem, vem das métricas do processo, pelo instrumentador oficial do OpenTelemetry (`opentelemetry-instrumentation-system-metrics`): a memória residente (`process_memory_usage_bytes`) e o tempo de CPU (`process_cpu_time_seconds_total`, com o rótulo `type`, `user` ou `system`). As da máquina ficam de fora: no Cloud Run, a máquina é da plataforma, e não da API.

O endereço do receptor fica no grupo `telemetry` da configuração, vazio no `configs/base.yaml`: sem ele, a API não mede nem envia nada, como nos testes e no `uv run pet-adoption serve`. No ambiente local com o Docker Compose, a API envia ao Prometheus do perfil `obs` a cada 15 segundos (`telemetry.export_interval`); sem o perfil, ela funciona igual e registra um erro a cada envio que falha. Com o ambiente no ar, a interface do Prometheus fica em http://127.0.0.1:9090, e a aba *Query* aceita consultas como a taxa de predições por segundo, no último minuto:

```promql
sum(rate(pet_adoption_predictions_total[1m]))
```

Cada processo da API envia as próprias métricas, com o rótulo `job` (`pet-adoption-api`), o `instance` (um identificador gerado a cada início) e o `service_version` (a versão do pacote): várias instâncias, como as da nuvem, aparecem separadas, e a soma junta todas. O Prometheus roda a imagem do `docker/prometheus.Dockerfile`, a oficial com a configuração do projeto (`monitoring/prometheus/prometheus.yml`) e o receptor OTLP ligado, e guarda as séries no volume `prometheus`, até 1 GB. A integração contínua constrói a imagem, confere a configuração com o `promtool` e a varre.

O [Grafana](https://grafana.com/docs/grafana/latest/), também no perfil `obs`, mostra as métricas num painel e avalia os alertas. Antes de subi-lo pela primeira vez, troque a senha do administrador no `.env` (`GF_SECURITY_ADMIN_PASSWORD`; o usuário é `admin`): ela vale na criação do banco dele, no volume `grafana`. A página fica em http://127.0.0.1:3000, e o painel *API de predição*, na pasta `pet-adoption`, mostra os sinais de ouro da API (o tráfego por rota, a taxa de erros 5xx, o p50, o p95 e o p99 da latência da predição e as requisições em andamento), a saturação (a memória e a CPU de cada instância da API) e o que o modelo prevê (a distribuição das probabilidades e a proporção de adoções previstas, por versão do modelo).

A fonte de dados, o painel e os alertas são provisionados por arquivos, em `monitoring/grafana/`, que a imagem do `docker/grafana.Dockerfile` leva; na interface, eles ficam só para leitura. Para mudar o painel, edite uma cópia na interface (*Edit*, *Save as copy*), exporte o JSON (*Export*, *Export as JSON*) e troque o `monitoring/grafana/dashboards/api.json` por ele, sem o `id`, com o `uid` e o título do original, pelo pull request.

Os alertas avaliam, a cada minuto, os sintomas que quem usa a API sente: mais de 5% das requisições com um erro 5xx e o p95 da latência da predição acima de 0,5 segundo, cada um por 5 minutos seguidos. Sem tráfego, nada dispara. O estado de cada um aparece em *Alerting*, *Alert rules*; o projeto não configura um canal de avisos, que pede uma conta num serviço de mensagens. As decisões estão no [ADR 0024](docs/adr/0024-observability-with-opentelemetry.md).

Os fluxos do Prefect, o treino e o monitoramento, também enviam métricas, ao mesmo receptor, com o `job` `pet-adoption-pipelines` (`pipelines/telemetry.py`). Eles rodam em lote: não há o que ler entre uma execução e outra, e cada execução envia as métricas uma vez, no fim, antes de o processo sair, mesmo com falha: o resultado (`pet_adoption_flow_runs_total`, com o fluxo e o resultado), a duração, o pico da memória (o do fluxo mais o do maior comando que ele rodou) e, com sucesso, o horário do último sucesso (`pet_adoption_flow_last_success_seconds`); o treino envia também a proporção da quarentena e se trocou o `@champion`. A linha *Os fluxos* do painel mostra cada um, e 5 alertas os vigiam: o monitoramento sem sucesso há mais de 8 dias (ele roda toda semana, e parado aponta a queda do *worker*, do Prefect, do MLflow ou do banco), a falha de uma execução, a memória acima de 80% do limite do Job, a quarentena acima de 2% (a preparação já para o treino acima de 5%) e o treino que não troca o `@champion`. Os 2 últimos ficam no lugar do que a revisão do pull request dos dados via. Como a medida chega uma vez, as consultas usam a última medida de uma janela (`last_over_time`), e não o valor do momento, que o Prometheus só mostra por 5 minutos. Na sua máquina, com o perfil `obs` ligado, os fluxos enviam com o endereço do receptor no `.env` (`PET_ADOPTION_TELEMETRY__ENDPOINT=http://127.0.0.1:9090/api/v1/otlp/v1/metrics`); na produção, os Jobs enviam ao Prometheus da VM, pela rede privada, com o endereço que o `infra/configure.sh` grava no *work pool*: rode-o de novo depois de atualizar o projeto.

### A observabilidade na produção

Na produção, o Prometheus e o Grafana rodam numa VM `e2-micro` do Compute Engine, com o Container-Optimized OS, na sub-rede do Cloud Run, sem endereço público (o módulo `infra/terraform/modules/observability`), ao lado do [node_exporter](https://github.com/prometheus/node_exporter), que mede a própria VM (a memória, a CPU e o disco) e que o Prometheus lê pela rede dos containers, sem porta aberta. A API sai para a rede privada só para os endereços internos e envia as métricas ao endereço interno fixo da VM; o firewall só abre o receptor do Prometheus para a sub-rede do Cloud Run. A cada deploy, o job Canário publica as imagens do Prometheus, do Grafana e do node_exporter do commit, grava os endereços delas nos metadados da VM e a reinicia, só quando elas mudam; a VM sobe os 3 containers a cada início, com os dados num volume do disco. O staging não tem observabilidade, e a API dele não envia nada.

O Grafana não fica na internet: quem opera o abre pelo túnel do [IAP](https://cloud.google.com/iap/docs/using-tcp-forwarding), com o papel de quem usa o túnel, que a variável `operators` do Terraform concede: no `terraform.tfvars` e, para o workflow Terraform, na variável `GCP_OPERATORS` do repositório, da saída `github_variables`. A saída `grafana_tunnel` traz o comando, e a senha do administrador fica no Secret Manager:

```bash
gcloud secrets versions access latest --secret=grafana-admin-password
gcloud compute start-iap-tunnel pet-adoption-observability 3000 --local-host-port=localhost:3000 --zone=southamerica-east1-a
```

Com o túnel aberto, o Grafana da produção fica em http://localhost:3000, com o mesmo painel e os mesmos alertas do ambiente local; cada instância da API aparece separada, e as do canário trazem a versão nova no rótulo `service_version`. Só na produção, o painel mostra também a VM, e o alerta do disco dela, acima de 80% por 5 minutos, avisa antes de o Prometheus parar de gravar as séries; no ambiente local, sem o node_exporter, a linha da VM fica vazia, e o Prometheus marca o alvo `node` como fora do ar, sem outro efeito.

## Monitoramento do modelo

O monitoramento compara o que o modelo previu com o que aconteceu. O primeiro passo é o registro das predições: a API grava, antes de responder, cada predição que chega com o `id_pet` (o anúncio como ela o recebeu, a probabilidade, a decisão, a versão do modelo, a do pacote e o momento), na tabela `predicoes` de um banco Postgres. A gravação fica no módulo `src/pet_adoption/monitoring/predictions.py`, pelo [SQLAlchemy](https://docs.sqlalchemy.org/), e a API cria a tabela ao subir, se ela não existe.

O endereço do banco fica no grupo `predictions` da configuração, vazio no `configs/base.yaml`: sem ele, a API não registra nada, como nos testes e no `uv run pet-adoption serve`. O endereço leva a senha, e por isso é um segredo: vem do `.env` ou do ambiente, na variável `PET_ADOPTION_PREDICTIONS__DATABASE_URL`. No ambiente local com o Docker Compose, o banco é o serviço `postgres`, no perfil `app`, com a imagem oficial na versão da produção e os dados no volume `postgres`; antes de subi-lo pela primeira vez, troque a senha no `.env` (`POSTGRES_PASSWORD`; o usuário é `pet_adoption`, e o banco, `predictions`). Para consultar as predições:

```bash
docker compose exec postgres psql --username=pet_adoption --dbname=predictions --command="SELECT id_pet, probabilidade, previsao, previsto_em FROM predicoes ORDER BY id DESC LIMIT 5"
```

A falha na gravação não derruba a predição: a API espera o banco até 2 segundos (`predictions.timeout`), na conexão e na gravação, responde mesmo assim, registra o erro uma vez e conta as predições perdidas na métrica `pet_adoption_predictions_unrecorded_total`.

O segundo passo é a comparação, pelo [Evidently](https://docs.evidentlyai.com/), uma funcionalidade opcional do pacote, o extra `monitoring`. O comando `monitor` compara as predições dos últimos dias, feitas pelo `@champion`, com a referência, os anúncios de treino que o contrato da API aceita, com a probabilidade prevista, que o `evaluate` grava na execução de cada avaliação (`reference.csv`). Ele mede o *drift* de cada coluna do anúncio e o da probabilidade, pela distância entre as distribuições, e, com o lote completo que chegou 30 dias depois, a ROC AUC realizada, comparada com a do teste, e a calibração: a taxa de adoção realizada, comparada com a probabilidade média prevista:

```bash
uv run pet-adoption monitor --labels data/incoming/batch_50000.csv
```

O *drift* decide no geral e em cada segmento (o porte e a espécie); a performance, só no geral: nos segmentos, ela só é medida. A evidência pede o retreino quando a proporção das colunas com *drift* chega ao limiar, quando a ROC AUC realizada cai mais que a perda tolerada, ou quando a taxa realizada se afasta da prevista mais que a diferença tolerada: a ROC AUC só mede a ordem dos anúncios e não vê um *drift* de conceito que muda a proporção das adoções rápidas; abaixo do mínimo de anúncios, as medidas são registradas, e nada é decidido. As regras (os métodos, os limiares, os mínimos, a janela em dias e os segmentos) ficam em `configs/monitoring.yaml` e, como a regra de seleção, só mudam pelo arquivo; a opção `--window-days` troca a janela só naquela execução. Um modelo avaliado antes do monitoramento não tem a referência, e o comando pede o retreino, que a grava. Cada execução fica no experimento `pet-adoption-monitoring` do MLflow, com as medidas de cada escopo, a decisão, o resumo (`summary.json`) e os relatórios do Evidently, em HTML: o histórico do modelo ao longo do tempo. As decisões estão no [ADR 0025](docs/adr/0025-model-monitoring.md).

### O monitoramento na produção

Na produção, o banco das predições fica no Cloud SQL do MLflow e do Prefect, com uma base própria (o módulo `infra/terraform/modules/model-monitoring`), e cada processo entra com o próprio usuário: a API grava com o `predictions_writer`, dono da tabela, e o monitoramento lê com o `predictions_reader`, que só consulta. O Terraform cria a base, o usuário da migração, os segredos com os endereços, a conta de serviço do monitoramento e um Cloud Run Job na rede privada, que cria os 2 usuários pelo SQL (o script `migrate.sh` do módulo); o `infra/configure.sh` executa o Job, cria o usuário `pet-adoption-monitoring` no MLflow, que lê o modelo e grava no experimento do monitoramento, e atualiza o *work pool*, com a saída direta dos Jobs para a rede privada. O Job do monitoramento clona o projeto, como o do treino, mas não abre pull requests: ele usa um token *fine-grained* do GitHub próprio, só deste repositório e só com a leitura do conteúdo, que o Terraform cria vazio, no segredo `github-read-token`, e a primeira execução do `infra/configure.sh` grava; ele também vence, e se renova como o do treino (veja "O orquestrador na nuvem"). Depois do `apply`, da raiz do repositório:

```bash
read -rs GITHUB_READ_TOKEN && export GITHUB_READ_TOKEN
PROJECT_ID=<seu-projeto> GITHUB_REPOSITORY=<seu-usuario>/pet-adoption bash infra/configure.sh
```

A API entra no banco pelo conector do Cloud SQL, com o endereço da gravação, que o workflow Deploy lhe entrega a cada versão: as predições passam a ser gravadas no deploy seguinte. O staging não tem o banco, e a API dele não registra nada.

## Testes

A suíte fica em `tests/`: testes de unidade em `tests/unit/`, de integração e de ponta a ponta em `tests/integration/`, os testes do modelo treinado em `tests/model/`, o teste de regressão, que compara o pipeline com as saídas do notebook, em `tests/characterization/`, os do Gerador de Anúncios em `tests/ui/`, com a página executada pelo testador do Streamlit e a API de verdade, e os do fluxo de treino em `tests/pipelines/`, com um servidor temporário do Prefect e os comandos substituídos. Rode tudo, com a medição da cobertura, com `uv run just test`; a suíte falha se a cobertura do pacote e da interface ficar abaixo do limite. No dia a dia, `uv run just test-fast` roda só os testes rápidos, sem a cobertura; um hook do pre-commit os roda antes de cada push. Os testes do modelo rodam depois do treino, sobre o candidato do registro e os anúncios preparados, com o servidor do MLflow ligado: `uv run just train`, que roda o pipeline, e, em seguida, `uv run just test-model`, que a receita `promote` também roda.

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

## Lotes novos

Os anúncios novos chegam em lotes, na zona de chegada: a pasta `data/incoming/`, fora do Git, ou outra, pelo campo `paths.incoming` da configuração. O comando `ingest` anexa à extração, `data/raw/pets_adoption_br.csv`, os anúncios dos lotes cujo `id_pet` ainda não está nela: um lote que chega 2 vezes não muda a extração, e um lote sem as colunas da extração é recusado. A exceção é a correção de um anúncio recusado: se o `id_pet` está na quarentena, `data/quarantine/listings.csv`, a versão do lote substitui a linha antiga. Depois, o `uv run just train` treina com a extração nova, e o `dvc repro` atualiza também o ponteiro dela, `data/raw/pets_adoption_br.csv.dvc`:

```bash
uv run pet-adoption ingest
uv run just train
```

Os lotes vêm do gerador de `scripts/generate_batch.py`, que simula a chegada dos anúncios: a mesma semente gera o mesmo lote, e os parâmetros de *drift* mudam a população, o preço e a relação com o alvo. Com a semente 2026 e os valores padrão, ele gera a base do projeto. O comando abaixo grava 500 anúncios em `data/incoming/batch_23000.csv`; `--help` mostra os parâmetros, e `--mode` escolhe o momento do anúncio (`full`, com o alvo; `batch`, na publicação; `labels`, só o alvo, 30 dias depois):

```bash
uv run scripts/generate_batch.py --seed 7 --first-id 23000 --n 500
```

Com a opção `--api-url`, o lote da publicação (`--mode batch`) não é gravado: o gerador faz o papel da plataforma de adoção e publica os anúncios na API, em lotes de até 100, com o `id_pet`, e a API registra as predições. Os anúncios que o contrato da API recusa ficam de fora, como numa plataforma que valida o formulário. Com a mesma semente e o mesmo primeiro `id_pet`, o lote completo gerado depois traz os mesmos anúncios, com o alvo: é a chegada dos rótulos.

```bash
uv run scripts/generate_batch.py --seed 7 --first-id 23000 --n 500 --mode batch --api-url http://127.0.0.1:8000
```

## Rastreamento

As avaliações ficam no [MLflow](https://mlflow.org/), num servidor local, um container do ambiente local (`uv run just up`), que guarda as execuções no banco `mlflow.db` e os artefatos na pasta `mlartifacts/`, na raiz do repositório e fora do Git. A interface fica em http://127.0.0.1:5000: cada execução do experimento `pet-adoption` tem o experimento do treino, as métricas do conjunto de teste, o modelo e as tags `data_md5` e `model_md5`, o hash dos dados brutos e o do modelo, iguais aos do DVC. Cada versão registrada leva as tags `model_sha256`, o hash do arquivo do modelo guardado pelo servidor, conferido na leitura, e `package_version`, a versão do pacote que o gravou, porque o modelo depende dos transformadores do pacote. O endereço do servidor, o nome do experimento e o do modelo ficam no grupo `mlflow` do `configs/base.yaml`.

Cada avaliação registra o modelo como uma versão nova do modelo `pet-adoption`, com o alias `@challenger`, o candidato. Quem usa o modelo pede o `@champion`, que só muda pela promoção:

```bash
uv run just promote
```

A receita roda os testes do modelo sobre o candidato e, se eles passarem, o comando `promote`, que compara o candidato com o campeão pela regra de seleção de `configs/selection.yaml`, definida no notebook antes dos resultados: a validação cruzada dos 2 experimentos nos dados de treino; vence a maior ROC AUC média, se a diferença passar de um desvio padrão, ou, dentro dele, o menor *Brier score*. No empate, o campeão fica. Sem campeão, o candidato que passa nos testes é promovido; se o candidato recebe outra entrada, com outra assinatura, ele substitui o campeão sem a regra, porque o campeão não serve à entrada nova. Se o candidato é o mesmo experimento do campeão, como num treino com os lotes novos, a regra daria sempre empate: ele também substitui o campeão sem a regra, porque é a mesma receita com os dados mais recentes.

O MLflow se configura por variáveis de ambiente, definidas no `justfile` para todas as receitas: sem o envio de dados de uso (`MLFLOW_DISABLE_TELEMETRY`), com os registros no formato do projeto (`MLFLOW_CONFIGURE_LOGGING`) e com poucas novas tentativas de uma requisição que falha, para um servidor desligado dar erro logo (`MLFLOW_HTTP_REQUEST_MAX_RETRIES` e `MLFLOW_HTTP_REQUEST_TIMEOUT`).

## Busca de hiperparâmetros

O comando `tune` busca o algoritmo e os hiperparâmetros com o [Optuna](https://optuna.org/), com o servidor do MLflow ligado:

```bash
uv run just tune
```

A busca fica em `configs/tuning.yaml`: os algoritmos candidatos, o número de tentativas e a semente. Cada tentativa sorteia um algoritmo e os hiperparâmetros dele e é avaliada pela validação cruzada da regra de seleção, só nos dados de treino; a tentativa que fica abaixo da mediana das anteriores numa dobra é interrompida. O estudo fica no banco `optuna.db`, fora do Git, e continua de onde parou. Cada busca é uma execução do experimento `pet-adoption-tuning` no MLflow, com uma execução aninhada por tentativa. O melhor experimento vai para `configs/experiments/tuned.yaml`: para treiná-lo, aponte o `experiment_path` do `dvc.yaml` para ele, rode `uv run just train` e, em seguida, `uv run just promote`, que só o leva a `@champion` se ele vencer a regra de seleção.

## Validação dos dados

Na preparação dos dados, os anúncios são validados por schemas do Pandera, em `src/pet_adoption/data/schemas.py`. Um problema estrutural, como uma coluna que falta, interrompe o comando `prepare`. As linhas com problemas pontuais, como uma espécie desconhecida ou uma identificação repetida, vão para a quarentena, em `data/quarantine/listings.csv`, com o motivo na coluna `motivo`, e o comando segue com as válidas; se a quarentena passar de 5% dos anúncios, o comando falha. A quarentena é uma saída do pipeline, versionada pelo DVC com os anúncios preparados. Os erros que a limpeza do modelo trata, como a idade igual a 999, passam pela validação; o schema da saída da limpeza confere, nos testes, as regras que o modelo aplica.

## Registros

Os comandos registram o que acontece na saída de erro, e o resultado, como as métricas da avaliação, na saída padrão. O nível mínimo e o formato ficam no grupo `logging` do `configs/base.yaml`: `console`, legível no terminal, ou `json`, uma linha por evento, para ferramentas de observabilidade. Para ver os detalhes de uma execução, use `PET_ADOPTION_LOGGING__LEVEL=DEBUG`.

Com o campo `file` do grupo `logging` preenchido, como `PET_ADOPTION_LOGGING__FILE=logs/pet-adoption.log`, os registros também vão para esse arquivo, sempre em JSON, qualquer que seja o formato da saída de erro, com rotação por tamanho: ao passar de `max_bytes`, o arquivo passa a `pet-adoption.log.1`, e um novo começa; ficam guardados `backups` arquivos antigos. A pasta `logs/` fica fora do Git. No ambiente local com o Docker Compose, a API grava em `logs/api.log`, no volume `logs`, que sobrevive à troca do container: `docker compose exec api tail /app/logs/api.log` mostra as últimas linhas.

## Saiba mais

- [Registro de mudanças](CHANGELOG.md)
- [Como contribuir](CONTRIBUTING.md)
- [Decisões de arquitetura](docs/adr/)
- [Licença](LICENSE)
