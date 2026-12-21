"""Configuração do projeto, lida em camadas e validada."""

__all__ = [
    "PathsSettings",
    "LoggingSettings",
    "MlflowSettings",
    "ServingSettings",
    "TelemetrySettings",
    "PredictionsSettings",
    "Settings",
    "get_settings",
    "DummySettings",
    "LogisticRegressionSettings",
    "RandomForestSettings",
    "ExtraTreesSettings",
    "HistGradientBoostingSettings",
    "KNNSettings",
    "SVMSettings",
    "ModelSettings",
    "ExperimentSettings",
    "load_experiment",
    "SelectionSettings",
    "TuningSettings",
    "DriftMethodSettings",
    "MonitoringSettings",
]

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    FilePath,
    SecretStr,
    field_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

# Raiz do repositório, na instalação de desenvolvimento (src/pet_adoption/config.py).
_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class PathsSettings(BaseModel):
    """Caminhos usados pelo pipeline, obrigatórios: vêm de `configs/base.yaml`."""

    # os dados vêm do DVC, e não do Git: o arquivo é conferido na leitura, e
    # os comandos que não leem os dados funcionam sem ele
    data: Path
    prepared: Path
    model: Path
    quarantine: Path
    experiment: FilePath
    # a zona de chegada dos lotes novos: uma pasta local ou, na nuvem, um
    # endereço como gs://<bucket>/incoming, que não é um caminho desta máquina
    incoming: str

    @field_validator(
        "data", "prepared", "model", "quarantine", "experiment", mode="before"
    )
    @classmethod
    def resolve_from_root(cls, value: str | Path) -> Path:
        """Interpreta os caminhos relativos a partir da raiz do repositório."""
        path = Path(value)
        return path if path.is_absolute() else _PROJECT_ROOT / path

    @field_validator("incoming", mode="before")
    @classmethod
    def resolve_local_from_root(cls, value: str | Path) -> str:
        """Interpreta a pasta local relativa a partir da raiz do repositório."""
        if "://" in str(value):
            return str(value)
        path = Path(value)
        return str(path if path.is_absolute() else _PROJECT_ROOT / path)


class LoggingSettings(BaseModel):
    """Registros do programa, obrigatórios: vêm de `configs/base.yaml`."""

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    # console: legível no terminal; json: uma linha por evento, para máquinas
    format: Literal["console", "json"]
    # o arquivo dos registros, além da saída de erro, sempre em JSON; sem ele
    # (null), só a saída de erro
    file: Path | None
    # o tamanho, em bytes, a partir do qual o arquivo roda: ele passa a ser o
    # primeiro dos antigos, e um novo começa
    max_bytes: int = Field(gt=0)
    # quantos arquivos antigos ficam guardados; o mais velho é apagado
    backups: int = Field(ge=1)

    @field_validator("file", mode="before")
    @classmethod
    def resolve_from_root(cls, value: str | Path | None) -> Path | None:
        """Interpreta o caminho relativo a partir da raiz do repositório."""
        if value is None:
            return None
        path = Path(value)
        return path if path.is_absolute() else _PROJECT_ROOT / path


class MlflowSettings(BaseModel):
    """Servidor do MLflow, obrigatório: vem de `configs/base.yaml`."""

    # o endereço do servidor que guarda as execuções e o registro de modelos
    tracking_uri: str
    # o experimento que agrupa as execuções do pipeline
    experiment: str
    # o experimento que agrupa as buscas de hiperparâmetros
    tuning_experiment: str
    # o nome do modelo no registro, com as versões e os aliases
    model_name: str
    # o experimento que agrupa as execuções do monitoramento
    monitoring_experiment: str


class ServingSettings(BaseModel):
    """API de predição, obrigatória: vem de `configs/base.yaml`."""

    # a partir desta probabilidade, a API prevê a adoção em até 30 dias
    threshold: float = Field(ge=0, le=1)


class TelemetrySettings(BaseModel):
    """Métricas da API, obrigatórias: vêm de `configs/base.yaml`."""

    # o receptor OTLP que recebe as métricas, como o do Prometheus; sem ele
    # (null), a API não mede nem envia nada
    endpoint: AnyHttpUrl | None
    # o intervalo, em segundos, entre um envio e o seguinte
    export_interval: float = Field(gt=0)


