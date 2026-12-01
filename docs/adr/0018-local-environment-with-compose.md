---
status: aceita
date: 2026-12-01
---

# O ambiente local com o Docker Compose

## Contexto e problema

O ambiente local tem 3 processos: o servidor do MLflow, a API, que carrega o modelo dele, e o Gerador de Anúncios, que chama a API. Até aqui, cada um subia num terminal, na ordem certa, com o endereço do outro na configuração. Com as imagens de container (ADR 0017), subir os containers um a um repete à mão as portas, as variáveis, a rede e a ordem. Como subir o ambiente inteiro com um comando, igual em qualquer máquina com o Docker, e sem que o arranjo do desenvolvimento vá parar na produção?

## Opções consideradas

- O Docker Compose, com um arquivo base e um arquivo do desenvolvimento.
- Os comandos `docker run` num script.
- O `podman compose`, com o mesmo arquivo.
- Um Kubernetes local (kind ou minikube).

## Decisão

O Docker Compose, que vem com o Docker e descreve os serviços, a rede, as variáveis, os volumes e a ordem num arquivo só. Os comandos soltos repetiriam o que o arquivo declara; o `podman compose` lê o mesmo arquivo e fica como alternativa; um Kubernetes local é desproporcional a 3 serviços numa máquina. O Compose é só do ambiente local: a produção, na nuvem, roda as mesmas imagens com as variáveis do ambiente dela.

O desenho:
- **O `compose.yaml` é a base,** igual em qualquer ambiente local, com o nome do projeto fixo (`pet-adoption`), que não depende da pasta do clone.
- **Os perfis:** `mlops`, o servidor do MLflow, e `app`, a API e o Gerador de Anúncios. O `.env` diz os que sobem (`COMPOSE_PROFILES`); o filtro dos prefixos da configuração do pacote e da interface deixa a variável de fora.
- **A rede e a ordem:** cada serviço encontra o outro pelo nome, na rede do projeto, e só sobe quando o que ele precisa está saudável (`depends_on` com `service_healthy`).
- **As variáveis:** o `environment` de cada serviço traz o que é do Compose, como os endereços da rede e o formato JSON dos registros, e vence o `.env`, que os containers recebem quando ele existe (`env_file` com `required: false`).
- **O servidor do MLflow pela imagem oficial,** na versão do `uv.lock`, fixada pelo *digest*, com o registro da raiz do repositório (o `mlflow.db` e o `mlartifacts/`), o mesmo de antes do Compose: o treino e a promoção, que rodam na máquina, chegam a ele em `127.0.0.1:5000`. O container roda com o UID do usuário do Ubuntu, para os arquivos do registro continuarem dele, e aceita o nome do serviço na proteção contra o *DNS rebinding* (`--allowed-hosts`).
- **As portas só nesta máquina,** em `127.0.0.1`, e os registros de cada container com limite de tamanho (o *driver* `json-file`, com `max-size` e `max-file`).
- **O `compose.override.yaml` é do desenvolvimento,** lido junto da base: o código montado nos containers, só para leitura, com a recarga da API e da página. O Compose Watch, que copia os arquivos e reconstrói a imagem, e a depuração remota, com o `debugpy`, ficam de fora: os arquivos montados bastam para a recarga.
- **As receitas do `just`:** `up`, `down` e `logs` substituem as que subiam cada processo num terminal (`mlflow`, `serve` e `ui`). O comando `pet-adoption serve` continua: é ele que o container executa.

### Consequências

- Bom: o ambiente inteiro sobe com `just up`, na ordem certa, igual em qualquer máquina com o Docker.
- Bom: a base é a mesma em qualquer ambiente local, e o que é só do desenvolvimento fica num arquivo à parte.
- Bom: o registro do MLflow é o mesmo com ou sem o Compose.
- Ruim: o ambiente local passa a depender do Docker, e a primeira subida constrói as imagens.
- Ruim: o UID do container do MLflow é o padrão do Ubuntu (1000); outro usuário o troca no `compose.yaml`.
