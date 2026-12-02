---
status: aceita
date: 2026-12-02
---

# Os recursos no Google Cloud e o registro de modelos na nuvem

## Contexto e problema

O projeto vai para a produção no Google Cloud: a API e o Gerador de Anúncios rodam no Cloud Run, a partir das imagens do ADR 0017. A API carrega o modelo `@champion` do registro do MLflow ao subir (ADR 0014) e não sobe sem ele, mas o servidor do MLflow só existe na máquina de quem desenvolve (ADR 0018). Antes do primeiro deploy, o projeto precisa, na nuvem, de um registro de imagens, de identidades para os serviços e para o GitHub Actions, e de um registro de modelos que a API alcance. Como criar esses recursos de um jeito repetível e documentado, e como servir o registro de modelos na nuvem só a quem pode usá-lo?

## Opções consideradas

Para criar os recursos:
- Um script com a CLI `gcloud`, versionado e comentado.
- O console, à mão, com um passo a passo no README.
- O Terraform, já agora.

Para o registro de modelos na nuvem:
- O servidor do MLflow no Cloud Run, com o banco no Cloud SQL e os artefatos num bucket, com a autenticação por usuário e senha do próprio MLflow.
- O mesmo desenho, restrito pelo IAM do Google Cloud.
- Nenhum servidor: o arquivo do modelo dentro da imagem da API.

## Decisão

**Os recursos nascem do `infra/gcloud/bootstrap.sh`,** rodado uma vez por quem implanta, com o projeto e o repositório do GitHub em variáveis de ambiente, sem nenhum valor pessoal no repositório. O script registra o que o console esconderia e é o passo antes da infraestrutura como código: ele não sabe o que já existe (um recurso repetido faz o comando falhar), e o Capítulo 5.3 o troca pelo Terraform. O Terraform agora juntaria 2 assuntos novos no mesmo passo.

**A região é a `southamerica-east1` (São Paulo),** a mais perto de quem usa a aplicação e com os dados no país, ao custo de uma cota gratuita menor e de preços um pouco maiores que os das regiões dos Estados Unidos. Ela é uma variável do script (`REGION`) e do ambiente do GitHub.

O que o script cria:
- **O repositório Docker `pet-adoption` no Artifact Registry,** com as etiquetas imutáveis (uma versão publicada não muda) e uma política de limpeza que guarda as 5 versões mais recentes de cada imagem (`infra/gcloud/cleanup-policy.json`).
- **Uma conta de serviço por serviço** (a API, a interface e o MLflow), cada uma só com os papéis de que precisa, no lugar da conta padrão do Compute Engine, que é Editora do projeto.
- **A federação de identidade do GitHub (Workload Identity Federation),** com a condição que só aceita o token do repositório do projeto: o GitHub Actions implanta sem uma chave guardada. Os papéis vão direto para o repositório, sem uma conta de serviço no meio: implantar no Cloud Run, publicar no repositório das imagens e usar as contas da API e da interface.
- **O registro de modelos pelo desenho do guia oficial do MLflow:** o servidor no Cloud Run, sem estado; os metadados num PostgreSQL do Cloud SQL, na menor máquina; os artefatos num bucket privado, pelo próprio servidor (quem usa o registro não precisa de acesso ao bucket); o endereço do banco, com a senha gerada pelo script, no Secret Manager. O servidor usa a imagem oficial `-full`, na versão do `uv.lock`, copiada para o repositório do projeto (o Cloud Run não implanta imagens do GitHub), com um processo só, que cabe em 2 GiB, sem as tarefas de GenAI, que o projeto não usa, e aceita só os próprios endereços no cabeçalho `Host`.
- **Os serviços da API e do Gerador de Anúncios, públicos,** com a imagem de exemplo do Google: tornar um serviço público pede o papel de administrador do Cloud Run, que o GitHub Actions não recebe (com ele, poderia mudar as permissões de qualquer serviço do projeto); cada deploy só troca a imagem e a configuração.
- **O registro com usuário e senha, pela autenticação do próprio MLflow** (o app `basic-auth`): o servidor fica na internet, e a interface e a API pedem o login. Os usuários ficam numa base própria, no mesmo Cloud SQL; quem não é administrador só lê. O administrador, `admin`, é quem desenvolve: abre a interface no navegador e treina e promove desta máquina, com o endereço do servidor e as variáveis `MLFLOW_TRACKING_USERNAME` e `MLFLOW_TRACKING_PASSWORD`, que o cliente do MLflow lê. A API entra com um usuário só de leitura, `pet-adoption-api`, criado pelo script. As senhas, geradas pelo script, a configuração da autenticação e a chave da proteção contra CSRF ficam no Secret Manager, e cada conta de serviço lê só os seus segredos.

O IAM barraria a chamada antes de chegar ao MLflow, sem nenhuma senha guardada, mas o acesso desta máquina pediria o proxy do `gcloud`, e a API, um token de identidade do Google, com código do provedor no pacote; com o usuário e a senha, o projeto usa o registro como qualquer servidor do MLflow, em qualquer nuvem. O modelo dentro da imagem desfaria o registro como a origem do modelo em produção (ADR 0014) e só adiaria o servidor, que o treino na nuvem também vai usar.

### Consequências

- Bom: os recursos estão descritos num arquivo versionado, que outra pessoa roda num projeto novo.
- Bom: nenhuma chave de conta de serviço existe; o GitHub Actions entra com um token que vale por uma execução.
- Bom: o registro de modelos na nuvem é o mesmo MLflow, com o mesmo cliente, aberto no navegador de qualquer lugar, e o pacote não depende do provedor para chegar a ele.
- Ruim: o script roda uma vez só; uma mudança num recurso já criado é feita à mão, até o Terraform.
- Ruim: o Cloud SQL é cobrado mesmo sem uso, pelo tempo ligado e pelo disco.
- Ruim: o servidor fica exposto à internet, protegido só pela senha: a tela de login não limita as tentativas, e o MLflow ainda chama a autenticação de experimental. As senhas longas e geradas, e a troca dela se vazar, são a defesa.
- Ruim: 5 segredos no Secret Manager, no lugar de 1.
