"""Transformadores das regras de limpeza e dos atributos derivados.

Cada transformador aplica uma regra às colunas que recebe, sem conhecer os
nomes delas: quem escolhe as colunas é o `ColumnTransformer` do modelo. Assim,
as regras viajam dentro do modelo, e a predição recebe o anúncio bruto.
"""

__all__ = ["InvalidToMissing", "TextCapitalizer", "HasText", "TextLength"]

from collections.abc import Sequence
from typing import Any, Self

import numpy as np
from numpy.typing import ArrayLike, NDArray
from sklearn.base import BaseEstimator, OneToOneFeatureMixin, TransformerMixin
from sklearn.utils import Tags
from sklearn.utils.validation import check_is_fitted, validate_data


class InvalidToMissing(OneToOneFeatureMixin, TransformerMixin, BaseEstimator):
    """Troca por ausentes os valores numéricos inválidos.

    São inválidos os negativos, os acima do máximo e os iguais ao
    valor-sentinela, quando os 2 são informados. Nenhuma linha é descartada,
    porque os demais atributos do anúncio continuam úteis.

    Args:
        maximum: o maior valor válido; sem ele, não há limite.
        sentinel: o valor que o sistema de origem usa para "não preenchido".

    Examples:
        >>> InvalidToMissing(maximum=10).fit_transform([[3], [-1], [12]]).ravel()
        array([ 3., nan, nan])
    """

    def __init__(
        self, maximum: float | None = None, sentinel: float | None = None
    ) -> None:
        """Guarda os parâmetros como recebidos: o scikit-learn os valida no ajuste."""
        self.maximum = maximum
        self.sentinel = sentinel

    def fit(self, X: ArrayLike, y: Any = None) -> Self:
        """Confere a entrada e guarda o número e os nomes das colunas."""
        validate_data(self, X, ensure_all_finite="allow-nan")
        return self

    def transform(self, X: ArrayLike) -> NDArray[np.float64]:
        """Devolve uma cópia da entrada, com os valores inválidos ausentes."""
        check_is_fitted(self)
        values: NDArray[np.float64] = validate_data(
            self, X, reset=False, ensure_all_finite="allow-nan", dtype=np.float64
        ).copy()
        invalid = values < 0
        if self.maximum is not None:
            invalid |= values > self.maximum
        if self.sentinel is not None:
            invalid |= values == self.sentinel
        values[invalid] = np.nan
        return values

    def __sklearn_tags__(self) -> Tags:
        """Aceita os ausentes na entrada: eles continuam ausentes."""
        tags = super().__sklearn_tags__()
        tags.input_tags.allow_nan = True
        return tags


class _TextTransformer(TransformerMixin, BaseEstimator):
    """A base dos transformadores de texto: aplica uma função a cada valor."""

    def fit(self, X: ArrayLike, y: Any = None) -> Self:
        """Confere a entrada e guarda o número e os nomes das colunas."""
        validate_data(self, X, dtype=None, ensure_all_finite=False)
        return self

    def _values(self, X: ArrayLike) -> NDArray[Any]:
        """Confere a entrada contra a do ajuste e a devolve como matriz."""
        check_is_fitted(self)
        values: NDArray[Any] = validate_data(
            self, X, reset=False, dtype=None, ensure_all_finite=False
        )
        return values

    def __sklearn_tags__(self) -> Tags:
        """Recebe texto, com ausentes."""
        tags = super().__sklearn_tags__()
        tags.input_tags.string = True
        tags.input_tags.allow_nan = True
        return tags


class TextCapitalizer(OneToOneFeatureMixin, _TextTransformer):
    """Normaliza a capitalização do texto: a primeira letra maiúscula, o resto não.

    Os valores que não são texto, como os ausentes, ficam como estão.

    Examples:
        >>> TextCapitalizer().fit_transform([["MEDIO"], ["grande"]]).ravel().tolist()
        ['Medio', 'Grande']
    """

    def transform(self, X: ArrayLike) -> NDArray[Any]:
        """Devolve o texto com a capitalização normalizada, no tipo da entrada."""
        values = self._values(X)
        capitalize = np.frompyfunc(
            lambda value: value.capitalize() if isinstance(value, str) else value, 1, 1
        )
        result: NDArray[Any] = capitalize(values).astype(values.dtype)
        return result


class _DerivedTextFeature(_TextTransformer):
    """Um atributo numérico por coluna de texto, com o nome da coluna e um prefixo."""

    # o prefixo do nome do atributo criado, na língua dos dados
    _prefix: str

    def get_feature_names_out(
        self, input_features: Sequence[str] | None = None
    ) -> NDArray[Any]:
        """Os nomes dos atributos criados: o prefixo e o nome da coluna de origem.

        Args:
            input_features: os nomes das colunas de entrada; sem eles, os do
                ajuste ou, na falta deles, `x0`, `x1`...

        Returns:
            Um nome por coluna de entrada.
        """
        check_is_fitted(self, "n_features_in_")
        names = getattr(self, "feature_names_in_", None)
        if input_features is None:
            input_features = (
                names
                if names is not None
                else [f"x{index}" for index in range(self.n_features_in_)]
            )
        return np.asarray(
            [f"{self._prefix}{name}" for name in input_features], dtype=object
        )


class HasText(_DerivedTextFeature):
    """Cria, para cada coluna de texto, o atributo `tem_<coluna>`: 1 se há texto.

    Um texto ausente, vazio ou só com espaços não conta.

    Examples:
        >>> HasText().fit_transform([["Rex"], [" "], [None]]).ravel()
        array([1., 0., 0.])
    """

    _prefix = "tem_"

    def transform(self, X: ArrayLike) -> NDArray[np.float64]:
        """Devolve 1 onde há texto e 0 onde não há."""
        has_text = np.frompyfunc(
            lambda value: isinstance(value, str) and value.strip() != "", 1, 1
        )
        result: NDArray[np.float64] = has_text(self._values(X)).astype(np.float64)
        return result


class TextLength(_DerivedTextFeature):
    """Cria, para cada coluna de texto, o atributo `tamanho_<coluna>`: os caracteres.

    Um texto ausente tem tamanho 0.

    Examples:
        >>> TextLength().fit_transform([["Dócil."], [None]]).ravel()
        array([6., 0.])
    """

    _prefix = "tamanho_"

    def transform(self, X: ArrayLike) -> NDArray[np.float64]:
        """Devolve o número de caracteres de cada texto."""
        length = np.frompyfunc(
            lambda value: len(value) if isinstance(value, str) else 0, 1, 1
        )
        result: NDArray[np.float64] = length(self._values(X)).astype(np.float64)
        return result
