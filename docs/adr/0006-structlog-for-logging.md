---
status: aceita
date: 2026-10-26
---

# structlog para os registros

## Contexto e problema

O pacote e a linha de comando contavam o que acontecia com mensagens soltas no terminal, sem nível, sem hora e sem contexto, misturadas ao resultado dos comandos. Como registrar os eventos de um jeito que uma máquina consiga filtrar e que uma pessoa consiga ler?

## Opções consideradas

- O módulo `logging` da biblioteca padrão, com o python-json-logger para o JSON.
- Loguru.
- structlog.

## Decisão

structlog. Os módulos do pacote só registram eventos; a linha de comando configura os registros ao começar, com o nível e o formato da configuração: legível no terminal ou JSON, uma linha por evento. Os eventos do módulo `logging`, usado pelas dependências, passam pelos mesmos processadores e saem no mesmo formato. Os registros vão para a saída de erro; a saída padrão fica para o resultado dos comandos, como as métricas da avaliação.

### Consequências

- Bom: o formato muda pela configuração, sem mudar o código.
- Bom: cada evento traz o comando e um identificador da execução, que correlacionam os eventos.
- Ruim: a configuração do structlog com o módulo `logging` é mais longa que a de um logger pronto.
