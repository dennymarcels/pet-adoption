---
status: aceita
date: 2026-12-01
---

# As imagens de container

## Contexto e problema

A API e o Gerador de Anúncios rodam na máquina de quem os montou: o Python, as bibliotecas do sistema e o ambiente virtual são os dela. O `uv.lock` fixa as versões dos pacotes do Python, mas não o sistema em que eles rodam. Como levar a API e a interface a outra máquina, ao servidor da integração contínua e, mais adiante, à nuvem, de forma que rodem igual em todo lugar, só com o que cada uma precisa e sem segredos dentro?

## Opções consideradas

- Imagens de container construídas pelo Docker, uma por serviço, a partir de um Dockerfile em 2 estágios.
- Imagens construídas pelo Podman, com os mesmos Dockerfiles.
- Uma imagem só, com a API e a interface juntas.
- O pacote publicado como *wheel* e instalado em cada máquina.

## Decisão

Uma imagem por serviço, construída pelo Docker a partir de um Dockerfile em `docker/`, com o contexto na raiz do repositório. O Docker é o padrão do mercado e já está instalado no ambiente do projeto; o Podman lê os mesmos Dockerfiles e fica como alternativa. Uma imagem só juntaria 2 processos, que sobem, escalam e são publicados cada um por si (ADR 0016). Um *wheel* leva o pacote, mas não o Python nem o sistema.

O desenho da imagem da API (`docker/api.Dockerfile`):
- **A base oficial e enxuta, fixada:** o `python:3.12-slim-trixie`, na versão do `.python-version`, e o uv copiado da imagem oficial, na versão do `required-version`, os 2 pelo *digest*, com a etiqueta num comentário: a mesma construção usa sempre os mesmos bytes.
- **2 estágios:** o primeiro instala o ambiente com o uv, e o final leva só o ambiente e o código, sem o uv nem o cache dele.
- **As dependências antes do código:** a camada das dependências vem só do `uv.lock` e do `pyproject.toml`, e uma mudança no código não as reinstala. O `--locked` faz a construção falhar se o `uv.lock` não bate com o `pyproject.toml`.
- **Só o que a API roda:** o projeto com o extra `serving`, sem os grupos de dependências (`--no-default-groups`: o `--no-dev` deixaria o grupo `ui`). O pacote depende do `mlflow-skinny`, o cliente do MLflow, e não do `mlflow` completo, que traz o servidor e vai para o grupo `dev`: a imagem cai de 922 MB para 614 MB.
- **A configuração pelas variáveis de ambiente:** a instalação é editável, e o código e o `configs/` ficam em `/app`, a raiz do repositório para a configuração; os valores versionados são os padrões, e as variáveis de cada ambiente os sobrescrevem. A imagem é a mesma em qualquer ambiente. O `.env` não entra na imagem.
- **As correções de segurança do sistema:** o estágio final aplica as atualizações do Debian publicadas depois da imagem base. O custo: a imagem do mesmo commit muda com a data da construção.
- **Sem privilégios:** o processo roda com o usuário `app`, de UID fixo, e o código pertence ao `root`, só para leitura.
- **A saúde:** o `HEALTHCHECK` consulta a sonda `/health/ready`, com o Python da imagem, que não tem o `curl`.

O `.dockerignore` lista o que pode entrar no contexto da construção, e não o que sai: um arquivo novo na raiz, como o `.env`, fica de fora por padrão.

### Consequências

- Bom: a API roda igual em qualquer máquina com o Docker, e a imagem construída aqui é a que vai para a nuvem.
- Bom: cada imagem tem só as dependências do que roda, o que reduz o tamanho e o que a varredura confere.
- Bom: uma mudança no código reconstrói a imagem em segundos, com as dependências do cache.
- Ruim: a imagem do mesmo commit muda com a data da construção, pelas atualizações do sistema.
- Ruim: a API precisa do servidor do MLflow, que roda fora da imagem: até o ambiente local com o Compose, o container usa a rede da máquina.
