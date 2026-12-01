"""Unit tests for FreelanceGuard money and currency domain models."""

from dataclasses import FrozenInstanceError

import pytest

from app.domain.money import Currency, Money


def test_money_stores_amount_and_currency() -> None:
    """Test that Money correctly stores amount and currency."""
    money = Money(100, Currency.INR)
    assert money.amount == 100
    assert money.currency is Currency.INR


def test_money_rejects_float() -> None:
    """Test that initializing Money with a float raises TypeError."""
    with pytest.raises(TypeError):
        Money(10.5, Currency.INR)


def test_money_rejects_bool() -> None:
    """Test that initializing Money with a boolean raises TypeError."""
    with pytest.raises(TypeError):
        Money(True, Currency.INR)


def test_money_rejects_negative() -> None:
    """Test that initializing Money with a negative amount raises ValueError."""
    with pytest.raises(ValueError):
        Money(-1, Currency.INR)


def test_money_rejects_plain_string_currency() -> None:
    """Test that initializing Money with a string currency raises TypeError."""
    with pytest.raises(TypeError):
        Money(100, "INR")


def test_zero() -> None:
    """Test that Money.zero returns an amount of zero with the specified currency."""
    assert Money.zero(Currency.JPY) == Money(0, Currency.JPY)


def test_add_same_currency() -> None:
    """Test adding two Money instances of the same currency."""
    assert Money(150, Currency.INR) + Money(250, Currency.INR) == Money(400, Currency.INR)


def test_add_different_currency_raises() -> None:
    """Test that adding different currencies raises ValueError with the currency codes."""
    with pytest.raises(ValueError, match="INR and JPY"):
        _ = Money(150, Currency.INR) + Money(250, Currency.JPY)


def test_money_is_immutable() -> None:
    """Test that assigning to Money fields raises FrozenInstanceError."""
    money = Money(100, Currency.INR)
    with pytest.raises(FrozenInstanceError):
        money.amount = 200


def test_minor_units() -> None:
    """Test that Currency minor_units returns 2 for INR and 0 for JPY."""
    assert Currency.INR.minor_units == 2
    assert Currency.JPY.minor_units == 0
