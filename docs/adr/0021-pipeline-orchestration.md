---
status: aceita
date: 2026-12-09
---

# A orquestração do pipeline com o Prefect

## Contexto e problema

O pipeline do DVC (ADR 0010) prepara os dados, treina e avalia o modelo, e os testes do modelo e a promoção vêm depois, pelo `just promote`: tudo roda quando alguém digita os comandos, no terminal de quem os digita. Com os lotes novos chegando (o comando `ingest`), o treino precisa rodar sem essa pessoa: na ordem certa, com novas tentativas no que falha por um motivo passageiro, como o servidor do MLflow fora do ar, com o registro de cada execução e com a falha visível para quem não estava olhando. Que ferramenta decide quando e onde o pipeline roda, e o que fica com ela?

## Opções consideradas

- O Prefect, com os fluxos e as tarefas em Python, e um servidor próprio, aberto.
- O Apache Airflow, o padrão histórico, com os DAGs, um agendador e um banco.
- O Dagster, orientado aos ativos de dados, com o próprio grafo das etapas.
- O Kubeflow Pipelines, sobre o Kubernetes.
- O GitHub Actions agendado, rodando os comandos nas máquinas dele.

## Decisão

**O Prefect, num grupo de dependências próprio, `orch`, com os fluxos fora do pacote, em `pipelines/`.** O pacote não depende do orquestrador, que a API não usa.

- **O fluxo só chama os comandos do projeto,** a CLI do pacote e o DVC, sem lógica própria: cada tarefa roda um comando, o mesmo do `justfile`, e leva a saída dele aos registros da tarefa, na interface do Prefect. O grafo das etapas e o cache continuam com o DVC: o fluxo roda o `dvc repro`, e não uma tarefa por etapa com o cache do Prefect, que guardaria a mesma informação em 2 lugares.
- **A ordem:** a ingestão dos lotes, o `dvc repro` até o treino, o `dvc repro` da avaliação, os testes do modelo e a promoção. A avaliação fica numa tarefa à parte porque fala com o servidor do MLflow: as novas tentativas dela não refazem o treino.
- **As novas tentativas** só nas tarefas que falam com a rede (a ingestão, a avaliação e a promoção): 3, com esperas que dobram (10, 20 e 40 s) e variam até a metade. O treino e os testes do modelo não tentam de novo: uma falha neles é um defeito, e não um problema passageiro.
- **A retomada:** depois de uma falha, a execução seguinte roda tudo de novo, e o `dvc repro` pula as etapas que já rodaram com as mesmas entradas.
- **O parâmetro do fluxo,** o lote a ingerir, é tipado: o Prefect o valida antes de qualquer tarefa.
- **O resumo de cada execução,** um artefato em Markdown, com a ingestão, a quarentena (no fluxo, ninguém lê o terminal) e a promoção.
- **O servidor do Prefect,** na máquina de quem desenvolve, é um serviço do Docker Compose, no perfil `orch`, com a imagem oficial e o banco num volume; o endereço dele fica no `.env` (`PREFECT_API_URL`).

O Airflow resolveria o mesmo com mais cerimônia (os DAGs, um agendador e um banco desde o primeiro dia); o Dagster e o Kubeflow trazem o próprio grafo das etapas, que repetiria o do DVC, e o Kubeflow, um cluster do Kubernetes; o GitHub Actions agendado não tem os eventos, o registro das execuções nem máquinas para treinar um modelo maior.

### Consequências

- Bom: o mesmo fluxo roda na máquina e, mais adiante, no servidor de produção, com as mesmas tarefas.
- Bom: cada execução fica registrada, com o estado, a saída de cada comando e o resumo; a falha aparece na interface.
- Bom: o orquestrador não sabe nada de ML: trocar uma etapa é mudar o `dvc.yaml` ou o pacote, e não o fluxo.
- Ruim: mais um serviço para ligar na máquina, e mais uma dependência, com as dela, no ambiente de desenvolvimento.
- Ruim: a saída de cada comando chega aos registros da tarefa só quando ele termina.
- Ruim: os testes do fluxo sobem um servidor temporário do Prefect, que soma cerca de 40 s à suíte.