class PredictionsSettings(BaseModel):
    """O registro das predições, obrigatório: vem de `configs/base.yaml`."""

    # o endereço do banco das predições, como postgresql+psycopg://...: um
    # segredo, porque leva a senha, lido do .env ou do ambiente; sem ele (null),
    # a API não registra nada
    database_url: SecretStr | None
    # os segundos que a API espera o banco, na conexão e em cada gravação: o
    # banco lento não segura a predição
    timeout: float = Field(gt=0)


class Settings(BaseSettings):
    """Configuração do `pet-adoption`.

    As fontes, da mais forte para a mais fraca: variáveis de ambiente, o
    arquivo `.env`, o arquivo `configs/base.yaml` e os valores padrão.
    """

    model_config = SettingsConfigDict(
        env_prefix="PET_ADOPTION_",
        env_nested_delimiter="__",
        env_file=_PROJECT_ROOT / ".env",
        dotenv_filtering="match_prefix",
        yaml_file=_PROJECT_ROOT / "configs" / "base.yaml",
    )

    paths: PathsSettings
    logging: LoggingSettings
    mlflow: MlflowSettings
    serving: ServingSettings
    telemetry: TelemetrySettings
    predictions: PredictionsSettings
    # Chave de acesso à API de predição: um segredo, lido do .env ou do ambiente,
    # nunca do arquivo versionado. Reservada para a API, ainda não usada.
    api_key: SecretStr | None = None

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define a ordem das fontes: a primeira da lista vence."""
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(settings_cls),
        )


@lru_cache
def get_settings() -> Settings:
    """Lê a configuração uma vez só e devolve sempre a mesma instância."""
    return Settings()


class DummySettings(BaseModel):
    """A referência mínima: responde sem olhar os atributos do anúncio."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["dummy"]
    strategy: Literal["most_frequent", "prior", "stratified", "uniform"]


class LogisticRegressionSettings(BaseModel):
    """A regressão logística, o modelo escolhido no notebook."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["logistic_regression"]
    C: float = Field(gt=0)
    max_iter: int = Field(ge=1)


class RandomForestSettings(BaseModel):
    """A floresta aleatória."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["random_forest"]
    n_estimators: int = Field(ge=1)
    min_samples_leaf: int = Field(ge=1)
    max_depth: int | None = Field(ge=1)


class ExtraTreesSettings(BaseModel):
    """As árvores extremamente aleatórias (*Extra Trees*)."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["extra_trees"]
    n_estimators: int = Field(ge=1)
    min_samples_leaf: int = Field(ge=1)
    max_depth: int | None = Field(ge=1)


class HistGradientBoostingSettings(BaseModel):
    """O *gradient boosting* por histograma."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["hist_gradient_boosting"]
    learning_rate: float = Field(gt=0, le=1)
    max_iter: int = Field(ge=1)
    min_samples_leaf: int = Field(ge=1)


class KNNSettings(BaseModel):
    """Os vizinhos mais próximos (KNN)."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["knn"]
    n_neighbors: int = Field(ge=1)
    weights: Literal["uniform", "distance"]


class SVMSettings(BaseModel):
    """O SVM com kernel RBF, calibrado para dar probabilidades."""

    model_config = ConfigDict(extra="forbid")

    name: Literal["svm"]
    C: float = Field(gt=0)
    gamma: float = Field(gt=0)


# o campo name diz qual classe valida o resto dos hiperparâmetros
ModelSettings = Annotated[
    DummySettings
    | LogisticRegressionSettings
    | RandomForestSettings
    | ExtraTreesSettings
    | HistGradientBoostingSettings
    | KNNSettings
    | SVMSettings,
    Field(discriminator="name"),
]


class ExperimentSettings(BaseSettings):
    """Configuração de um experimento de treino: o modelo e a semente.

    O experimento muda o resultado do treino, e por isso só tem 2 fontes, da
    mais forte para a mais fraca: os argumentos da classe e o arquivo do
    experimento. O `.env` e as variáveis de ambiente não entram.
    """

    seed: int = Field(ge=0)
    model: ModelSettings

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define as fontes: os argumentos da classe vencem o arquivo."""
        return (init_settings, YamlConfigSettingsSource(settings_cls))


