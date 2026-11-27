"""Connector kaydı: her connector connector_type değeriyle REGISTRY'de bulunur."""

REGISTRY: dict[str, type] = {}


def register(cls: type) -> type:
    REGISTRY[cls.connector_type] = cls
    return cls


def get_connector(connector_type: str):
    cls = REGISTRY.get(connector_type)
    return cls() if cls is not None else None


from jobwatch.connectors import (  # noqa: F401  (kayıt için)
    garanti,
    hrpeak,
    ibtech,
    icims,
    isbank,
    jooble,
    kariyernet,
    katilbize,
    lever,
    linkedin,
    null,
    oracle_hcm,
    pagehash,
    phenom,
    secretcv,
    workday,
)
