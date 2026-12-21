---
status: aceita
date: 2026-12-09
---

# O treino de produção no Prefect da nuvem

## Contexto e problema

O fluxo de treino (ADR 0021) roda na máquina de quem desenvolve, quando essa pessoa pede. Para o treino rodar sem ninguém, o orquestrador precisa estar sempre ligado em algum lugar, receber os lotes novos, treinar numa máquina que não é a de ninguém e deixar o resultado onde a equipe o vê. Onde fica o orquestrador, o que dispara o treino, o que o treino publica e quem revisa?

## Opções consideradas

- O servidor do Prefect no Cloud Run, com o banco no Cloud SQL do MLflow, e o treino num Cloud Run Job, criado pelo *worker* a cada execução.
- O Prefect Cloud, o serviço hospedado da empresa do Prefect.
- O treino agendado no GitHub Actions, sem orquestrador.

## Decisão

**O servidor do Prefect no Cloud Run, com o banco no Cloud SQL do MLflow, e o treino num Cloud Run Job, pelo *work pool* `cloud-run-v2`.** Os recursos nascem do `infra/prefect/bootstrap.sh`, e a implantação, do `prefect.yaml`, aplicado pelo `just deploy-flow`.

- **O servidor,** com a imagem oficial, usuário e senha (a autenticação básica) e a proteção contra CSRF, sempre ligado: o agendador e os gatilhos rodam nele, e não a cada requisição. O *worker* também fica sempre ligado, consultando o *work pool*.
- **O treino** roda num Cloud Run Job, com 2 CPUs e 4 GiB, com a conta de serviço do treino (o bucket dos dados e os segredos dele) e o usuário `pet-adoption-training` do MLflow. A imagem dos treinos traz as dependências que os fluxos usam, travadas na versão e instaladas na construção (o grupo `pipeline`, sem as ferramentas de desenvolvimento), mas não o código: o `run-flow.sh` clona o repositório no começo de cada execução e instala só o projeto no ambiente da imagem, e o treino roda o código da `main` do momento, com o histórico para o pull request. No Cloud Run, o que o Job escreve ocupa a memória dele; as camadas da imagem, não.
- **Os disparos:** uma agenda, toda segunda às 6h de São Paulo, para os lotes que chegaram sem aviso, e um gatilho pelo evento `pet-adoption.batch.arrived`, que o gerador emite ao gravar um lote, com o endereço dele como parâmetro. Uma execução de cada vez.
- **Os dados:** o remoto do DVC é o bucket dos dados, configurado fora dos arquivos versionados (`dvc remote add --local`). O treino traz os dados do bucket no começo (`dvc pull`) e os leva de volta no fim, com o cache das etapas (`dvc push --run-cache`). No meio, o `dvc repro --pull` busca no bucket as saídas de uma etapa que já rodou com as mesmas entradas em outra máquina, em vez de rodá-la de novo: é o caso dos lotes que voltam antes de o pull request dos dados ser integrado.
- **A promoção** é automática, pela regra de seleção, depois dos testes do modelo (ADR 0020): o treino não espera uma pessoa para trocar o `@champion`.
- **O pull request dos dados:** os ponteiros novos (o `dvc.lock` e o da extração) seguem num commit, numa branch `data/<execução>`, e num pull request, com o resumo da execução, aberto pela CLI `gh` com um token *fine-grained* do GitHub, só deste repositório, com a escrita no conteúdo e nos pull requests. O pull request passa pelo CI e espera a revisão de uma pessoa. Sem anúncios novos, os ponteiros não mudam, e nada é aberto.

O Prefect Cloud tiraria do projeto o servidor e o banco, mas põe os dados das execuções numa conta de fora; o GitHub Actions agendado não tem os eventos nem máquinas para treinar um modelo maior. Em outra nuvem, o desenho é o mesmo, trocando o tipo do *work pool*.

### Consequências

- Bom: o treino roda sem ninguém, a cada lote e toda semana, numa máquina que nasce e morre com ele.
- Bom: cada execução fica na interface do Prefect, com os registros de cada comando, e uma exceção chega também ao Cloud Logging.
- Bom: os dados de cada treino ficam no histórico do repositório, revisados num pull request, como o código.
- Ruim: o servidor e o *worker* sempre ligados custam todos os dias (cerca de R$ 27), além do Cloud SQL, que o MLflow já usava.
- Ruim: o token do GitHub é uma credencial de longa duração, o que o deploy evitou com a federação de identidade; o escopo mínimo e a validade limitam o estrago de um vazamento.
- Ruim: o modelo promovido entra no registro antes de a equipe revisar o pull request dos dados que o treinaram.

## Atualização

Com o monitoramento do modelo (ADR 0025), a agenda e o evento da chegada do lote passam a disparar o monitoramento, e o treino só roda quando ele pede, pelo evento `pet-adoption.retrain.requested`. O pull request dos dados deixa de esperar a revisão de uma pessoa: o fluxo pede a integração automática, por squash, que o GitHub faz quando a integração contínua passa.
