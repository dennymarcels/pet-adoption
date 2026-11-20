---
status: aceita
date: 2026-11-20
---

# DVC para o versionamento dos dados

## Contexto e problema

A base de anúncios estava versionada no Git, como o código. A cada extração nova, o Git guardaria mais uma cópia inteira do CSV no histórico, que cresce para sempre, e o `diff` de um CSV ou de um modelo não diz nada de útil. E nada liga um modelo à versão dos dados que o treinou. Como versionar os dados e o que é gerado a partir deles sem pesar o repositório, e saber com que dados cada modelo foi treinado?

## Opções consideradas

- Git LFS.
- lakeFS.
- Delta Lake.
- DVC.

## Decisão

DVC. Ele funciona sobre o Git, sem servidor: o Git guarda um arquivo pequeno com o hash de cada versão dos dados, e o conteúdo fica no cache do DVC e num remoto, com comandos análogos aos do Git (`dvc push`, `dvc pull`, `dvc checkout`). O remoto começa numa pasta ao lado do repositório e passa para um bucket na nuvem só pela configuração. O DVC também declara o pipeline, com as etapas que executam os comandos do pacote e o registro da versão dos dados, do código e dos parâmetros que gerou cada saída: é o que liga o modelo aos dados. As métricas, os gráficos e os experimentos do DVC não são usados: o histórico dos experimentos fica com uma ferramenta própria. O Git LFS é integrado ao Git e ao GitHub, mas não tem pipeline nem cache de etapas, e guarda os arquivos no servidor Git, com cota; o lakeFS e o Delta Lake são voltados a *data lakes*, com um servidor próprio ou um formato de tabela, excessivos para um CSV de alguns milhares de anúncios.

### Consequências

- Bom: o repositório fica leve, e cada versão dos dados volta com o `dvc checkout`, a partir de qualquer commit ou tag.
- Bom: o mesmo conteúdo não se repete no cache nem no remoto.
- Ruim: depois de clonar, os dados precisam do `dvc pull`, e quem muda os dados precisa do `dvc push`, além do `git push`.
- Ruim: enquanto o remoto for local, a integração contínua não tem os dados: os testes não podem depender deles.
