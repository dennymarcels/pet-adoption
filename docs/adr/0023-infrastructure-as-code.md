---
status: aceita
date: 2026-12-12
---

# A infraestrutura de produção no Terraform

## Contexto e problema

Os recursos de produção no Google Cloud nasceram de scripts `gcloud` (ADRs 0019 e 0022), que só servem a um projeto novo: eles não são idempotentes, não sabem o que já existe e não mostram o que vai mudar antes de mudar. Uma mudança na infraestrutura é um comando rodado à mão, sem revisão nem registro, e recriar a produção depende de alguém repetir os passos. Como descrever a infraestrutura num formato que se revisa, se aplica de novo sem efeito colateral e recria o ambiente a partir do repositório, sem recriar o que já existe?

## Opções consideradas

- O Terraform, com o provedor do Google.
- O OpenTofu, o fork aberto do Terraform, compatível com ele.
- O Pulumi, com a infraestrutura em Python.
- As ferramentas de um provedor só, como o Infrastructure Manager do Google.
- Os scripts `gcloud`, como estão.

## Decisão

**O Terraform 1.16.5, com o provedor `hashicorp/google`,** em `infra/terraform/`: um módulo por parte do sistema (as APIs, a rede privada, a federação de identidade, o registro das imagens, o registro de modelos, o orquestrador e a aplicação), em `modules/`, e um diretório por ambiente, em `environments/`, que chama os módulos com as variáveis dele.