def load_experiment(
    path: Path, overrides: dict[str, Any] | None = None
) -> ExperimentSettings:
    """Lê o experimento de um arquivo YAML, aplica as sobrescritas e o valida.

    Args:
        path: caminho do arquivo do experimento.
        overrides: valores que vencem os do arquivo, aninhados como nele; os
            que não aparecem continuam os do arquivo.

    Returns:
        A configuração do experimento.

    Raises:
        FileNotFoundError: se o arquivo não existir.
    """
    # a fonte YAML ignora um arquivo que não existe: sem esta conferência, o
    # erro seria o de campos obrigatórios ausentes
    if not path.is_file():
        raise FileNotFoundError(f"Arquivo do experimento não encontrado: {path}")

    # o arquivo YAML é escolhido na execução, mas a classe só lê o do seu
    # model_config: uma subclasse aponta para o arquivo escolhido
    class ExperimentFromFile(ExperimentSettings):
        model_config = SettingsConfigDict(yaml_file=path, title="ExperimentSettings")

    return ExperimentFromFile(**(overrides or {}))


class SelectionSettings(BaseSettings):
    """A regra de seleção, definida antes de ver os resultados.

    Os modelos são comparados pela validação cruzada no conjunto de treino: a
    média da métrica decide quando a diferença passa de um desvio padrão e,
    dentro dele, o menor *Brier score*. A regra muda o resultado e, como o
    experimento, só vem do arquivo `configs/selection.yaml` e dos argumentos.
    """

    model_config = SettingsConfigDict(
        yaml_file=_PROJECT_ROOT / "configs" / "selection.yaml"
    )

    metric: Literal["roc_auc", "average_precision"]
    folds: int = Field(ge=2)
    seed: int = Field(ge=0)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define as fontes: os argumentos da classe vencem o arquivo."""
        return (init_settings, YamlConfigSettingsSource(settings_cls))


class TuningSettings(BaseSettings):
    """A busca de hiperparâmetros: os algoritmos candidatos e o estudo do Optuna.

    Como o experimento e a regra de seleção, só vem do arquivo
    `configs/tuning.yaml` e dos argumentos. A métrica, as dobras e a semente
    das dobras vêm da regra de seleção, a mesma da promoção.
    """

    model_config = SettingsConfigDict(
        yaml_file=_PROJECT_ROOT / "configs" / "tuning.yaml"
    )

    models: list[
        Literal[
            "logistic_regression",
            "random_forest",
            "extra_trees",
            "hist_gradient_boosting",
            "knn",
            "svm",
        ]
    ] = Field(min_length=1)
    trials: int = Field(ge=1)
    seed: int = Field(ge=0)
    study: str
    storage: Path
    output: Path

    @field_validator("storage", "output", mode="before")
    @classmethod
    def resolve_from_root(cls, value: str | Path) -> Path:
        """Interpreta os caminhos relativos a partir da raiz do repositório."""
        path = Path(value)
        return path if path.is_absolute() else _PROJECT_ROOT / path

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define as fontes: os argumentos da classe vencem o arquivo."""
        return (init_settings, YamlConfigSettingsSource(settings_cls))


class DriftMethodSettings(BaseModel):
    """O método que mede o *drift* de um tipo de coluna e o limiar dele."""

    model_config = ConfigDict(extra="forbid")

    # as distâncias, e não os testes estatísticos: o resultado não muda com o
    # tamanho da janela, e o limiar fica na escala da distância
    method: Literal["wasserstein", "jensenshannon", "psi", "hellinger"]
    # a partir desta distância, a coluna tem drift
    threshold: float = Field(gt=0)


class MonitoringSettings(BaseSettings):
    """As regras do monitoramento: os métodos, os limiares, a janela e os segmentos.

    O monitoramento compara as predições de cada janela com a referência, os
    dados de treino do modelo que as fez, e pede o retreino quando a evidência
    passa dos limiares. As regras mudam a decisão e, como a regra de seleção,
    só vêm do arquivo `configs/monitoring.yaml` e dos argumentos.
    """

    model_config = SettingsConfigDict(
        yaml_file=_PROJECT_ROOT / "configs" / "monitoring.yaml"
    )

    window_days: int = Field(ge=1)
    min_listings: int = Field(ge=1)
    min_labeled: int = Field(ge=1)
    numerical: DriftMethodSettings
    categorical: DriftMethodSettings
    drift_share: float = Field(gt=0, le=1)
    max_roc_auc_drop: float = Field(ge=0, le=1)
    max_calibration_gap: float = Field(gt=0, le=1)
    segments: list[Literal["porte", "tipo", "sexo"]]

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Define as fontes: os argumentos da classe vencem o arquivo."""
        return (init_settings, YamlConfigSettingsSource(settings_cls))
