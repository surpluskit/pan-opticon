from .base import Collector, MissingCredential
from .legiscan import LegiScanCollector
from .openleg import OpenLegCollector
from .socrata import SocrataCollector

COLLECTORS: dict[str, type[Collector]] = {
    "socrata": SocrataCollector,
    "openleg": OpenLegCollector,
    "legiscan": LegiScanCollector,
}

__all__ = ["COLLECTORS", "Collector", "MissingCredential"]
