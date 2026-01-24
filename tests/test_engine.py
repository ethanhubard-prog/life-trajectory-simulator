"""
Tests for the Financial Engine.

Run with: pytest tests/test_engine.py -v
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sys

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from engine.models import (
    WorldState, Envelope, Debt, LifePolicies,
    EnvelopeType, DebtType, IncomeSource
)
from engine.financial import FinancialEngine
from engine.probability import MonteCarloEngine, UncertainValue


class TestWorldState:
    """Tests for WorldState data structure."""

    def test_create_empty_state(self):
        """Can create an empty WorldState."""
        state = WorldState(
            current_date=date(2025, 1, 1),
            start_date=date(2025, 1, 1),
            capital=Decimal("10000")
        )

        assert state.current_date == date(2025, 1, 1)
        assert state.capital == Decimal("10000")
        assert state.total_patrimony == Decimal("10000")

    def test_patrimony_calculation(self):
        """Patrimony correctly sums assets minus liabilities."""
        state = WorldState(
            current_date=date(2025, 1, 1),
            start_date=date(2025, 1, 1),
            capital=Decimal("5000"),
            envelopes=[
                Envelope(
                    id="pea_1",
                    type=EnvelopeType.PEA,
                    broker="Test",
                    current_value=Decimal("50000"),
                    total_contributions=Decimal("40000"),
                    opening_date=date(2021, 1, 1)
                )
            ],
            debts=[
                Debt(
                    id="loan_1",
                    type=DebtType.STUDENT_LOAN,
                    initial_amount=Decimal("20000"),
                    remaining_amount=Decimal("15000"),
                    interest_rate=Decimal("0.01"),
                    start_date=date(2022, 1, 1),
                    end_date=date(2032, 1, 1),
                    monthly_payment=Decimal("200")
                )
            ]
        )

        # 5000 (capital) + 50000 (PEA) - 15000 (debt) = 40000
        assert state.total_patrimony == Decimal("40000")

    def test_envelope_gains(self):
        """Envelope correctly calculates gains."""
        envelope = Envelope(
            id="pea_1",
            type=EnvelopeType.PEA,
            broker="Test",
            current_value=Decimal("60000"),
            total_contributions=Decimal("45000"),
            opening_date=date(2021, 1, 1)
        )

        assert envelope.gains == Decimal("15000")

    def test_envelope_age(self):
        """Envelope correctly calculates age in years."""
        envelope = Envelope(
            id="pea_1",
            type=EnvelopeType.PEA,
            broker="Test",
            current_value=Decimal("50000"),
            total_contributions=Decimal("40000"),
            opening_date=date(2021, 7, 1)
        )

        # At 2026-07-01, should be ~5 years old
        age = envelope.age_years(date(2026, 7, 1))
        assert 4.9 < age < 5.1


class TestFinancialEngine:
    """Tests for the FinancialEngine."""

    def test_advance_month_basic(self):
        """Engine can advance state by one month."""
        state = WorldState(
            current_date=date(2025, 1, 1),
            start_date=date(2025, 1, 1),
            capital=Decimal("1000"),
            income_sources=[
                IncomeSource(
                    id="salary",
                    name="Salary",
                    type="salary",
                    monthly_amount=Decimal("3000")
                )
            ],
            policies=LifePolicies(
                lifestyle_level=2,  # 1200€/month
                savings_rate=Decimal("0.20")
            )
        )

        engine = FinancialEngine()
        new_state, result = engine.advance_month(state)

        # Should have advanced to February
        assert new_state.current_date == date(2025, 2, 1)

        # Income should be 3000
        assert result.income == Decimal("3000")

        # Expenses should be 1200 (lifestyle level 2)
        assert result.expenses == Decimal("1200")

    def test_simulate_multiple_months(self):
        """Engine can simulate multiple months."""
        state = WorldState(
            current_date=date(2025, 1, 1),
            start_date=date(2025, 1, 1),
            capital=Decimal("10000"),
            income_sources=[
                IncomeSource(
                    id="salary",
                    name="Salary",
                    type="salary",
                    monthly_amount=Decimal("3000")
                )
            ],
            policies=LifePolicies(
                lifestyle_level=2,
                savings_rate=Decimal("0.20")
            )
        )

        engine = FinancialEngine()
        results = engine.simulate(state, months=12)

        # Should have 12 results
        assert len(results) == 12

        # Final state should be in January 2026
        final_state = results[-1][0]
        assert final_state.current_date == date(2026, 1, 1)

        # Capital should have grown (positive cash flow)
        assert final_state.capital > state.capital

    def test_debt_payment_during_deferral(self):
        """Debt payments are zero during deferral period."""
        state = WorldState(
            current_date=date(2025, 1, 1),
            start_date=date(2025, 1, 1),
            capital=Decimal("5000"),
            income_sources=[
                IncomeSource(
                    id="salary",
                    name="Salary",
                    type="salary",
                    monthly_amount=Decimal("2000")
                )
            ],
            debts=[
                Debt(
                    id="student_loan",
                    type=DebtType.STUDENT_LOAN,
                    initial_amount=Decimal("50000"),
                    remaining_amount=Decimal("50000"),
                    interest_rate=Decimal("0.01"),
                    start_date=date(2022, 1, 1),
                    end_date=date(2032, 1, 1),
                    monthly_payment=Decimal("500"),
                    deferral_end=date(2027, 1, 1)  # Deferral until 2027
                )
            ]
        )

        engine = FinancialEngine()
        new_state, result = engine.advance_month(state)

        # Debt payment should be 0 during deferral
        assert result.debt_payments == Decimal("0")


class TestMonteCarloEngine:
    """Tests for the Monte Carlo probability engine."""

    def test_uncertain_value_sampling(self):
        """UncertainValue produces samples within range."""
        uv = UncertainValue(
            min_value=0.02,
            typical=0.07,
            max_value=0.12,
            distribution="triangular"
        )

        # Sample many times
        samples = [uv.sample() for _ in range(1000)]

        # Most samples should be within range (allowing some outliers for normal dist)
        within_range = sum(1 for s in samples if 0.01 <= s <= 0.13)
        assert within_range > 900  # At least 90%

        # Mean should be close to typical for triangular
        mean = sum(samples) / len(samples)
        assert 0.05 < mean < 0.09

    def test_monte_carlo_simulation(self):
        """Monte Carlo engine produces distribution results."""
        state = WorldState(
            current_date=date(2025, 1, 1),
            start_date=date(2025, 1, 1),
            capital=Decimal("10000"),
            income_sources=[
                IncomeSource(
                    id="salary",
                    name="Salary",
                    type="salary",
                    monthly_amount=Decimal("3000")
                )
            ],
            policies=LifePolicies(
                lifestyle_level=2,
                savings_rate=Decimal("0.20")
            )
        )

        # Use fewer simulations for faster test
        engine = MonteCarloEngine(n_simulations=100)
        result = engine.simulate_scenario(
            initial_state=state,
            horizon_months=12
        )

        # Should have run 100 simulations
        assert result.n_runs == 100

        # Percentiles should be ordered
        assert result.patrimony_p10 <= result.patrimony_p25
        assert result.patrimony_p25 <= result.patrimony_p50
        assert result.patrimony_p50 <= result.patrimony_p75
        assert result.patrimony_p75 <= result.patrimony_p90

        # All should be positive (growing patrimony)
        assert result.patrimony_p10 > 0


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
