"""
Probability Engine - Monte Carlo simulations for uncertainty.

Core principle: NEVER output single values, always distributions.
Every uncertain parameter is sampled, every simulation runs 1000+ times.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Optional
import numpy as np

from .models import WorldState
from .financial import FinancialEngine


@dataclass
class UncertainValue:
    """
    A value with uncertainty range.

    Used for any parameter that isn't precisely known:
    - Investment returns
    - Salary growth
    - Project success rates
    - etc.
    """
    min_value: float          # Worst case (P5)
    typical: float            # Most likely / mode
    max_value: float          # Best case (P95)
    distribution: str = "triangular"  # "triangular", "normal", "uniform"

    # Metadata
    confidence: float = 0.8   # How sure we are about the range itself
    source: str = "estimation"  # "insee", "ai_estimation", "user_input", "historical"

    def sample(self) -> float:
        """Draw one random sample from the distribution."""
        if self.distribution == "triangular":
            return np.random.triangular(
                self.min_value,
                self.typical,
                self.max_value
            )
        elif self.distribution == "normal":
            mean = self.typical
            # 95% of values within [min, max]
            std = (self.max_value - self.min_value) / 4
            return np.random.normal(mean, std)
        elif self.distribution == "uniform":
            return np.random.uniform(self.min_value, self.max_value)
        else:
            return self.typical

    def percentile(self, p: int, n_samples: int = 10000) -> float:
        """Get the p-th percentile from many samples."""
        samples = [self.sample() for _ in range(n_samples)]
        return float(np.percentile(samples, p))


@dataclass
class ProbabilityComposition:
    """
    Tracks the source of probability estimates.

    Transparency is key - users should know where numbers come from.
    """
    statistical_weight: float = 0.0     # From INSEE, official data
    ai_estimation_weight: float = 0.0   # From Claude's reasoning
    user_input_weight: float = 0.0      # From user self-assessment

    statistical_sources: list[str] = field(default_factory=list)
    ai_reasoning: str = ""
    user_inputs: list[str] = field(default_factory=list)

    def total_confidence(self) -> float:
        """
        Calculate overall confidence score.

        Statistical data is most reliable, AI estimation medium, user input variable.
        """
        return (
            self.statistical_weight * 1.0 +
            self.ai_estimation_weight * 0.7 +
            self.user_input_weight * 0.5
        )

    def display(self) -> str:
        """Human-readable composition breakdown."""
        return (
            f"Statistical data: {self.statistical_weight * 100:.0f}%\n"
            f"AI estimation: {self.ai_estimation_weight * 100:.0f}%\n"
            f"Your inputs: {self.user_input_weight * 100:.0f}%\n"
            f"Overall confidence: {self.total_confidence() * 100:.0f}%"
        )


@dataclass
class SimulationResult:
    """
    Result of a Monte Carlo simulation.

    Contains full distribution data, not just single values.
    """
    scenario_id: str
    n_runs: int

    # Patrimony distribution at horizon
    patrimony_p10: float   # Pessimistic (10th percentile)
    patrimony_p25: float
    patrimony_p50: float   # Median
    patrimony_p75: float
    patrimony_p90: float   # Optimistic (90th percentile)

    # Monthly passive income at horizon
    income_p10: float
    income_p50: float
    income_p90: float

    # Risk metrics
    success_rate: float        # % of runs that didn't "fail"
    variance: float            # Spread of outcomes
    downside_risk: float       # Average loss in worst 10% of cases

    # For visualization
    all_final_patrimonies: list[float] = field(default_factory=list)
    all_trajectories: list[list[float]] = field(default_factory=list)

    # Source tracking
    probability_composition: Optional[ProbabilityComposition] = None

    @property
    def risk_level(self) -> str:
        """Categorize risk based on variance."""
        spread = self.patrimony_p90 - self.patrimony_p10
        median = self.patrimony_p50

        if median == 0:
            return "UNKNOWN"

        coefficient_of_variation = spread / median

        if coefficient_of_variation < 0.3:
            return "LOW"
        elif coefficient_of_variation < 0.6:
            return "MEDIUM"
        else:
            return "HIGH"


@dataclass
class ComparisonResult:
    """Result of comparing multiple scenarios."""
    scenarios: list[SimulationResult]
    pairwise_comparisons: list[dict]
    ranking: list[dict]


class MonteCarloEngine:
    """
    Monte Carlo simulation engine.

    Runs many simulations with sampled uncertain values
    to produce probability distributions.
    """

    def __init__(self, n_simulations: int = 1000):
        self.n_simulations = n_simulations
        self.financial_engine = FinancialEngine()

    def simulate_scenario(
        self,
        initial_state: WorldState,
        horizon_months: int,
        uncertain_params: Optional[dict[str, UncertainValue]] = None,
        failure_condition: Optional[Callable[[WorldState], bool]] = None
    ) -> SimulationResult:
        """
        Run Monte Carlo simulation for a scenario.

        Args:
            initial_state: Starting WorldState
            horizon_months: How many months to simulate
            uncertain_params: Dict of parameter name -> UncertainValue
            failure_condition: Function that returns True if simulation "failed"

        Returns:
            SimulationResult with full distribution data
        """
        uncertain_params = uncertain_params or {}

        final_patrimonies = []
        final_incomes = []
        trajectories = []
        failures = 0

        for _ in range(self.n_simulations):
            # Sample all uncertain parameters for this run
            sampled_params = {
                name: uv.sample()
                for name, uv in uncertain_params.items()
            }

            # Run single simulation with sampled params
            trajectory = self._run_single_simulation(
                initial_state,
                horizon_months,
                sampled_params
            )

            final_state = trajectory[-1]
            final_patrimonies.append(float(final_state.total_patrimony))
            final_incomes.append(float(final_state.monthly_income))
            trajectories.append([float(s.total_patrimony) for s in trajectory])

            # Check failure condition
            if failure_condition and failure_condition(final_state):
                failures += 1

        # Calculate percentiles
        return SimulationResult(
            scenario_id="default",
            n_runs=self.n_simulations,

            patrimony_p10=float(np.percentile(final_patrimonies, 10)),
            patrimony_p25=float(np.percentile(final_patrimonies, 25)),
            patrimony_p50=float(np.percentile(final_patrimonies, 50)),
            patrimony_p75=float(np.percentile(final_patrimonies, 75)),
            patrimony_p90=float(np.percentile(final_patrimonies, 90)),

            income_p10=float(np.percentile(final_incomes, 10)),
            income_p50=float(np.percentile(final_incomes, 50)),
            income_p90=float(np.percentile(final_incomes, 90)),

            success_rate=(self.n_simulations - failures) / self.n_simulations,
            variance=float(np.var(final_patrimonies)),
            downside_risk=self._calculate_downside_risk(final_patrimonies),

            all_final_patrimonies=final_patrimonies,
            all_trajectories=trajectories
        )

    def _run_single_simulation(
        self,
        initial_state: WorldState,
        horizon_months: int,
        sampled_params: dict[str, float]
    ) -> list[WorldState]:
        """Run a single simulation with specific parameter values."""
        states = [initial_state]
        current = initial_state

        # Apply sampled parameters to initial state
        current = self._apply_sampled_params(current, sampled_params)

        for _ in range(horizon_months):
            current, _ = self.financial_engine.advance_month(current)
            states.append(current)

        return states

    def _apply_sampled_params(
        self,
        state: WorldState,
        params: dict[str, float]
    ) -> WorldState:
        """Apply sampled parameter values to state."""
        new_state = state.copy()

        # Example: apply sampled income growth rate
        if "income_growth_rate" in params:
            for source in new_state.income_sources:
                if not source.is_variable:
                    growth = Decimal(str(1 + params["income_growth_rate"] / 12))
                    source.monthly_amount *= growth

        # Example: apply sampled investment return
        if "investment_return" in params:
            # This would be used by the financial engine
            pass

        return new_state

    def _calculate_downside_risk(self, patrimonies: list[float]) -> float:
        """Calculate average loss in worst 10% of cases."""
        sorted_patrimonies = sorted(patrimonies)
        worst_10_percent = sorted_patrimonies[:len(patrimonies) // 10]

        if not worst_10_percent:
            return 0.0

        median = np.percentile(patrimonies, 50)
        avg_worst = np.mean(worst_10_percent)

        return max(0, median - avg_worst)

    def compare_scenarios(
        self,
        results: list[SimulationResult]
    ) -> ComparisonResult:
        """
        Compare multiple scenario simulation results.

        Calculates probability that each scenario beats the others.
        """
        comparisons = []

        for i, result_a in enumerate(results):
            for j, result_b in enumerate(results):
                if i >= j:
                    continue

                # Probability that A beats B (pairwise comparison)
                a_wins = sum(
                    1 for a, b in zip(
                        result_a.all_final_patrimonies,
                        result_b.all_final_patrimonies
                    ) if a > b
                )
                prob_a_beats_b = a_wins / self.n_simulations

                comparisons.append({
                    "scenario_a": result_a.scenario_id,
                    "scenario_b": result_b.scenario_id,
                    "prob_a_beats_b": prob_a_beats_b,
                    "prob_b_beats_a": 1 - prob_a_beats_b,
                    "median_difference": result_a.patrimony_p50 - result_b.patrimony_p50,
                    "risk_difference": result_a.variance - result_b.variance
                })

        ranking = self._rank_scenarios(results)

        return ComparisonResult(
            scenarios=results,
            pairwise_comparisons=comparisons,
            ranking=ranking
        )

    def _rank_scenarios(self, results: list[SimulationResult]) -> list[dict]:
        """Rank scenarios by risk-adjusted return."""
        ranked = []

        for result in results:
            # Simple risk-adjusted score (like Sharpe ratio)
            if result.variance > 0:
                risk_adjusted = result.patrimony_p50 / np.sqrt(result.variance)
            else:
                risk_adjusted = result.patrimony_p50

            ranked.append({
                "scenario_id": result.scenario_id,
                "median_outcome": result.patrimony_p50,
                "success_rate": result.success_rate,
                "risk_level": result.risk_level,
                "risk_adjusted_score": risk_adjusted
            })

        return sorted(ranked, key=lambda x: x["risk_adjusted_score"], reverse=True)
