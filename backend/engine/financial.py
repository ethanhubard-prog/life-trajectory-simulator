"""
Financial Engine - Core simulation logic.

Advances WorldState month by month, applying rules and calculating outcomes.
This engine NEVER guesses - it only applies rules deterministically.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from .models import WorldState, Event, Envelope


@dataclass
class MonthResult:
    """Result of advancing one month."""
    income: Decimal
    expenses: Decimal
    debt_payments: Decimal
    savings: Decimal
    capital_change: Decimal
    events: list[Event]


class FinancialEngine:
    """
    Core financial simulation engine.

    Advances WorldState month by month, applying all active rules.
    Produces deterministic results - no randomness here.
    Monte Carlo variation happens at the probability engine level.
    """

    def __init__(self, rules: Optional[dict] = None):
        """
        Initialize engine with optional rules.

        Args:
            rules: Dict of rule_id -> Rule objects (from RuleLoader)
        """
        self.rules = rules or {}

    def advance_month(self, state: WorldState) -> tuple[WorldState, MonthResult]:
        """
        Advance state by one month, applying all rules.

        Args:
            state: Current world state

        Returns:
            Tuple of (new_state, month_result)
        """
        new_state = state.copy()
        events = []

        # 1. Calculate income from all sources
        income = self._calculate_income(new_state)

        # 2. Calculate expenses (lifestyle + custom)
        expenses = self._calculate_expenses(new_state)

        # 3. Calculate debt payments
        debt_payments = self._calculate_debt_payments(new_state)

        # 4. Update debts (reduce remaining amounts)
        self._update_debts(new_state, events)

        # 5. Calculate available for savings
        available = income - expenses - debt_payments
        savings = available * new_state.policies.savings_rate if available > 0 else Decimal("0")

        # 6. Update capital
        capital_change = available - savings
        new_state.capital += capital_change

        # 7. Allocate savings to envelopes (simple distribution for now)
        self._allocate_savings(new_state, savings)

        # 8. Apply envelope growth (monthly)
        self._apply_envelope_growth(new_state)

        # 9. Advance active modules
        self._advance_modules(new_state, events)

        # 10. Check triggers (maturity dates, etc.)
        self._check_triggers(new_state, events)

        # 11. Advance date
        new_state.current_date = self._next_month(new_state.current_date)

        # 12. Record in history
        for event in events:
            new_state.events_history.append(event)

        result = MonthResult(
            income=income,
            expenses=expenses,
            debt_payments=debt_payments,
            savings=savings,
            capital_change=capital_change,
            events=events
        )

        return new_state, result

    def simulate(
        self,
        state: WorldState,
        months: int
    ) -> list[tuple[WorldState, MonthResult]]:
        """
        Run simulation for n months.

        Args:
            state: Initial state
            months: Number of months to simulate

        Returns:
            List of (state, result) tuples for each month
        """
        results = []
        current = state

        for _ in range(months):
            current, result = self.advance_month(current)
            results.append((current, result))

        return results

    def _calculate_income(self, state: WorldState) -> Decimal:
        """Calculate total income for the month."""
        total = Decimal("0")

        for source in state.income_sources:
            # Check if income source is active
            if source.start_date and state.current_date < source.start_date:
                continue
            if source.end_date and state.current_date > source.end_date:
                continue

            total += source.monthly_amount

        # Add rental income from properties
        for prop in state.properties:
            if prop.is_rental:
                total += prop.monthly_rental_income

        return total

    def _calculate_expenses(self, state: WorldState) -> Decimal:
        """Calculate total expenses for the month."""
        # Base lifestyle cost
        base = state.policies.monthly_cost_for_level(state.policies.lifestyle_level)

        # Custom expenses
        custom = sum(
            (e.monthly_amount for e in state.expenses),
            start=Decimal("0")
        )

        # Module costs
        module_costs = sum(
            (m.monthly_cost for m in state.active_modules if m.status == "in_progress"),
            start=Decimal("0")
        )

        # Property costs
        property_costs = sum(
            (p.monthly_costs for p in state.properties),
            start=Decimal("0")
        )

        return base + custom + module_costs + property_costs

    def _calculate_debt_payments(self, state: WorldState) -> Decimal:
        """Calculate total debt payments for the month."""
        return sum(
            (d.monthly_payment_at(state.current_date) for d in state.debts),
            start=Decimal("0")
        )

    def _update_debts(self, state: WorldState, events: list[Event]) -> None:
        """Update debt remaining amounts after payment."""
        for debt in state.debts:
            payment = debt.monthly_payment_at(state.current_date)
            if payment > 0:
                # Calculate interest portion
                monthly_rate = debt.interest_rate / 12
                interest = debt.remaining_amount * monthly_rate
                principal = payment - interest

                debt.remaining_amount -= principal

                # Check if paid off
                if debt.remaining_amount <= 0:
                    debt.remaining_amount = Decimal("0")
                    events.append(Event(
                        date=state.current_date,
                        type="debt_paid_off",
                        description=f"Debt '{debt.id}' fully repaid",
                        data={"debt_id": debt.id}
                    ))

            # Check if deferral ends this month
            if debt.deferral_end:
                next_month = self._next_month(state.current_date)
                if state.current_date < debt.deferral_end <= next_month:
                    events.append(Event(
                        date=debt.deferral_end,
                        type="deferral_end",
                        description=f"Deferral period ends for '{debt.id}'",
                        data={"debt_id": debt.id, "monthly_payment": str(debt.monthly_payment)}
                    ))

    def _allocate_savings(self, state: WorldState, savings: Decimal) -> None:
        """
        Allocate monthly savings to envelopes.

        Simple strategy for now: equal split among non-full envelopes.
        TODO: Allow user-defined allocation strategy.
        """
        if savings <= 0:
            return

        # Filter envelopes that can receive contributions
        eligible = [e for e in state.envelopes if self._can_contribute(e)]

        if not eligible:
            # No eligible envelopes, add to capital
            state.capital += savings
            return

        # Simple equal split
        per_envelope = savings / len(eligible)

        for envelope in eligible:
            envelope.current_value += per_envelope
            envelope.total_contributions += per_envelope

    def _can_contribute(self, envelope: Envelope) -> bool:
        """Check if envelope can receive contributions."""
        # PEA has 150k€ limit
        if envelope.type.value == "PEA":
            return envelope.total_contributions < Decimal("150000")
        return True

    def _apply_envelope_growth(self, state: WorldState) -> None:
        """
        Apply monthly growth to envelopes.

        Uses a default growth rate for now.
        TODO: Different rates per envelope type and risk level.
        """
        # Default annual rate (will be configurable/stochastic later)
        annual_rate = Decimal("0.07")  # 7% annual
        monthly_rate = (1 + annual_rate) ** (Decimal("1") / 12) - 1

        for envelope in state.envelopes:
            growth = envelope.current_value * monthly_rate
            envelope.current_value += growth

    def _advance_modules(self, state: WorldState, events: list[Event]) -> None:
        """Advance progress on active modules."""
        for module in state.active_modules:
            if module.status != "in_progress":
                continue

            # Simple linear progress based on time
            total_days = (module.expected_end_date - module.start_date).days
            elapsed_days = (state.current_date - module.start_date).days

            if total_days > 0:
                module.progress_percent = min(100, int(elapsed_days / total_days * 100))

            # Check completion
            if state.current_date >= module.expected_end_date:
                module.status = "completed"
                module.progress_percent = 100
                events.append(Event(
                    date=state.current_date,
                    type="module_completed",
                    description=f"Module '{module.name}' completed",
                    data={"module_id": module.id}
                ))

    def _check_triggers(self, state: WorldState, events: list[Event]) -> None:
        """Check for rule triggers (maturity dates, thresholds, etc.)."""
        for envelope in state.envelopes:
            # Check PEA maturity (5 years)
            if envelope.type.value == "PEA" and envelope.maturity_date:
                if state.current_date >= envelope.maturity_date:
                    # Check if we already recorded this
                    already_recorded = any(
                        e.type == "pea_maturity" and e.data.get("envelope_id") == envelope.id
                        for e in state.events_history
                    )
                    if not already_recorded:
                        events.append(Event(
                            date=state.current_date,
                            type="pea_maturity",
                            description=f"PEA '{envelope.id}' reached fiscal maturity",
                            data={
                                "envelope_id": envelope.id,
                                "gains": str(envelope.gains),
                                "tax_savings": str(envelope.gains * Decimal("0.128"))
                            }
                        ))

    def _next_month(self, d: date) -> date:
        """Get the first day of the next month."""
        if d.month == 12:
            return date(d.year + 1, 1, 1)
        return date(d.year, d.month + 1, 1)
