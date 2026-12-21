"""O monitoramento do modelo: o registro das predições e a comparação com o treino."""

__all__ = ["RETRAIN_REQUESTED"]

# o começo da linha do comando `monitor` que pede o retreino: o fluxo de
# monitoramento a procura na saída; fica aqui, e não com a comparação, para o
# fluxo não importar o Evidently
RETRAIN_REQUESTED = "O monitoramento pede o retreino"
