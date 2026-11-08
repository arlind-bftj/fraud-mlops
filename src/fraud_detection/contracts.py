"""Contrat minimal des labels différés, indépendant du fournisseur de données."""

from dataclasses import dataclass
from datetime import datetime


def _require_timezone(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Les dates doivent contenir un fuseau horaire")


@dataclass(frozen=True)
class ConfirmedLabel:
    transaction_id: str
    event_time: datetime
    label_available_at: datetime
    label: int

    def __post_init__(self) -> None:
        if not self.transaction_id:
            raise ValueError("transaction_id est obligatoire")
        if type(self.label) is not int or self.label not in (0, 1):
            raise ValueError("label doit être 0 ou 1")
        _require_timezone(self.event_time)
        _require_timezone(self.label_available_at)
        if self.label_available_at < self.event_time:
            raise ValueError("Un label ne peut pas précéder la transaction")

    def available_at(self, cutoff: datetime) -> bool:
        """Indique si le label est utilisable à la date simulée donnée."""
        _require_timezone(cutoff)
        return self.label_available_at <= cutoff
