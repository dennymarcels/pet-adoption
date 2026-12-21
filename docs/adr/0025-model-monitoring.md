---
status: aceita
date: 2026-12-20
---

# O monitoramento do modelo: o registro das predições e a comparação

## Contexto e problema

As métricas da API (ADR 0024) dizem, em tempo real, o que o modelo está prevendo, mas não se ele está acertando: o alvo, a adoção em até 30 dias, só se conhece 30 dias depois da publicação, quando o lote completo dos anúncios chega com ele. Para medir a performance realizada e comparar o que a API recebe com o que o modelo viu no treino, o projeto precisa guardar cada predição com o identificador do anúncio, que a liga ao rótulo quando ele chegar. Onde guardar as predições, quais guardar e como a API grava sem que o registro atrase ou derrube a predição?

Com as predições guardadas, falta compará-las: com o treino, para saber se a população mudou (o *drift*), e com os rótulos, para saber se o modelo continua acertando. Com que ferramenta, com que medidas e limiares, e onde guardar o histórico das comparações?

## Opções consideradas

- Uma tabela no Postgres, no ambiente local e na nuvem.
- O SQLite no ambiente local e o Postgres na nuvem, como o banco do MLflow.
- Arquivos no bucket, um por lote de predições.
- Os registros estruturados da API, uma linha JSON por predição.

Para a comparação:

- O Evidently, com o histórico no MLflow.
- O NannyML, que estima a performance antes dos rótulos.
- Os testes estatísticos escritos no projeto, com o SciPy.

## Decisão

Uma tabela no Postgres, nos 2 ambientes, a mesma ferramenta na máquina e na produção (*dev/prod parity*): na nuvem, um banco no Cloud SQL que o projeto já tem, sempre ligado; na máquina, um serviço do Docker Compose, na mesma versão. O SQLite na máquina se comportaria diferente do Postgres (os tipos, várias instâncias gravando juntas), e um defeito só apareceria na nuvem; os arquivos no bucket seriam um por requisição, milhares de arquivos pequenos, ou ficariam na memória até serem gravados, e se perderiam quando o Cloud Run desligasse a instância; os registros da API, na nuvem, pediriam o Cloud Logging com um coletor, de um provedor só.

O desenho:
- **Só as predições dos anúncios publicados:** a predição de um anúncio publicado leva o `id_pet`, num parâmetro da consulta (`/v1/predict?id_pet=...`) ou, no lote, numa lista ao lado dos anúncios (`id_pets`); só elas são registradas. O contrato do anúncio não muda: as simulações do Gerador de Anúncios, que testam variações do mesmo anúncio, não levam o identificador e ficam de fora, porque distorceriam a população que o monitoramento compara com o treino.
- **A tabela `predicoes`, pelo SQLAlchemy:** o identificador, o anúncio como a API o recebeu, a probabilidade, a decisão, a versão do modelo, a do pacote e o momento, com as colunas na língua dos dados. O SQLAlchemy fala com o Postgres pelo `psycopg` e, nos testes, com o SQLite, sem um servidor. A API cria a tabela ao subir, se ela não existe; a evolução da tabela com migrações fica para quando ela mudar.
- **A gravação antes da resposta, com um tempo limite:** no Cloud Run com a CPU cobrada por requisição, o trabalho depois da resposta roda com a CPU estrangulada e pode não terminar; a gravação custa poucos milissegundos. O tempo limite (`predictions.timeout`, 2 segundos) vale para a conexão e para cada gravação.
- **A falha do registro não derruba a predição:** a API responde, registra o erro uma vez e conta as predições perdidas na métrica `pet_adoption.predictions.unrecorded`. Sem o banco ao subir, ela sobe mesmo assim.
- **Sem o endereço do banco, nada é registrado,** como sem o receptor das métricas: o endereço leva a senha e é um segredo, que vem do `.env` ou do ambiente, nunca do arquivo versionado.

