# SPECS.md — Life Trajectory Simulator

> Detailed technical specifications and architecture documentation.

---

## Table of Contents

1. [Core Concepts](#1-core-concepts)
2. [Data Structures](#2-data-structures)
3. [Financial Engine](#3-financial-engine)
4. [Probability Engine](#4-probability-engine)
5. [Rule System](#5-rule-system)
6. [Entity Detection](#6-entity-detection)
7. [Scenario Management](#7-scenario-management)
8. [API Endpoints](#8-api-endpoints)
9. [Frontend Components](#9-frontend-components)

---

## 1. Core Concepts

### 1.1 The Self-Building Engine

Traditional approach:
- Pre-code hundreds of fiscal rules
- Hope to cover all cases
- Maintain manually when laws change

Our approach:
- AI generates rules as it discovers the user's profile
- Each conversation enriches the engine
- Rules are data (YAML), not code

### 1.2 Confidence Levels

Every generated rule has a confidence level:

| Level | Range | Meaning | Action |
|-------|-------|---------|--------|
| HIGH | 0.9-1.0 | Well-documented rule, legal source found | Apply automatically |
| MEDIUM | 0.7-0.9 | Common rule, some ambiguity | Apply with warning |
| LOW | 0.5-0.7 | Uncertain, varies by case | Require user confirmation |
| UNVERIFIED | <0.5 | AI estimation only | Flag clearly, suggest verification |

### 1.3 Hybrid Probabilities

```
Final Probability = f(INSEE_stats, AI_estimation, user_input)
```

Sources:
1. **Statistical data** (high confidence): Revenues, professional transitions
2. **AI estimation** (medium confidence): Synergies, contextual feasibility
3. **User input** (variable): Self-assessed motivation, network strength

Always display the composition transparently.

---

## 2. Data Structures

### 2.1 WorldState

The complete state at any instant T:

```python
@dataclass
class WorldState:
    # Temporal
    current_date: date
    start_date: date
    
    # Resources
    capital: Decimal           # Available cash
    monthly_income: Decimal    # Net monthly income
    monthly_expenses: Decimal  # Monthly expenses
    monthly_savings: Decimal   # Monthly savings
    
    # Structured patrimony
    envelopes: List[Envelope]  # PEA, AV, PER, CTO...
    debts: List[Debt]
    properties: List[Property]
    
    # Status
    location: str              # Country code
    employment_status: str     # student, employed, freelance, entrepreneur
    statuses: List[str]        # Can have multiple: ["student", "micro-entrepreneur"]
    
    # Active modules (projects in progress)
    active_modules: List[ActiveModule]
    
    # Policies (lifestyle choices)
    policies: LifePolicies
    
    # Generated rules specific to this user
    user_rules: List[GeneratedRule]
    
    # Detected opportunities
    opportunities: List[Opportunity]
    
    # History
    events_history: List[Event]
```

### 2.2 Envelope (Tax-Advantaged Accounts)

```python
@dataclass
class Envelope:
    id: str
    type: str                  # "PEA", "AV", "PER", "CTO"
    broker: str
    
    # Values
    current_value: Decimal
    total_contributions: Decimal
    gains: Decimal             # current_value - total_contributions
    
    # Temporal
    opening_date: date
    maturity_date: Optional[date]  # Calculated based on type
    
    # Rules applied to this envelope
    applicable_rules: List[str]  # Rule IDs
    
    # Pending questions
    missing_data: List[str]
```

### 2.3 Debt

```python
@dataclass
class Debt:
    id: str
    type: str                  # "student_loan", "mortgage", "consumer"
    
    # Amounts
    initial_amount: Decimal
    remaining_amount: Decimal
    interest_rate: Decimal     # Annual rate
    
    # Schedule
    start_date: date
    end_date: date
    deferral_end: Optional[date]  # If currently in deferral
    monthly_payment: Decimal
    
    # Calculated
    total_interest_remaining: Decimal
```

### 2.4 Generated Rule

```python
@dataclass
class GeneratedRule:
    id: str
    source: str                # "onboarding", "whatif", "manual"
    confidence: float          # 0.0 - 1.0
    
    # Generation metadata
    generated_at: datetime
    generated_from: str        # Message that triggered generation
    ai_reasoning: str          # AI's explanation
    
    # The rule itself
    entity_type: str           # "envelope", "debt", "income", "expense"
    conditions: List[Condition]
    effects: List[Effect]
    
    # Validation
    needs_confirmation: bool
    legal_source: Optional[str]  # "CGI Art. 157" if found
    
    # Lifecycle
    superseded_by: Optional[str]
    version: int
    
    # Related
    opportunities_generated: List[str]  # Opportunity IDs
    questions_generated: List[Question]
```

### 2.5 Life Policies

```python
@dataclass
class LifePolicies:
    # Lifestyle level (1-5)
    lifestyle_level: int       # 1=Frugal, 5=Premium
    monthly_cost_by_level: Dict[int, Decimal]  # {1: 800, 2: 1200, ...}
    
    # Savings rate (0-70%)
    savings_rate: Decimal
    
    # Time allocation (1-5)
    time_allocation: int       # 1=Hustle (50h/week), 5=Minimal (5h/week)
    
    # Risk tolerance (1-5)
    risk_tolerance: int        # Affects acceptable success rates
    
    # Policy timeline (planned changes)
    policy_changes: List[PolicyChange]
```

---

## 3. Financial Engine

### 3.1 Monthly Advancement

```python
class FinancialEngine:
    def advance_month(self, state: WorldState) -> WorldState:
        """Advance state by one month, applying all rules."""
        
        new_state = state.copy()
        
        # 1. Apply active policies
        policies = self.get_active_policies(new_state.current_date)
        
        # 2. Calculate income from all sources
        income = self.calculate_total_income(new_state)
        
        # 3. Calculate expenses
        expenses = (
            policies.lifestyle_cost +
            self.calculate_module_costs(new_state) +
            self.calculate_debt_payments(new_state)
        )
        
        # 4. Calculate savings
        available = income - expenses
        savings = available * policies.savings_rate
        
        # 5. Update capital
        new_state.capital += available - savings
        
        # 6. Allocate savings to envelopes
        self.allocate_savings(new_state, savings)
        
        # 7. Apply envelope growth (monthly)
        self.apply_envelope_growth(new_state)
        
        # 8. Advance active modules
        self.advance_modules(new_state)
        
        # 9. Check and trigger scheduled events
        self.check_triggers(new_state)
        
        # 10. Detect new opportunities
        self.detect_opportunities(new_state)
        
        # 11. Advance date
        new_state.current_date = self.next_month(new_state.current_date)
        
        # 12. Record in history
        new_state.events_history.append(self.create_snapshot(new_state))
        
        return new_state
    
    def simulate(self, state: WorldState, months: int) -> List[WorldState]:
        """Run simulation for n months, return all states."""
        states = [state]
        current = state
        
        for _ in range(months):
            current = self.advance_month(current)
            states.append(current)
        
        return states
```

### 3.2 Tax Calculations

```python
class TaxCalculator:
    def calculate_annual_ir(self, state: WorldState, year: int) -> TaxResult:
        """Calculate French income tax for a given year."""
        
        # Gather all taxable income for the year
        taxable_income = self.gather_taxable_income(state, year)
        
        # Apply deductions
        deductions = self.calculate_deductions(state, year)
        net_taxable = taxable_income - deductions
        
        # Apply tax brackets (2024 brackets as example)
        brackets = [
            (11294, 0.00),
            (28797, 0.11),
            (82341, 0.30),
            (177106, 0.41),
            (float('inf'), 0.45)
        ]
        
        tax = self.apply_brackets(net_taxable, brackets)
        
        return TaxResult(
            gross_income=taxable_income,
            deductions=deductions,
            net_taxable=net_taxable,
            tax_due=tax,
            effective_rate=tax / taxable_income if taxable_income > 0 else 0
        )
    
    def calculate_envelope_tax(
        self, 
        envelope: Envelope, 
        withdrawal_amount: Decimal,
        withdrawal_date: date
    ) -> TaxResult:
        """Calculate tax on envelope withdrawal."""
        
        # Load applicable rules for this envelope
        rules = self.load_rules_for_envelope(envelope)
        
        # Determine which rules apply based on date
        age_years = (withdrawal_date - envelope.opening_date).days / 365
        
        for rule in rules:
            if rule.applies(envelope, withdrawal_date, age_years):
                return rule.calculate_tax(envelope, withdrawal_amount)
        
        raise ValueError(f"No applicable rule found for {envelope.type}")
```

### 3.3 Opportunity Detection

```python
class OpportunityDetector:
    def scan(self, state: WorldState) -> List[Opportunity]:
        """Scan state for optimization opportunities."""
        
        opportunities = []
        
        # Check each envelope
        for envelope in state.envelopes:
            opportunities.extend(
                self.check_envelope_opportunities(envelope, state)
            )
        
        # Check debt optimization
        for debt in state.debts:
            opportunities.extend(
                self.check_debt_opportunities(debt, state)
            )
        
        # Check status transitions
        opportunities.extend(
            self.check_status_opportunities(state)
        )
        
        # Check cross-entity synergies
        opportunities.extend(
            self.check_synergies(state)
        )
        
        return sorted(opportunities, key=lambda x: x.priority, reverse=True)
    
    def check_envelope_opportunities(
        self, 
        envelope: Envelope, 
        state: WorldState
    ) -> List[Opportunity]:
        """Check opportunities specific to an envelope."""
        
        opps = []
        today = state.current_date
        
        # PEA maturity check
        if envelope.type == "PEA" and envelope.maturity_date:
            days_to_maturity = (envelope.maturity_date - today).days
            
            if 0 < days_to_maturity <= 365:
                tax_savings = envelope.gains * Decimal("0.128")
                opps.append(Opportunity(
                    id=f"pea_maturity_{envelope.id}",
                    title="PEA approaching fiscal maturity",
                    description=f"Wait {days_to_maturity} days to save {tax_savings}€",
                    potential_gain=tax_savings,
                    deadline=envelope.maturity_date,
                    priority="HIGH" if tax_savings > 1000 else "MEDIUM",
                    action=f"Avoid withdrawing before {envelope.maturity_date}"
                ))
        
        # AV 8-year abatement
        if envelope.type == "AV":
            age_years = (today - envelope.opening_date).days / 365
            if age_years >= 8:
                yearly_used = self.get_av_withdrawal_this_year(envelope, state)
                remaining_abatement = Decimal("4600") - yearly_used
                
                if remaining_abatement > 0 and envelope.gains > 0:
                    potential = min(remaining_abatement, envelope.gains)
                    opps.append(Opportunity(
                        id=f"av_abatement_{envelope.id}",
                        title="Use AV yearly abatement",
                        description=f"Withdraw up to {remaining_abatement}€ of gains tax-free",
                        potential_gain=potential * Decimal("0.128"),
                        deadline=date(today.year, 12, 31),
                        priority="MEDIUM"
                    ))
        
        return opps
```

---

## 4. Probability Engine

### 4.1 Core Principle

**Never output single values. Always distributions.**

Every uncertain parameter is modeled as a distribution, and every simulation runs Monte Carlo to produce percentile outputs.

### 4.2 Uncertainty Sources

```python
class UncertainValue:
    """A value with uncertainty range."""
    
    min: Decimal          # Worst case
    typical: Decimal      # Most likely / mode
    max: Decimal          # Best case
    distribution: str     # "triangular", "normal", "uniform"
    confidence: float     # How sure we are about the range itself
    source: str           # "insee", "ai_estimation", "user_input"
    
    def sample(self) -> Decimal:
        """Draw one random sample from the distribution."""
        if self.distribution == "triangular":
            return Decimal(np.random.triangular(
                float(self.min), 
                float(self.typical), 
                float(self.max)
            ))
        elif self.distribution == "normal":
            mean = float(self.typical)
            std = (float(self.max) - float(self.min)) / 4  # 95% within range
            return Decimal(np.random.normal(mean, std))
        else:
            return Decimal(np.random.uniform(
                float(self.min), 
                float(self.max)
            ))
    
    def percentile(self, p: int) -> Decimal:
        """Get the p-th percentile from many samples."""
        samples = [self.sample() for _ in range(10000)]
        return Decimal(np.percentile(samples, p))
```

### 4.3 Monte Carlo Simulation

```python
class MonteCarloEngine:
    def __init__(self, n_simulations: int = 1000):
        self.n_simulations = n_simulations
    
    def simulate_scenario(
        self, 
        scenario: Scenario,
        horizon_months: int
    ) -> SimulationResult:
        """Run Monte Carlo simulation for a scenario."""
        
        final_patrimonies = []
        final_incomes = []
        trajectories = []
        failures = 0
        
        for i in range(self.n_simulations):
            # Each run samples from all uncertain values
            trajectory = self.run_single_simulation(
                scenario.initial_state,
                scenario.events,
                scenario.rules,
                horizon_months
            )
            
            if trajectory.failed:
                failures += 1
            
            final_patrimonies.append(trajectory.final_patrimony)
            final_incomes.append(trajectory.final_passive_income)
            trajectories.append(trajectory)
        
        return SimulationResult(
            scenario_id=scenario.id,
            n_runs=self.n_simulations,
            
            # Patrimony distribution
            patrimony_p10=np.percentile(final_patrimonies, 10),
            patrimony_p25=np.percentile(final_patrimonies, 25),
            patrimony_p50=np.percentile(final_patrimonies, 50),
            patrimony_p75=np.percentile(final_patrimonies, 75),
            patrimony_p90=np.percentile(final_patrimonies, 90),
            
            # Income distribution
            income_p10=np.percentile(final_incomes, 10),
            income_p50=np.percentile(final_incomes, 50),
            income_p90=np.percentile(final_incomes, 90),
            
            # Risk metrics
            success_rate=(self.n_simulations - failures) / self.n_simulations,
            variance=np.var(final_patrimonies),
            downside_risk=self.calculate_downside_risk(final_patrimonies),
            
            # For visualization
            all_trajectories=trajectories
        )
    
    def compare_scenarios(
        self, 
        results: List[SimulationResult]
    ) -> ComparisonResult:
        """Compare multiple scenario simulation results."""
        
        comparisons = []
        
        for i, result_a in enumerate(results):
            for j, result_b in enumerate(results):
                if i >= j:
                    continue
                
                # Probability that A beats B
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
                    "median_difference": result_a.patrimony_p50 - result_b.patrimony_p50,
                    "risk_difference": result_a.variance - result_b.variance
                })
        
        return ComparisonResult(
            scenarios=results,
            pairwise_comparisons=comparisons,
            ranking=self.rank_scenarios(results)
        )
    
    def rank_scenarios(
        self, 
        results: List[SimulationResult]
    ) -> List[RankedScenario]:
        """Rank scenarios by risk-adjusted return."""
        
        ranked = []
        for result in results:
            # Simple risk-adjusted score (like Sharpe ratio)
            # Higher median, lower variance = better
            if result.variance > 0:
                risk_adjusted = float(result.patrimony_p50) / np.sqrt(result.variance)
            else:
                risk_adjusted = float(result.patrimony_p50)
            
            ranked.append(RankedScenario(
                scenario_id=result.scenario_id,
                median_outcome=result.patrimony_p50,
                success_rate=result.success_rate,
                risk_adjusted_score=risk_adjusted
            ))
        
        return sorted(ranked, key=lambda x: x.risk_adjusted_score, reverse=True)
```

### 4.4 Probability Source Tracking

Every probability in the system tracks where it comes from:

```python
@dataclass
class ProbabilityComposition:
    """Tracks the source of probability estimates."""
    
    statistical_weight: float    # From INSEE, official data
    ai_estimation_weight: float  # From Claude's reasoning
    user_input_weight: float     # From user self-assessment
    
    statistical_sources: List[str]   # ["INSEE salary data 2024", ...]
    ai_reasoning: str                # Claude's explanation
    user_inputs: List[str]           # ["motivation: 8/10", ...]
    
    def total_confidence(self) -> float:
        """Higher statistical weight = higher confidence."""
        return (
            self.statistical_weight * 1.0 +
            self.ai_estimation_weight * 0.7 +
            self.user_input_weight * 0.5
        )
    
    def display_composition(self) -> str:
        """For UI transparency."""
        return f"""
        📊 {self.statistical_weight*100:.0f}% from official data
        🤖 {self.ai_estimation_weight*100:.0f}% from AI estimation  
        👤 {self.user_input_weight*100:.0f}% from your inputs
        
        Confidence level: {self.total_confidence()*100:.0f}%
        """
```

### 4.5 Uncertain Parameters by Entity Type

| Entity | Uncertain Parameters | Typical Source |
|--------|---------------------|----------------|
| **Salary** | Growth rate, bonus, promotion timing | INSEE + AI |
| **Freelance** | Monthly revenue, client acquisition | AI + User |
| **Real Estate** | Appreciation, rental income, vacancy | Market data + AI |
| **Investment** | Return rate, volatility | Historical data |
| **Project** | Duration, costs, success rate | AI + User |
| **Life Events** | Job loss, health, family | INSEE actuarial |

---

## 5. Rule System

### 4.1 Rule YAML Format

```yaml
# rules/base/pea.yaml
---
rule_set: pea_rules
version: "2024"
description: "French PEA (Plan d'Épargne en Actions) tax rules"

rules:
  - id: pea_before_5_years
    name: "PEA withdrawal before 5 years"
    legal_source: "CGI Art. 157-5° bis"
    confidence: 0.99
    
    conditions:
      - field: "envelope.type"
        operator: "equals"
        value: "PEA"
      - field: "envelope.age_years"
        operator: "less_than"
        value: 5
      - field: "event.type"
        operator: "equals"
        value: "withdrawal"
    
    effects:
      - type: "tax"
        name: "flat_tax"
        rate: 0.30
        base: "withdrawal.gains_portion"
        description: "PFU (30% = 12.8% IR + 17.2% PS)"
      - type: "envelope_action"
        action: "close"
        description: "PEA is closed upon early withdrawal"
    
    exceptions:
      - condition: "holder.situation == 'invalidité'"
        effect: "no_tax"
      - condition: "holder.situation == 'licenciement'"
        effect: "no_tax"
        
  - id: pea_after_5_years
    name: "PEA withdrawal after 5 years"
    legal_source: "CGI Art. 157-5° bis"
    confidence: 0.99
    
    conditions:
      - field: "envelope.type"
        operator: "equals"
        value: "PEA"
      - field: "envelope.age_years"
        operator: "greater_or_equal"
        value: 5
      - field: "event.type"
        operator: "equals"
        value: "withdrawal"
    
    effects:
      - type: "tax"
        name: "social_charges_only"
        rate: 0.172
        base: "withdrawal.gains_portion"
        description: "Prélèvements sociaux only (17.2%)"
      - type: "envelope_action"
        action: "partial_withdrawal_allowed"
        description: "PEA can remain open after partial withdrawal"
```

### 4.2 Rule Loader

```python
class RuleLoader:
    def __init__(self, rules_dir: Path):
        self.rules_dir = rules_dir
        self.rules_cache: Dict[str, Rule] = {}
    
    def load_all(self) -> Dict[str, Rule]:
        """Load all rules from YAML files."""
        
        rules = {}
        
        # Load base rules
        for yaml_file in (self.rules_dir / "base").glob("*.yaml"):
            rules.update(self.load_file(yaml_file))
        
        # Load generated rules (user-specific)
        for yaml_file in (self.rules_dir / "generated").glob("*.yaml"):
            rules.update(self.load_file(yaml_file))
        
        self.rules_cache = rules
        return rules
    
    def load_file(self, path: Path) -> Dict[str, Rule]:
        """Load rules from a single YAML file."""
        
        with open(path) as f:
            data = yaml.safe_load(f)
        
        rules = {}
        for rule_data in data.get("rules", []):
            rule = Rule.from_dict(rule_data)
            rules[rule.id] = rule
        
        return rules
    
    def find_applicable_rules(
        self, 
        entity: Entity, 
        event: Event
    ) -> List[Rule]:
        """Find all rules that apply to an entity and event."""
        
        applicable = []
        
        for rule in self.rules_cache.values():
            if rule.matches(entity, event):
                applicable.append(rule)
        
        # Sort by specificity (more conditions = more specific)
        return sorted(applicable, key=lambda r: len(r.conditions), reverse=True)
```

### 4.3 Rule Generator (AI)

```python
class RuleGenerator:
    def __init__(self, claude_client):
        self.claude = claude_client
    
    async def generate_rule(
        self, 
        entity: DetectedEntity,
        context: WorldState
    ) -> GeneratedRule:
        """Use Claude to generate a structured rule for an entity."""
        
        prompt = f"""
        Detected entity: {entity.type} - {entity.name}
        Attributes: {json.dumps(entity.attributes, indent=2)}
        User context: {context.summary()}
        
        Generate a YAML rule following this exact schema:
        
        ```yaml
        id: {entity.type}_{entity.id}
        type: {entity.type}
        confidence: [0.0-1.0 based on certainty]
        
        instance:
          # Entity-specific attributes
          
        rules_applied:
          - id: [rule_id]
            legal_source: "[CGI Article if known]"
            trigger: [what activates this rule]
            effect: [tax rate, action, etc.]
            
        opportunities:
          - id: [opportunity_id]
            potential_savings: [amount in EUR]
            deadline: [date if applicable]
            priority: [HIGH/MEDIUM/LOW]
            
        questions_pending:
          - field: [missing field name]
            question: "[Question in French]"
            required: [true/false]
        ```
        
        Be precise about French tax law. If uncertain, set lower confidence.
        Include legal sources (CGI, BOFiP) when known.
        """
        
        response = await self.claude.complete(prompt)
        
        # Parse YAML from response
        yaml_content = self.extract_yaml(response)
        rule_data = yaml.safe_load(yaml_content)
        
        return GeneratedRule.from_dict(rule_data)
```

---

## 6. Entity Detection

### 5.1 Entity Types

| Type | Examples | Key Attributes |
|------|----------|----------------|
| `envelope` | PEA, AV, PER, CTO | value, gains, opening_date |
| `debt` | Student loan, mortgage | amount, rate, term, deferral |
| `income` | Salary, freelance, rental | amount, frequency, stability |
| `expense` | Rent, insurance, subscriptions | amount, frequency, essential |
| `status` | Student, employee, freelance | start_date, constraints |
| `property` | Real estate, vehicle | value, location, use |
| `project` | Akiya, startup, side-project | phases, costs, revenues |

### 5.2 Detection Flow

```python
class EntityDetector:
    def __init__(self, claude_client):
        self.claude = claude_client
    
    async def detect(self, message: str, context: WorldState) -> List[DetectedEntity]:
        """Detect financial entities in a user message."""
        
        prompt = f"""
        User message: "{message}"
        
        Current known entities: {[e.summary() for e in context.all_entities()]}
        
        Identify any financial entities mentioned. For each entity, provide:
        
        ```json
        {{
          "entities": [
            {{
              "type": "envelope|debt|income|expense|status|property|project",
              "name": "descriptive name",
              "attributes": {{
                "key": "value or null if not mentioned"
              }},
              "confidence": 0.0-1.0,
              "source_text": "exact quote from message"
            }}
          ]
        }}
        ```
        
        Only include entities actually mentioned. Set attribute to null if not specified.
        """
        
        response = await self.claude.complete(prompt)
        data = json.loads(self.extract_json(response))
        
        return [DetectedEntity.from_dict(e) for e in data["entities"]]
```

---

## 7. Scenario Management

### 6.1 Scenario Branching

```python
class ScenarioManager:
    def __init__(self, engine: FinancialEngine):
        self.engine = engine
    
    def branch(
        self, 
        base_scenario: Scenario, 
        what_if: str,
        variations: List[Dict]
    ) -> List[Scenario]:
        """Create branched scenarios from a what-if question."""
        
        branches = []
        
        for variation in variations:
            # Clone base scenario
            new_scenario = base_scenario.clone()
            new_scenario.name = variation["name"]
            new_scenario.description = variation["description"]
            
            # Apply the variation
            for event in variation["events"]:
                new_scenario.add_event(Event.from_dict(event))
            
            # Re-simulate from branch point
            new_scenario.states = self.engine.simulate(
                new_scenario.state_at_branch,
                months=variation.get("horizon_months", 120)
            )
            
            branches.append(new_scenario)
        
        return branches
    
    def compare(self, scenarios: List[Scenario]) -> Comparison:
        """Compare multiple scenarios side by side."""
        
        return Comparison(
            scenarios=scenarios,
            metrics={
                "final_patrimony": [s.final_patrimony() for s in scenarios],
                "passive_income": [s.passive_income_at_end() for s in scenarios],
                "risk_score": [s.calculate_risk() for s in scenarios],
                "time_to_goal": [s.time_to_financial_independence() for s in scenarios],
            },
            charts={
                "patrimony_evolution": self.build_patrimony_chart(scenarios),
                "income_evolution": self.build_income_chart(scenarios),
            }
        )
```

### 6.2 Scenario Storage

```json
// data/scenarios/scenario_001.json
{
  "id": "scenario_001",
  "name": "CDI + Akiya Japan",
  "created_at": "2025-12-15T10:30:00Z",
  "branch_point": "2026-01-01",
  "branch_from": null,
  
  "initial_state": {
    "capital": 47000,
    "envelopes": [...],
    "debts": [...]
  },
  
  "events": [
    {
      "date": "2027-01-01",
      "type": "status_change",
      "from": "student",
      "to": "employed"
    },
    {
      "date": "2027-06-01",
      "type": "module_start",
      "module_id": "akiya_ski_lodge"
    }
  ],
  
  "policies_timeline": [
    {
      "start": "2027-01-01",
      "end": "2030-12-31",
      "policies": {
        "lifestyle_level": 2,
        "savings_rate": 0.35
      }
    }
  ],
  
  "generated_rules": [
    "pea_ethan_001",
    "pret_etudiant_ethan_001"
  ],
  
  "simulation_results": {
    "final_date": "2035-12-31",
    "final_patrimony": 245000,
    "passive_income_monthly": 1200
  }
}
```

---

## 8. API Endpoints

### 7.1 Onboarding

```
POST /api/onboarding/message
{
  "session_id": "uuid",
  "message": "J'ai un PEA chez Yomoni avec 58k€ dont 16k€ de plus-value"
}

Response:
{
  "response": "Parfait ! Pour calculer précisément l'avantage fiscal...",
  "entities_detected": [
    {
      "type": "envelope",
      "name": "PEA Yomoni",
      "attributes": {"value": 58000, "gains": 16000},
      "confidence": 0.95
    }
  ],
  "rules_generated": ["pea_ethan_001"],
  "questions_pending": [
    {
      "field": "opening_date",
      "question": "Quelle est la date d'ouverture exacte de ton PEA ?"
    }
  ],
  "opportunities_detected": [...]
}
```

### 7.2 What-If

```
POST /api/whatif
{
  "session_id": "uuid",
  "scenario_id": "scenario_001",
  "question": "Et si je cassais mon PEA maintenant pour financer l'Akiya ?"
}

Response:
{
  "analysis": "Je vois que ton PEA atteint sa maturité fiscale en juillet 2026...",
  "branches": [
    {
      "name": "Casser PEA maintenant",
      "description": "Liquidité immédiate, perte avantage fiscal",
      "key_metrics": {
        "capital_immediate": 53616,
        "tax_paid": 4800,
        "patrimony_2030": 89000
      }
    },
    {
      "name": "Attendre juillet 2026",
      "description": "Préserver l'avantage fiscal, retarder Akiya",
      "key_metrics": {
        "capital_july_2026": 55666,
        "tax_paid": 2752,
        "patrimony_2030": 94000
      }
    }
  ],
  "recommendation": "Le scénario 2 est optimal financièrement (+5000€)..."
}
```

### 7.3 Scenarios

```
GET /api/scenarios
POST /api/scenarios
GET /api/scenarios/{id}
PUT /api/scenarios/{id}
DELETE /api/scenarios/{id}
POST /api/scenarios/{id}/simulate
POST /api/scenarios/compare
```

---

## 9. Frontend Components

### 8.1 Component Tree

```
App
├── OnboardingChat
│   ├── MessageList
│   │   ├── UserMessage
│   │   └── AIMessage
│   │       ├── TextContent
│   │       ├── EntityCard
│   │       ├── OpportunityAlert
│   │       └── QuestionPrompt
│   └── InputBar
│
├── Dashboard
│   ├── PatrimonyWidget
│   ├── CashFlowWidget
│   ├── OpportunitiesList
│   └── TimelinePreview
│
├── ScenarioBuilder
│   ├── Timeline
│   │   ├── TimeAxis
│   │   ├── ModuleBlock (draggable)
│   │   └── EventMarker
│   ├── ModuleCatalog
│   └── PolicyEditor
│
└── CompareView
    ├── ScenarioSelector
    ├── MetricsTable
    └── ComparisonCharts
```

### 8.2 Key UI Patterns

**Confidence Indicator**:
```jsx
<ConfidenceIndicator level={0.75}>
  <span>Based on AI estimation</span>
</ConfidenceIndicator>
```

**Opportunity Card**:
```jsx
<OpportunityCard
  title="PEA Maturity"
  savings={2048}
  deadline="2026-07-01"
  priority="HIGH"
  onExplore={() => openWhatIf("wait_for_pea_maturity")}
/>
```

**Scenario Branch Selector**:
```jsx
<BranchSelector
  branches={whatIfBranches}
  onSelect={(branch) => loadScenario(branch.id)}
  compareMode={true}
/>
```

---

## Appendix: Test Fixtures

For development and testing, create profiles in `data/fixtures/`. The system must be **completely generic** — these are examples only.

### Example Profile Structure

```yaml
# data/fixtures/test_profile_student.yaml
user_id: test_student_001
description: "Young professional transitioning from studies to work"

profile:
  age: 24
  location: FR
  
status:
  current: student
  graduation_date: 2027-01-15

envelopes:
  - type: PEA
    value: 50000
    gains: 15000
    opening_date: 2021-07-01

debts:
  - type: student_loan
    initial: 50000
    rate: 0.01
    deferral_end: 2027-01-01
    term_months: 120

goals:
  - type: financial_independence
    target_passive_income: 3000
```

### Test Scenarios to Cover

| Scenario | Key Features | Tests |
|----------|--------------|-------|
| Student → Employee | Status transition, loan deferral end | Tax brackets, debt payments |
| Freelance | Variable income, quarterly taxes | Income variance, Monte Carlo |
| Real Estate | Rental income, vacancy risk | Cash flow, tax optimization |
| Multi-envelope | PEA + AV + PER | Tax optimization across envelopes |
| International | Cross-border income/assets | Convention fiscale, residency |

### Rule Coverage Checklist

- [ ] PEA (before/after 5 years)
- [ ] Assurance Vie (before/after 8 years, abattement 4600€)
- [ ] PER (deduction, exit taxation)
- [ ] Income tax brackets (updated yearly)
- [ ] Social charges (17.2%)
- [ ] Micro-entreprise (thresholds, abatements)
- [ ] LMNP basics
- [ ] Student loan with deferral

---

## Appendix: Glossary (French Tax Terms)

| Term | French | Meaning |
|------|--------|---------|
| PEA | Plan d'Épargne en Actions | Tax-advantaged stock investment account (5-year maturity) |
| AV | Assurance Vie | Life insurance investment (8-year maturity) |
| PER | Plan d'Épargne Retraite | Retirement savings plan |
| CTO | Compte-Titres Ordinaire | Regular brokerage account (no tax advantage) |
| PFU | Prélèvement Forfaitaire Unique | Flat tax of 30% on capital gains |
| IR | Impôt sur le Revenu | Income tax |
| PS | Prélèvements Sociaux | Social charges (17.2%) |
| Plus-value | Capital gain | Profit from investments |
| Différé | Deferral period | Grace period before loan payments start |
| LMNP | Loueur Meublé Non Pro | Non-professional furnished rental |

## Key Concepts Quick Reference

- **WorldState**: Complete financial snapshot at a moment in time
- **Monte Carlo**: Run simulation 1000x with random variations → range of outcomes
- **P10/P50/P90**: 10th/50th/90th percentiles (pessimistic/median/optimistic)

---

*Document created December 2025 — Version 1.2*