- **O estado** fica num bucket do Cloud Storage do projeto, com o bloqueio e o versionamento de objetos, criado uma vez por um comando `gcloud`, antes do Terraform. Os valores de cada pessoa (o projeto, a região, o repositório do GitHub e o bucket do estado) ficam fora dos arquivos versionados: no `terraform.tfvars`, que o Git ignora, e no `init`.
- **As versões ficam travadas:** a do Terraform no `required_version`, as dos provedores no `required_providers` e no `.terraform.lock.hcl`, com os *hashes* do Linux, do macOS e do Windows.
- **As senhas** são geradas por um `random_password` efêmero e gravadas pelos argumentos só de escrita (`password_wo` e `secret_data_wo`): nenhuma senha passa pelo plano nem pelo estado. Trocar uma senha é subir o número da versão dela.
- **Cada atributo tem um dono só:** o Terraform cria os serviços da API e do Gerador de Anúncios, com a conta, o acesso público e o teto de instâncias, e ignora o que o workflow Deploy muda a cada versão (a imagem, as variáveis, as sondas, a memória, a revisão e o tráfego). O servidor do MLflow e o servidor e o *worker* do Prefect, ligados sempre, são inteiros do Terraform.
- **O que não é infraestrutura fica fora do Terraform:** os usuários do MLflow, o valor do token do GitHub e o *work pool* do Prefect, criados e acertados pelo `infra/configure.sh`, depois do `apply`; a construção das imagens, a dos treinos inclusive, e a implantação do fluxo de treino, com a imagem dos treinos de cada versão, no GitHub Actions.
- **A imagem do MLflow** vem do registro do GitHub por um repositório remoto do Artifact Registry, que a guarda, sem cópia à mão.
- **2 ambientes, em 2 projetos:** o staging (`environments/staging/`), com a API e o Gerador de Anúncios, recebe cada versão antes da produção. Ele usa as imagens e o modelo da produção, cuja leitura a produção concede, e não tem banco, MLflow nem orquestrador próprios: o modelo conferido no staging é o mesmo que a produção serve. Um projeto por ambiente separa as permissões e a fatura; o staging é aplicado antes da produção, sem aprovação, com uma conta do `apply` só dele, que não alcança a produção.
- **O banco fica só na rede privada,** sem endereço na internet: o Cloud SQL ganha um endereço da rede do projeto pelo acesso privado aos serviços, e o MLflow e o servidor do Prefect, os únicos que falam com ele, saem do Cloud Run para a rede direto da instância, sem conector. Uma sessão parada no meio de uma transação é encerrada depois de 1 minuto, para que uma instância derrubada não deixe linhas travadas.
- **O banco e os modelos têm cópias:** o Cloud SQL, com o registro de modelos e o estado do Prefect, faz uma cópia de segurança por dia, guardada por 7 dias, com a recuperação a qualquer ponto desses 7 dias; o bucket dos artefatos guarda por 30 dias a versão anterior de um modelo apagado ou sobrescrito.
- **A proteção contra exclusão** fica ligada no banco e nos serviços, e o bucket dos artefatos não é apagado com os objetos dentro: destruir um deles pede desligar a proteção antes, num `apply`.
- **Os recursos que o script criou** entram no estado pelos blocos `import`, aplicados uma vez e retirados no pull request seguinte. As senhas que o script gerou são trocadas na importação, porque importar uma versão de segredo traria o valor dela para o estado.
- **A infraestrutura muda só por pull request:** o plano, com o resumo comentado, em cada pull request, e o `apply` daquele plano depois da integração, com a aprovação do ambiente `infrastructure`, no GitHub Actions; na máquina, só o primeiro `apply` de um projeto novo.
- **Cada execução do GitHub Actions entra com o acesso dela:** a federação de identidade dá o plano (uma conta que só lê) ao workflow do Terraform; o `apply` (uma conta que administra cada serviço, sem o papel de dono) só ao job dele, na `main`, no ambiente `infrastructure`; o deploy só ao workflow Deploy, nas tags de versão e no botão; nenhum acesso aos outros workflows e branches.
- **As configurações são varridas** pelo Trivy (o Terraform e os Dockerfiles), na integração contínua, que reprova os achados altos e críticos, com as exceções no `.trivyignore`, cada uma com o motivo e a data para rever. Os achados médios e baixos que ficam estão aceitos aqui, com o motivo:
  - os registros das conexões, das desconexões, das esperas de bloqueio, dos *checkpoints* e dos arquivos temporários do PostgreSQL, e os registros de fluxo da sub-rede: o volume e o custo dos registros, sem uma investigação que os use; ligados quando o projeto precisar auditar os acessos;
  - o versionamento do bucket dos dados: o DVC guarda cada arquivo pelo conteúdo, e um dado novo nunca sobrescreve outro;
  - as chaves de criptografia próprias nos buckets: as chaves do Google cifram os dados, e o projeto não tem uma exigência de conformidade que peça as próprias;
  - o `HEALTHCHECK` na imagem dos treinos: ela roda um job, que termina, e não um serviço.
  - o uso de qualquer conta de serviço do projeto pela conta do `apply`: ela já administra as políticas do projeto e pode se dar qualquer papel; restringir esse não a enfraquece, e a proteção dela é só o job aprovado do `apply` recebê-la.
- **O código é testado** sem a nuvem, por testes de plano (`terraform test`) com o provedor do Google simulado, nos módulos, e formatado pelo `terraform fmt`, num hook do pre-commit.

Este registro substitui os ADRs 0019 e 0022 na forma de criar os recursos; os recursos e o desenho continuam os deles. O OpenTofu é uma troca possível sem mudar o código, enquanto o projeto não usar o que só um dos 2 tem; o Pulumi traria a linguagem do projeto, ao custo de um programa no lugar de uma descrição; as ferramentas de um provedor só prendem a infraestrutura a uma nuvem.

### Consequências

- Bom: a infraestrutura inteira está no repositório, e o plano mostra o que cada mudança faz na nuvem antes de ela acontecer.
- Bom: aplicar de novo não muda nada, e o mesmo código recria o ambiente num projeto novo.
- Bom: nenhuma senha fica no estado nem nos arquivos versionados.
- Ruim: o estado é mais uma peça a proteger e a manter: quem lê o bucket do estado vê os nomes e a configuração de todos os recursos.
- Ruim: o que outra ferramenta muda de propósito precisa ser ignorado no código, e um atributo esquecido vira uma diferença a cada plano.
- Ruim: um projeto novo ainda pede 2 passos à mão, fora do Terraform: o bucket do estado, antes, e o `infra/configure.sh`, depois.
