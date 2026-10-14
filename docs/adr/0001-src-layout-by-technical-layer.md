---
status: aceita
date: 2026-10-14
---

# Pacote em src-layout, organizado por camada técnica

## Contexto e problema

O projeto nasceu como um notebook solto na raiz do repositório. Para virar um produto, ele precisa de um lugar para o código instalável, separado dos notebooks, dos dados e dos testes. Onde fica o pacote, e como ele se divide por dentro?

## Opções consideradas

- *flat-layout*: o pacote na raiz do repositório.
- *src-layout*: o pacote dentro de `src/`.
- Organização por camada técnica (`data`, `features`, `models`, `serving`).
- Organização por domínio (uma área do negócio por subpacote).

## Decisão

*src-layout*, com o pacote organizado por camada técnica. No *src-layout*, o pacote só pode ser importado depois de instalado, e os testes rodam contra o mesmo pacote que os usuários recebem. A organização por camada técnica atende a um projeto de domínio único.

### Consequências

- Bom: um defeito de empacotamento aparece nos testes, e não na máquina de quem instala.
- Ruim: é preciso instalar o pacote para usá-lo durante o desenvolvimento.