A comparação fica com o [Evidently](https://docs.evidentlyai.com/), um extra opcional do pacote (`monitoring`), fora da imagem da API: ele mede o *drift* de cada coluna e a performance de classificação, com os testes que decidem e um relatório em HTML, sem um servidor. O NannyML estimaria a performance antes dos rótulos, mas a estimativa supõe que a relação entre as colunas e o alvo não muda, justamente o que o monitoramento quer detectar; os testes próprios repetiriam o que a ferramenta já faz. O desenho:
- **A referência é o treino que a API atenderia:** o `evaluate` grava na execução, como `reference.csv`, os anúncios de treino que o contrato da API aceita, com a probabilidade prevista pelo modelo. Os erros de cadastro que a limpeza do modelo conserta nunca chegam à API, e escondiam o *drift* na comparação. Um modelo avaliado antes do monitoramento não tem a referência, e o monitoramento pede o retreino, que a grava.
- **As distâncias, e não os testes estatísticos:** a de Wasserstein nas colunas numéricas e na probabilidade, a de Jensen-Shannon nas categóricas, com o campo ausente como uma categoria. Com milhares de anúncios, um teste estatístico acusa qualquer diferença; a distância não muda com o tamanho da janela, e o limiar fica na escala dela.
- **Só as predições do `@champion`:** as de outra versão foram feitas por outro modelo, com outra referência; ficam de fora e são contadas.
- **O retreino pela proporção das colunas:** a evidência pede o retreino quando a proporção das colunas com *drift* chega ao limiar (`drift_share`), no geral ou num segmento (o porte e a espécie), quando a ROC AUC realizada cai mais que a perda tolerada (`max_roc_auc_drop`), ou quando a taxa de adoção realizada se afasta da probabilidade média prevista mais que a diferença tolerada (`max_calibration_gap`). A ROC AUC só mede a ordem dos anúncios: um *drift* de conceito que muda a proporção das adoções rápidas a deixa quase igual, e só a calibração o vê. A performance só decide no geral: dentro de um segmento, o atributo que o define não separa mais os anúncios, e a ROC AUC cai sem nada de errado; e a taxa de cada segmento varia o bastante, com o mínimo de rótulos, para que os segmentos juntos deem alarmes falsos. Abaixo do mínimo de anúncios (`min_listings`, `min_labeled`), nada é decidido. Os limiares foram calibrados com o gerador de lotes: nenhum alarme falso em 30 lotes sem *drift*, e o retreino a partir do *drift* em várias colunas juntas.
- **As regras num arquivo versionado,** `configs/monitoring.yaml`, como a regra de seleção: elas mudam a decisão, e só mudam pelo pull request.
- **O monitoramento dispara o treino:** o fluxo de monitoramento roda a cada lote que chega, com os rótulos dele, e toda semana, só com o *drift*; quando a evidência pede o retreino, ele emite o evento `pet-adoption.retrain.requested`, e só esse evento dispara o treino, com tudo o que chegou à zona de chegada. A chegada de um lote não basta: um modelo que continua acertando não precisa de um treino a cada lote. O pull request dos dados passa a ser integrado sozinho, quando a integração contínua passa: o treino só roda pela evidência, e a promoção segue a regra de seleção, depois dos testes do modelo.
- **O histórico no MLflow:** cada comparação é uma execução no experimento `pet-adoption-monitoring`, com as medidas de cada escopo como métricas, a decisão e a versão do modelo como tags, e os relatórios como artefatos. O MLflow já é o servidor do projeto; o painel do Evidently seria mais um serviço.

Na produção, o banco das predições fica no Cloud SQL do MLflow e do Prefect, com uma base própria, e cada processo entra com a própria identidade, só com o que ele precisa:
- **2 usuários no banco, criados pela migração:** a API grava com o `predictions_writer`, dono da tabela, e o monitoramento lê com o `predictions_reader`, que só consulta. Um usuário criado pelo Terraform ganha o papel `cloudsqlsuperuser`, que lê os bancos do MLflow e do Prefect; por isso, o Terraform cria só o usuário da migração, e um Cloud Run Job, na rede privada, onde o banco está, cria os outros 2 pelo SQL, com as senhas dos segredos. O `infra/configure.sh` executa o Job a cada vez, como o resto da configuração: a migração roda onde o banco está, e pode rodar de novo.
- **O conector do Cloud SQL,** como o MLflow e o Prefect: a conexão cifrada, com a identidade da conta de serviço conferida pelo IAM; os endereços, com as senhas, ficam no Secret Manager, um por usuário.
- **O monitoramento com a conta de serviço, o usuário do MLflow e o token do GitHub dele:** a leitura do banco, da zona de chegada, do registro e do repositório, e a escrita só no experimento do monitoramento. O treino continua com os dele, que registram e promovem os modelos e abrem o pull request dos dados.
- **A saída direta dos Jobs para a rede privada,** pelo modelo do *work pool*, como a da API, no lugar do conector de VPC do modelo padrão do Prefect, que seria mais uma VM ligada.

### Consequências

- Bom: o mesmo banco e o mesmo código na máquina e na produção.
- Bom: o identificador fora do anúncio separa o uso real das simulações sem mudar o contrato nem o formulário do Gerador de Anúncios.
- Bom: o banco fora do ar não derruba a API; a perda aparece nas métricas.
- Ruim: cada predição registrada espera a gravação, alguns milissegundos a mais; com o banco inalcançável, até o tempo limite.
- Ruim: um serviço a mais no ambiente local, e um banco, os usuários e os segredos a mais na nuvem.
- Bom: a API não lê as predições, e o monitoramento não as grava; um vazamento de uma das senhas não alcança os bancos do MLflow e do Prefect.
- Ruim: os usuários do banco ficam fora do Terraform, num script SQL que um Job roda: o plano não mostra os privilégios, e uma senha nova só chega ao banco na próxima execução do `infra/configure.sh`.
- Bom: o *drift* e a performance realizada com uma ferramenta só, fora da API, e o histórico no servidor que o projeto já tem.
- Bom: a decisão de retreinar vem de regras versionadas, calibradas com lotes de *drift* conhecido.
- Ruim: a performance só é medida 30 dias depois da publicação; e a calibração só vê a mudança da proporção no geral.
- Ruim: o Evidently traz muitas dependências, e o extra pesa no ambiente dos treinos.
- Ruim: sem a revisão do pull request dos dados, um problema nos dados que os testes não pegam entra na `main` sozinho.
