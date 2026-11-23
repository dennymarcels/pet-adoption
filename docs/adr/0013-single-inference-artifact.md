---
status: aceita
date: 2026-11-23
---

# Um único artefato de inferência

## Contexto e problema

As regras de limpeza (os valores inválidos que viram ausentes, o porte normalizado) e os atributos derivados do nome e da descrição rodavam fora do modelo: no comando `prepare`, antes do treino, e, repetidos à mão, na predição. Qualquer mudança numa das cópias, e não na outra, faz o modelo receber na predição dados diferentes dos do treino (*training-serving skew*). O modelo era gravado com o `joblib`, que, como o `pickle`, executa código ao ler um arquivo, e a entrada da predição não estava definida. Como entregar um artefato que receba o anúncio como ele é publicado, aplique as mesmas regras do treino e seja lido com segurança?

## Opções consideradas

- As regras no `prepare` e, repetidas, na predição, como estava.
- As regras dentro do `Pipeline` do scikit-learn, com o `FunctionTransformer` e as funções de limpeza.
- As regras dentro do `Pipeline`, como transformadores próprios, genéricos, aplicados às colunas pelo `ColumnTransformer`.
- Para a gravação: o `pickle`, o `joblib`, o `cloudpickle`, o ONNX e o `skops`.

## Decisão

As regras dentro do `Pipeline`, como o primeiro passo, com transformadores próprios e genéricos, um por regra (`InvalidToMissing`, `TextCapitalizer`, `HasText` e `TextLength`, em `features/transformers.py`), com os limites de `data/domain.py` como parâmetros. O `ColumnTransformer` escolhe as colunas de cada regra e descarta as que estão fora do contrato de entrada (`INPUT_COLUMNS`, em `features/columns.py`): os campos que existem na publicação do anúncio, sem a identificação, o alvo e `dias_desde_listagem`, que só se conhece depois. O `prepare` só valida os anúncios e cria o alvo, e o schema da saída da limpeza passa a ser conferido nos testes. Os transformadores passam nas conferências oficiais do scikit-learn (`parametrize_with_checks`). O `FunctionTransformer` é a solução pronta da biblioteca, mas as regras ficariam em funções presas aos nomes das colunas, sem as conferências oficiais; um transformador preso aos nomes falha a maior parte delas.

O modelo é gravado com o `skops`, o formato que o MLflow já usa para o scikit-learn, na saída do treino e no registro, e lido só com a lista de tipos confiáveis do projeto (`TRUSTED_TYPES`, em `models/persist.py`), que cresce com cada tipo novo. O `pickle`, o `joblib` e o `cloudpickle` executam código na leitura; o ONNX serve a outras linguagens, mas os transformadores próprios pediriam conversores próprios, e quem consome o modelo é Python.

### Consequências

- Bom: o treino e a predição aplicam as mesmas regras, num lugar só, e a predição recebe o anúncio bruto.
- Bom: um arquivo com um tipo fora da lista é recusado antes de qualquer código dele rodar.
- Ruim: o modelo depende do código do pacote: a leitura precisa do `pet_adoption` instalado, numa versão com os mesmos transformadores.
- Ruim: o `skops` não grava o mesmo arquivo duas vezes, e o hash do modelo no `dvc.lock` muda a cada treino, mesmo com o mesmo modelo.
