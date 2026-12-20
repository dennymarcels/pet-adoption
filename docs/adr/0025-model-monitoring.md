---
status: aceita
date: 2026-12-20
---

# O monitoramento do modelo: o registro das predições

## Contexto e problema

As métricas da API (ADR 0024) dizem, em tempo real, o que o modelo está prevendo, mas não se ele está acertando: o alvo, a adoção em até 30 dias, só se conhece 30 dias depois da publicação, quando o lote completo dos anúncios chega com ele. Para medir a performance realizada e comparar o que a API recebe com o que o modelo viu no treino, o projeto precisa guardar cada predição com o identificador do anúncio, que a liga ao rótulo quando ele chegar. Onde guardar as predições, quais guardar e como a API grava sem que o registro atrase ou derrube a predição?

## Opções consideradas

- Uma tabela no Postgres, no ambiente local e na nuvem.
- O SQLite no ambiente local e o Postgres na nuvem, como o banco do MLflow.
- Arquivos no bucket, um por lote de predições.
- Os registros estruturados da API, uma linha JSON por predição.

## Decisão

Uma tabela no Postgres, nos 2 ambientes, a mesma ferramenta na máquina e na produção (*dev/prod parity*): na nuvem, um banco no Cloud SQL que o projeto já tem, sempre ligado; na máquina, um serviço do Docker Compose, na mesma versão. O SQLite na máquina se comportaria diferente do Postgres (os tipos, várias instâncias gravando juntas), e um defeito só apareceria na nuvem; os arquivos no bucket seriam um por requisição, milhares de arquivos pequenos, ou ficariam na memória até serem gravados, e se perderiam quando o Cloud Run desligasse a instância; os registros da API, na nuvem, pediriam o Cloud Logging com um coletor, de um provedor só.

O desenho:
- **Só as predições dos anúncios publicados:** a predição de um anúncio publicado leva o `id_pet`, num parâmetro da consulta (`/v1/predict?id_pet=...`) ou, no lote, numa lista ao lado dos anúncios (`id_pets`); só elas são registradas. O contrato do anúncio não muda: as simulações do Gerador de Anúncios, que testam variações do mesmo anúncio, não levam o identificador e ficam de fora, porque distorceriam a população que o monitoramento compara com o treino.
- **A tabela `predicoes`, pelo SQLAlchemy:** o identificador, o anúncio como a API o recebeu, a probabilidade, a decisão, a versão do modelo, a do pacote e o momento, com as colunas na língua dos dados. O SQLAlchemy fala com o Postgres pelo `psycopg` e, nos testes, com o SQLite, sem um servidor. A API cria a tabela ao subir, se ela não existe; a evolução da tabela com migrações fica para quando ela mudar.
- **A gravação antes da resposta, com um tempo limite:** no Cloud Run com a CPU cobrada por requisição, o trabalho depois da resposta roda com a CPU estrangulada e pode não terminar; a gravação custa poucos milissegundos. O tempo limite (`predictions.timeout`, 2 segundos) vale para a conexão e para cada gravação.
- **A falha do registro não derruba a predição:** a API responde, registra o erro uma vez e conta as predições perdidas na métrica `pet_adoption.predictions.unrecorded`. Sem o banco ao subir, ela sobe mesmo assim.
- **Sem o endereço do banco, nada é registrado,** como sem o receptor das métricas: o endereço leva a senha e é um segredo, que vem do `.env` ou do ambiente, nunca do arquivo versionado.

### Consequências

- Bom: o mesmo banco e o mesmo código na máquina e na produção.
- Bom: o identificador fora do anúncio separa o uso real das simulações sem mudar o contrato nem o formulário do Gerador de Anúncios.
- Bom: o banco fora do ar não derruba a API; a perda aparece nas métricas.
- Ruim: cada predição registrada espera a gravação, alguns milissegundos a mais; com o banco inalcançável, até o tempo limite.
- Ruim: um serviço a mais no ambiente local, e um banco, os usuários e os segredos a mais na nuvem.
