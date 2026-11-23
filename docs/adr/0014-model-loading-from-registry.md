---
status: aceita
date: 2026-11-23
---

# O carregamento do modelo só pelo registro, com a conferência do hash

## Contexto e problema

A predição lia o modelo de um arquivo local, o `artifacts/model.skops`, e a API do próximo capítulo vai precisar do mesmo modelo. Um arquivo local pode ser qualquer versão, de qualquer treino, e nada confere se ele é o que foi aprovado. O MLflow lê o modelo do registro, mas não confere a integridade do arquivo, e a lista de tipos confiáveis que ele usa vem do próprio artefato: quem troca o arquivo troca também a lista. Como a predição deve obter o modelo, de um jeito só, para a linha de comando e a API, e com a certeza de que ele é o aprovado e não foi alterado?

## Opções consideradas

- O `mlflow.sklearn.load_model` do `models:/pet-adoption@champion`, sem conferência.
- A conferência do hash, com a leitura pelo `mlflow.sklearn.load_model` do arquivo baixado.
- A conferência do hash, com a leitura pelo `skops` e a lista de tipos confiáveis do código.

## Decisão

A conferência do hash, com a leitura pelo `skops` e a lista do código. A etapa `evaluate` grava na versão registrada o SHA-256 do arquivo do modelo, como o servidor o guardou, e a versão do pacote. A interface de inferência (`serving/inference.py`, reexportada pelo pacote) resolve o alias `@champion`, baixa o arquivo, confere o hash e só então o lê, com a lista `TRUSTED_TYPES`; um artefato alterado ou uma versão sem o hash são recusados com uma mensagem clara. O carregamento é ansioso: uma função explícita, chamada uma vez pela linha de comando e, na API, na inicialização, para um erro aparecer logo, e não na primeira predição; o carregamento preguiçoso, na primeira predição, adiaria o erro. O comando `predict` só usa essa interface.

A promoção passa a comparar as assinaturas de entrada: um candidato que recebe outra entrada substitui o campeão sem a regra de seleção, porque o campeão não serve a quem já envia a entrada nova; os testes do modelo, que rodam antes, continuam como piso.

### Consequências

- Bom: a linha de comando e a API usam o mesmo modelo, o aprovado, pelo mesmo caminho.
- Bom: um arquivo trocado ou corrompido no armazenamento é recusado antes de ser lido.
- Ruim: o hash não protege de quem pode mudar também o registro, que altera o arquivo e a tag juntos: para isso, seria preciso assinar o artefato.
- Ruim: a predição precisa do servidor do MLflow ligado.
