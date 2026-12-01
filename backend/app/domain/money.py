"""Money and currency domain models for FreelanceGuard.

Handles exact monetary amounts in minor units (paise and yen).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Self


class Currency(StrEnum):
    INR = "INR"
    JPY = "JPY"

    @property
    def minor_units(self) -> int:
        match self:
            case Currency.INR:
                return 2
            case Currency.JPY:
                return 0


@dataclass(frozen=True, slots=True)
class Money:
    amount: int
    currency: Currency

    def __post_init__(self) -> None:
        if type(self.amount) is not int:
            raise TypeError("Money amount must be an int in the smallest unit (paise or yen)")
        if not isinstance(self.currency, Currency):
            raise TypeError("currency must be a Currency")
        if self.amount < 0:
            raise ValueError("Money amount cannot be negative")

    @classmethod
    def zero(cls, currency: Currency) -> Self:
        return cls(0, currency)

    def __add__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            return NotImplemented
        if self.currency != other.currency:
            raise ValueError(f"Cannot add {self.currency} and {other.currency}")
        return Money(self.amount + other.amount, self.currency)
