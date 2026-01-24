"""
Core data models for the Life Trajectory Simulator.

All financial values use Decimal for precision.
All dates use standard library date objects.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional


class EnvelopeType(str, Enum):
    """Tax-advantaged account types (French)."""
    PEA = "PEA"           # Plan d'Épargne en Actions
    AV = "AV"             # Assurance Vie
    PER = "PER"           # Plan d'Épargne Retraite
    CTO = "CTO"           # Compte-Titres Ordinaire


class DebtType(str, Enum):
    """Types of debt."""
    STUDENT_LOAN = "student_loan"
    MORTGAGE = "mortgage"
    CONSUMER = "consumer"
    OTHER = "other"


class EmploymentStatus(str, Enum):
    """Employment status types."""
    STUDENT = "student"
    EMPLOYED = "employed"
    FREELANCE = "freelance"
    ENTREPRENEUR = "entrepreneur"
    UNEMPLOYED = "unemployed"
    RETIRED = "retired"


@dataclass
class Envelope:
    """
    Tax-advantaged investment account.

    Examples: PEA, Assurance Vie, PER, CTO
    Each has specific tax rules based on age and withdrawal timing.
    """
    id: str
    type: EnvelopeType
    broker: str

    # Values (in EUR)
    current_value: Decimal
    total_contributions: Decimal

    # Temporal
    opening_date: date
    maturity_date: Optional[date] = None  # Calculated based on type

    # Rule tracking
    applicable_rules: list[str] = field(default_factory=list)
    missing_data: list[str] = field(default_factory=list)

    @property
    def gains(self) -> Decimal:
        """Unrealized gains (plus-values latentes)."""
        return self.current_value - self.total_contributions

    def age_years(self, at_date: date) -> float:
        """Age of the envelope in years at a given date."""
        delta = at_date - self.opening_date
        return delta.days / 365.25


@dataclass
class Debt:
    """
    A debt with repayment schedule.

    Supports deferral periods (différé) common with student loans.
    """
    id: str
    type: DebtType

    # Amounts (in EUR)
    initial_amount: Decimal
    remaining_amount: Decimal
    interest_rate: Decimal  # Annual rate as decimal (0.01 = 1%)

    # Schedule
    start_date: date
    end_date: date
    monthly_payment: Decimal
    deferral_end: Optional[date] = None  # End of grace period

    @property
    def is_in_deferral(self) -> bool:
        """Check if currently in deferral period."""
        if self.deferral_end is None:
            return False
        return date.today() < self.deferral_end

    def monthly_payment_at(self, at_date: date) -> Decimal:
        """Get monthly payment at a specific date (0 during deferral)."""
        if self.deferral_end and at_date < self.deferral_end:
            return Decimal("0")
        if at_date > self.end_date:
            return Decimal("0")
        return self.monthly_payment


@dataclass
class Property:
    """Real estate or significant property."""
    id: str
    name: str
    value: Decimal
    location: str

    # If rental property
    is_rental: bool = False
    monthly_rental_income: Decimal = Decimal("0")
    monthly_costs: Decimal = Decimal("0")  # Charges, taxes, etc.


@dataclass
class IncomeSource:
    """A source of income (salary, freelance, rental, etc.)."""
    id: str
    name: str
    type: str  # "salary", "freelance", "rental", "dividends", etc.

    monthly_amount: Decimal
    is_variable: bool = False

    # For variable income, min/max for Monte Carlo
    min_amount: Optional[Decimal] = None
    max_amount: Optional[Decimal] = None

    # Temporal
    start_date: Optional[date] = None
    end_date: Optional[date] = None


@dataclass
class Expense:
    """A recurring expense."""
    id: str
    name: str
    category: str  # "housing", "transport", "food", "leisure", etc.

    monthly_amount: Decimal
    is_essential: bool = True  # Can it be cut if needed?


@dataclass
class LifePolicies:
    """
    Lifestyle choices that affect the simulation.

    These are "policy dials" the user can adjust.
    """
    # Lifestyle level (1-5): affects monthly expenses
    # 1 = Frugal (~800€/month), 5 = Premium (~3000€/month)
    lifestyle_level: int = 3

    # Savings rate as decimal (0.0 to 0.7)
    savings_rate: Decimal = Decimal("0.20")

    # Risk tolerance (1-5): affects investment choices
    # 1 = Very conservative, 5 = Aggressive
    risk_tolerance: int = 3

    # Base monthly costs by lifestyle level
    @staticmethod
    def monthly_cost_for_level(level: int) -> Decimal:
        """Get typical monthly cost for a lifestyle level."""
        costs = {
            1: Decimal("800"),
            2: Decimal("1200"),
            3: Decimal("1800"),
            4: Decimal("2400"),
            5: Decimal("3500"),
        }
        return costs.get(level, Decimal("1800"))


@dataclass
class ActiveModule:
    """
    A project or life module in progress.

    Examples: "Akiya renovation", "Starting freelance", "MBA"
    """
    id: str
    name: str
    description: str

    # Timeline
    start_date: date
    expected_end_date: date

    # Costs and revenues
    total_cost: Decimal
    monthly_cost: Decimal = Decimal("0")
    expected_monthly_revenue: Decimal = Decimal("0")  # Once completed

    # Progress
    progress_percent: int = 0
    status: str = "planned"  # "planned", "in_progress", "completed", "abandoned"


@dataclass
class Opportunity:
    """
    A detected financial optimization opportunity.

    Generated by analyzing the user's situation.
    """
    id: str
    title: str
    description: str

    potential_gain: Decimal
    priority: str  # "HIGH", "MEDIUM", "LOW"

    deadline: Optional[date] = None
    action: Optional[str] = None

    # Tracking
    source_rule: Optional[str] = None
    dismissed: bool = False


@dataclass
class Event:
    """A historical or planned event in the simulation."""
    date: date
    type: str
    description: str
    data: dict = field(default_factory=dict)


@dataclass
class WorldState:
    """
    Complete financial state at any instant T.

    This is the core data structure that the engine operates on.
    Immutable by convention - operations return new WorldState.
    """
    # Temporal
    current_date: date
    start_date: date

    # Cash resources
    capital: Decimal  # Available liquid cash

    # Income and expenses (monthly)
    income_sources: list[IncomeSource] = field(default_factory=list)
    expenses: list[Expense] = field(default_factory=list)

    # Structured patrimony
    envelopes: list[Envelope] = field(default_factory=list)
    debts: list[Debt] = field(default_factory=list)
    properties: list[Property] = field(default_factory=list)

    # Status
    location: str = "FR"
    employment_status: EmploymentStatus = EmploymentStatus.EMPLOYED
    statuses: list[str] = field(default_factory=list)  # Can have multiple

    # Active modules (projects in progress)
    active_modules: list[ActiveModule] = field(default_factory=list)

    # Policies (lifestyle choices)
    policies: LifePolicies = field(default_factory=LifePolicies)

    # Detected opportunities
    opportunities: list[Opportunity] = field(default_factory=list)

    # History
    events_history: list[Event] = field(default_factory=list)

    @property
    def monthly_income(self) -> Decimal:
        """Total monthly income from all sources."""
        return sum(
            (s.monthly_amount for s in self.income_sources),
            start=Decimal("0")
        )

    @property
    def monthly_expenses(self) -> Decimal:
        """Total monthly expenses."""
        base = self.policies.monthly_cost_for_level(self.policies.lifestyle_level)
        custom = sum((e.monthly_amount for e in self.expenses), start=Decimal("0"))
        return base + custom

    @property
    def monthly_debt_payments(self) -> Decimal:
        """Total monthly debt payments."""
        return sum(
            (d.monthly_payment_at(self.current_date) for d in self.debts),
            start=Decimal("0")
        )

    @property
    def net_monthly_cashflow(self) -> Decimal:
        """Net monthly cash flow (can be negative)."""
        return self.monthly_income - self.monthly_expenses - self.monthly_debt_payments

    @property
    def total_patrimony(self) -> Decimal:
        """Total net worth."""
        assets = self.capital + sum(
            (e.current_value for e in self.envelopes),
            start=Decimal("0")
        ) + sum(
            (p.value for p in self.properties),
            start=Decimal("0")
        )
        liabilities = sum(
            (d.remaining_amount for d in self.debts),
            start=Decimal("0")
        )
        return assets - liabilities

    def copy(self) -> "WorldState":
        """Create a deep copy of the state."""
        import copy
        return copy.deepcopy(self)
