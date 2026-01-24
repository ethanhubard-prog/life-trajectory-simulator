"""
Rule Loader - Parses YAML rules into Python objects.

Rules are the heart of the self-building engine.
They're stored as YAML (data, not code) and loaded at runtime.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional
import yaml


@dataclass
class Condition:
    """A condition that must be met for a rule to apply."""
    field: str          # e.g., "envelope.type", "envelope.age_years"
    operator: str       # "equals", "less_than", "greater_or_equal", etc.
    value: Any          # The value to compare against

    def evaluate(self, context: dict) -> bool:
        """
        Evaluate this condition against a context.

        Args:
            context: Dict with entity and event data

        Returns:
            True if condition is met
        """
        # Navigate to the field value
        actual = self._get_field_value(context, self.field)
        if actual is None:
            return False

        # Compare based on operator
        if self.operator == "equals":
            return actual == self.value
        elif self.operator == "not_equals":
            return actual != self.value
        elif self.operator == "less_than":
            return actual < self.value
        elif self.operator == "less_or_equal":
            return actual <= self.value
        elif self.operator == "greater_than":
            return actual > self.value
        elif self.operator == "greater_or_equal":
            return actual >= self.value
        elif self.operator == "in":
            return actual in self.value
        elif self.operator == "not_in":
            return actual not in self.value

        return False

    def _get_field_value(self, context: dict, field_path: str) -> Any:
        """Navigate nested dict/object to get field value."""
        parts = field_path.split(".")
        current = context

        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            elif hasattr(current, part):
                current = getattr(current, part)
            else:
                return None

            if current is None:
                return None

        return current


@dataclass
class Effect:
    """An effect that a rule produces when triggered."""
    type: str           # "tax", "envelope_action", "income_modifier", etc.
    name: str           # Human-readable name
    description: str

    # Type-specific fields
    rate: Optional[Decimal] = None      # For tax effects
    base: Optional[str] = None          # What the rate applies to
    action: Optional[str] = None        # For action effects
    amount: Optional[Decimal] = None    # For fixed amount effects

    def apply(self, context: dict) -> dict:
        """
        Apply this effect to a context.

        Returns a dict describing the result.
        """
        result = {
            "type": self.type,
            "name": self.name,
            "description": self.description
        }

        if self.type == "tax":
            # Calculate tax based on rate and base
            base_value = self._get_base_value(context, self.base)
            if base_value and self.rate:
                tax_amount = base_value * self.rate
                result["tax_amount"] = tax_amount
                result["rate"] = self.rate
                result["base_value"] = base_value

        elif self.type == "envelope_action":
            result["action"] = self.action

        return result

    def _get_base_value(self, context: dict, base_path: str) -> Optional[Decimal]:
        """Get the base value for tax calculation."""
        if not base_path:
            return None

        parts = base_path.split(".")
        current = context

        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            elif hasattr(current, part):
                current = getattr(current, part)
            else:
                return None

        if isinstance(current, (int, float)):
            return Decimal(str(current))
        elif isinstance(current, Decimal):
            return current

        return None


@dataclass
class Rule:
    """
    A fiscal or financial rule.

    Rules are loaded from YAML and applied by the engine.
    They don't calculate anything themselves - they describe
    what should happen under certain conditions.
    """
    id: str
    name: str
    description: str

    # Source and confidence
    legal_source: Optional[str] = None  # e.g., "CGI Art. 157-5° bis"
    confidence: float = 1.0

    # Conditions and effects
    conditions: list[Condition] = field(default_factory=list)
    effects: list[Effect] = field(default_factory=list)

    # Exceptions (conditions that negate the rule)
    exceptions: list[Condition] = field(default_factory=list)

    # Metadata
    version: str = "2024"
    generated: bool = False
    generated_at: Optional[date] = None

    def matches(self, context: dict) -> bool:
        """
        Check if this rule applies to the given context.

        All conditions must be met, and no exceptions must apply.
        """
        # Check all conditions
        for condition in self.conditions:
            if not condition.evaluate(context):
                return False

        # Check no exceptions apply
        for exception in self.exceptions:
            if exception.evaluate(context):
                return False

        return True

    def apply(self, context: dict) -> list[dict]:
        """
        Apply all effects of this rule.

        Returns list of effect results.
        """
        results = []
        for effect in self.effects:
            result = effect.apply(context)
            result["rule_id"] = self.id
            result["legal_source"] = self.legal_source
            results.append(result)
        return results

    @classmethod
    def from_dict(cls, data: dict) -> "Rule":
        """Create a Rule from a dictionary (parsed YAML)."""
        conditions = [
            Condition(
                field=c["field"],
                operator=c["operator"],
                value=c["value"]
            )
            for c in data.get("conditions", [])
        ]

        effects = [
            Effect(
                type=e["type"],
                name=e.get("name", ""),
                description=e.get("description", ""),
                rate=Decimal(str(e["rate"])) if "rate" in e else None,
                base=e.get("base"),
                action=e.get("action"),
                amount=Decimal(str(e["amount"])) if "amount" in e else None
            )
            for e in data.get("effects", [])
        ]

        exceptions = [
            Condition(
                field=ex.get("field", ""),
                operator=ex.get("operator", "equals"),
                value=ex.get("value", "")
            )
            for ex in data.get("exceptions", [])
            if "condition" not in ex  # Skip string-based exceptions for now
        ]

        return cls(
            id=data["id"],
            name=data.get("name", data["id"]),
            description=data.get("description", ""),
            legal_source=data.get("legal_source"),
            confidence=data.get("confidence", 1.0),
            conditions=conditions,
            effects=effects,
            exceptions=exceptions,
            version=data.get("version", "2024"),
            generated=data.get("generated", False)
        )


class RuleLoader:
    """
    Loads rules from YAML files.

    Rules are organized in directories:
    - base/: Common rules (tax brackets, envelope rules)
    - generated/: User-specific rules created by AI
    """

    def __init__(self, rules_dir: Path):
        self.rules_dir = rules_dir
        self.rules_cache: dict[str, Rule] = {}

    def load_all(self) -> dict[str, Rule]:
        """Load all rules from YAML files."""
        rules = {}

        # Load base rules
        base_dir = self.rules_dir / "base"
        if base_dir.exists():
            for yaml_file in base_dir.glob("*.yaml"):
                rules.update(self.load_file(yaml_file))

        # Load generated rules (user-specific)
        generated_dir = self.rules_dir / "generated"
        if generated_dir.exists():
            for yaml_file in generated_dir.glob("*.yaml"):
                rules.update(self.load_file(yaml_file))

        self.rules_cache = rules
        return rules

    def load_file(self, path: Path) -> dict[str, Rule]:
        """Load rules from a single YAML file."""
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if data is None:
            return {}

        rules = {}
        for rule_data in data.get("rules", []):
            rule = Rule.from_dict(rule_data)
            rules[rule.id] = rule

        return rules

    def find_applicable_rules(
        self,
        context: dict,
        rule_type: Optional[str] = None
    ) -> list[Rule]:
        """
        Find all rules that apply to a given context.

        Args:
            context: Dict with entity, event, and state data
            rule_type: Optional filter by rule type

        Returns:
            List of matching rules, sorted by specificity
        """
        applicable = []

        for rule in self.rules_cache.values():
            if rule.matches(context):
                applicable.append(rule)

        # Sort by specificity (more conditions = more specific = higher priority)
        return sorted(applicable, key=lambda r: len(r.conditions), reverse=True)

    def get_rule(self, rule_id: str) -> Optional[Rule]:
        """Get a specific rule by ID."""
        return self.rules_cache.get(rule_id)
