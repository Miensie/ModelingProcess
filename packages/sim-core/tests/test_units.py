"""Unités saisies par l'utilisateur : usuelles acceptées, calculs sans fin refusés (sécurité)."""

import pint
import pytest
from sim_core.contract import UNITS

PLAIN = pint.UnitRegistry()  # sans le contrôle : même lecture attendue


@pytest.mark.parametrize(
    "unit",
    [
        *("m", "degC", "%", "1/K", "m**3/s", "m^3/s", "m³/s", "W/(m**2*K)", "J/(kg*K)"),
        *("mol**(1/2)", "Pa*m**0.5", "s**-1", "mol**-0.5*m**1.5/s", "kg/m/s**2", "cmH2O"),
        *("m²·K/W", "square meter", "1.0", "dimensionless", "", "Pa*s**(-1)", "W/m**2/K**4"),
    ],
)
def test_usual_units_are_read(unit: str) -> None:
    assert str(UNITS.Unit(unit)) == str(PLAIN.Unit(unit))


@pytest.mark.parametrize(
    "unit",
    [
        *("9**9**9", "m**9**9**9", "9**9**8*m", "(9**9**7)**9*m", "9^9^9", "9⁹**9", "9**9⁹"),
        *("((((h**99)**99)**99)**99)**99", "9 cubed**99", "h**(9**9)", "h**(9)**9", "h**1e9"),
        *("2*m", "m**9999999", "m" * 201, "1/0*m", "h**9 **9**9"),
    ],
)
def test_endless_units_are_refused(unit: str) -> None:
    with pytest.raises(pint.errors.UndefinedUnitError):
        UNITS.Quantity(1.0, unit)
