"""
Rule Generator - Creates YAML rules from detected entities using Claude API.

This is the "self-building" part of the engine:
1. User describes their situation
2. EntityDetector finds financial entities
3. RuleGenerator creates YAML rules specific to that user

The generated rules are saved to `backend/rules/generated/` and loaded by the engine.
"""

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional
import yaml

from .entities import DetectedEntity, EntityType


@dataclass
class GeneratedRule:
    """
    A rule generated for a specific user entity.

    Contains both the rule data and metadata about generation.
    """
    id: str
    entity_type: str
    yaml_content: str

    # Generation metadata
    generated_at: datetime
    source_entity: DetectedEntity
    confidence: float

    # What we still need
    questions: list[dict]

    def save(self, rules_dir: Path) -> Path:
        """Save the rule to a YAML file."""
        output_dir = rules_dir / "generated"
        output_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{self.id}.yaml"
        filepath = output_dir / filename

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(self.yaml_content)

        return filepath


class RuleGenerator:
    """
    Generates YAML rules from detected entities.

    Can work in two modes:
    1. Template-based (fast, offline) - Uses pre-defined templates
    2. AI-powered (smart, needs API) - Uses Claude for complex cases

    Example:
        generator = RuleGenerator()
        entity = DetectedEntity(type=ENVELOPE, subtype="PEA", ...)
        rule = generator.generate(entity)
        rule.save(Path("backend/rules"))
    """

    def __init__(self, use_ai: bool = False, api_key: Optional[str] = None):
        """
        Initialize the rule generator.

        Args:
            use_ai: If True, use Claude API for generation
            api_key: Anthropic API key (or reads from ANTHROPIC_API_KEY env var)
        """
        self.use_ai = use_ai
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")

        if use_ai and not self.api_key:
            raise ValueError(
                "AI mode requires ANTHROPIC_API_KEY environment variable or api_key parameter"
            )

        # Load templates for offline mode
        self._load_templates()

    def _load_templates(self):
        """Load rule templates for template-based generation."""

        # PEA template
        self.templates = {
            ("envelope", "PEA"): """# Generated PEA rule for {entity_name}
# Generated: {timestamp}
# Source: User onboarding conversation

rule_set: user_pea_{user_id}
version: "2024"
description: "PEA rules for user's account"

instance:
  id: "{entity_id}"
  type: "PEA"
  broker: "{broker}"
  current_value: {current_value}
  total_contributions: {total_contributions}
  gains: {gains}
  opening_date: "{opening_date}"
  maturity_date: "{maturity_date}"

rules:
  - id: pea_{user_id}_before_maturity
    name: "PEA withdrawal before fiscal maturity"
    legal_source: "CGI Art. 157-5° bis"
    confidence: 0.95

    conditions:
      - field: "envelope.id"
        operator: "equals"
        value: "{entity_id}"
      - field: "current_date"
        operator: "less_than"
        value: "{maturity_date}"
      - field: "event.type"
        operator: "equals"
        value: "withdrawal"

    effects:
      - type: "tax"
        name: "flat_tax"
        rate: 0.30
        base: "withdrawal.gains_portion"
        description: "PFU 30% on gains (12.8% IR + 17.2% PS)"
      - type: "envelope_action"
        action: "close"

  - id: pea_{user_id}_after_maturity
    name: "PEA withdrawal after fiscal maturity"
    legal_source: "CGI Art. 157-5° bis"
    confidence: 0.95

    conditions:
      - field: "envelope.id"
        operator: "equals"
        value: "{entity_id}"
      - field: "current_date"
        operator: "greater_or_equal"
        value: "{maturity_date}"
      - field: "event.type"
        operator: "equals"
        value: "withdrawal"

    effects:
      - type: "tax"
        name: "social_charges_only"
        rate: 0.172
        base: "withdrawal.gains_portion"
        description: "Only social charges 17.2% - no income tax on gains"

opportunities:
  - id: pea_{user_id}_wait_maturity
    title: "Wait for PEA fiscal maturity"
    description: "Withdrawing after {maturity_date} saves {tax_savings}€ in taxes"
    potential_gain: {tax_savings}
    deadline: "{maturity_date}"
    priority: "{priority}"
""",

            ("debt", "student_loan"): """# Generated Student Loan rule for {entity_name}
# Generated: {timestamp}

rule_set: user_student_loan_{user_id}
version: "2024"
description: "Student loan tracking and rules"

instance:
  id: "{entity_id}"
  type: "student_loan"
  initial_amount: {initial_amount}
  remaining_amount: {remaining_amount}
  interest_rate: {interest_rate}
  monthly_payment: {monthly_payment}
  deferral_end: "{deferral_end}"
  end_date: "{end_date}"

rules:
  - id: loan_{user_id}_deferral
    name: "Student loan deferral period"
    confidence: 0.90

    conditions:
      - field: "debt.id"
        operator: "equals"
        value: "{entity_id}"
      - field: "current_date"
        operator: "less_than"
        value: "{deferral_end}"

    effects:
      - type: "payment"
        name: "deferred"
        amount: 0
        description: "No payment during deferral period"

  - id: loan_{user_id}_repayment
    name: "Student loan repayment phase"
    confidence: 0.90

    conditions:
      - field: "debt.id"
        operator: "equals"
        value: "{entity_id}"
      - field: "current_date"
        operator: "greater_or_equal"
        value: "{deferral_end}"
      - field: "current_date"
        operator: "less_or_equal"
        value: "{end_date}"

    effects:
      - type: "payment"
        name: "monthly_payment"
        amount: {monthly_payment}
        description: "Monthly loan repayment"

events:
  - date: "{deferral_end}"
    type: "deferral_end"
    description: "Student loan deferral ends, payments begin"
    impact: "Monthly expense increases by {monthly_payment}€"
""",
        }

    def generate(
        self,
        entity: DetectedEntity,
        user_id: str = "001"
    ) -> GeneratedRule:
        """
        Generate a rule for a detected entity.

        Args:
            entity: The detected entity
            user_id: User identifier for namespacing

        Returns:
            GeneratedRule ready to save
        """
        if self.use_ai:
            return self._generate_with_ai(entity, user_id)
        else:
            return self._generate_from_template(entity, user_id)

    def _generate_from_template(
        self,
        entity: DetectedEntity,
        user_id: str
    ) -> GeneratedRule:
        """Generate rule using pre-defined templates."""

        template_key = (entity.type.value, entity.subtype)
        template = self.templates.get(template_key)

        if not template:
            # Fallback: create a minimal rule
            return self._generate_minimal_rule(entity, user_id)

        # Prepare template variables
        timestamp = datetime.now().isoformat()
        entity_id = f"{entity.subtype.lower()}_{user_id}"

        # Get attributes with defaults
        attrs = entity.attributes
        current_value = attrs.get("current_value", 0)
        gains = attrs.get("gains", 0)
        total_contributions = attrs.get("total_contributions", current_value - gains)

        # Calculate dates
        opening_date = attrs.get("opening_date", "UNKNOWN")
        if opening_date != "UNKNOWN":
            # Calculate maturity (5 years for PEA)
            if isinstance(opening_date, str):
                try:
                    od = datetime.strptime(opening_date, "%Y-%m-%d").date()
                except ValueError:
                    od = date.today()
            else:
                od = opening_date
            maturity_date = date(od.year + 5, od.month, od.day).isoformat()
        else:
            maturity_date = "UNKNOWN"

        # Calculate tax savings opportunity
        tax_savings = round(gains * 0.128, 2) if gains else 0  # 12.8% IR saved
        priority = "HIGH" if tax_savings > 1000 else "MEDIUM" if tax_savings > 100 else "LOW"

        # Format the template
        try:
            yaml_content = template.format(
                entity_name=entity.name,
                entity_id=entity_id,
                user_id=user_id,
                timestamp=timestamp,
                broker=attrs.get("broker", "Unknown"),
                current_value=current_value,
                total_contributions=total_contributions,
                gains=gains,
                opening_date=opening_date,
                maturity_date=maturity_date,
                tax_savings=tax_savings,
                priority=priority,
                # Debt fields
                initial_amount=attrs.get("amount", attrs.get("initial_amount", 0)),
                remaining_amount=attrs.get("remaining_amount", attrs.get("amount", 0)),
                interest_rate=attrs.get("interest_rate", 0),
                monthly_payment=attrs.get("monthly_payment", 0),
                deferral_end=attrs.get("deferral_end", "UNKNOWN"),
                end_date=attrs.get("end_date", "UNKNOWN"),
            )
        except KeyError as e:
            # Missing field - generate minimal rule instead
            return self._generate_minimal_rule(entity, user_id)

        # Identify questions for missing data
        questions = []
        for field in entity.missing_fields:
            questions.append({
                "field": field,
                "question": self._get_question_for_field(field, entity),
                "required": field in ["opening_date", "current_value", "amount"]
            })

        return GeneratedRule(
            id=entity_id,
            entity_type=entity.type.value,
            yaml_content=yaml_content,
            generated_at=datetime.now(),
            source_entity=entity,
            confidence=0.85 if entity.missing_fields else 0.95,
            questions=questions
        )

    def _generate_minimal_rule(
        self,
        entity: DetectedEntity,
        user_id: str
    ) -> GeneratedRule:
        """Generate a minimal rule for unsupported entity types."""

        entity_id = f"{entity.subtype.lower()}_{user_id}"
        timestamp = datetime.now().isoformat()

        yaml_content = f"""# Generated rule for {entity.name}
# Generated: {timestamp}
# Note: This is a minimal rule. More details needed.

instance:
  id: "{entity_id}"
  type: "{entity.subtype}"
  attributes: {json.dumps(entity.attributes, indent=4, default=str)}

status: "incomplete"
missing_data: {json.dumps(entity.missing_fields)}
"""

        return GeneratedRule(
            id=entity_id,
            entity_type=entity.type.value,
            yaml_content=yaml_content,
            generated_at=datetime.now(),
            source_entity=entity,
            confidence=0.5,
            questions=[
                {"field": f, "question": self._get_question_for_field(f, entity), "required": True}
                for f in entity.missing_fields
            ]
        )

    def _generate_with_ai(
        self,
        entity: DetectedEntity,
        user_id: str
    ) -> GeneratedRule:
        """
        Generate rule using Claude API.

        This provides smarter, more contextual rules but requires API access.
        """
        try:
            from anthropic import Anthropic
        except ImportError:
            raise ImportError("anthropic package required for AI mode: pip install anthropic")

        client = Anthropic(api_key=self.api_key)

        prompt = f"""Generate a YAML fiscal rule for this French financial entity:

Type: {entity.type.value}
Subtype: {entity.subtype}
Name: {entity.name}
Detected attributes: {json.dumps(entity.attributes, indent=2, default=str)}
Missing information: {entity.missing_fields}

Requirements:
1. Follow French tax law (CGI references when applicable)
2. Include confidence levels (0.0-1.0)
3. List any tax optimization opportunities
4. Generate questions for missing required data
5. Use this YAML structure:

```yaml
rule_set: user_{entity.subtype.lower()}_{user_id}
version: "2024"

instance:
  id: "..."
  type: "..."
  # detected attributes...

rules:
  - id: "rule_id"
    name: "Rule name"
    legal_source: "CGI Art. XXX" # if known
    confidence: 0.X
    conditions:
      - field: "..."
        operator: "equals|less_than|greater_than|..."
        value: "..."
    effects:
      - type: "tax|payment|action"
        name: "..."
        rate: 0.X  # if tax
        description: "..."

opportunities:
  - id: "..."
    title: "..."
    potential_gain: X
    priority: "HIGH|MEDIUM|LOW"

questions_needed:
  - field: "..."
    question: "Question in French"
    required: true|false
```

Return ONLY the YAML, no explanation."""

        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}]
        )

        yaml_content = response.content[0].text

        # Clean up response (remove markdown code blocks if present)
        if "```yaml" in yaml_content:
            yaml_content = yaml_content.split("```yaml")[1].split("```")[0]
        elif "```" in yaml_content:
            yaml_content = yaml_content.split("```")[1].split("```")[0]

        # Parse to extract questions
        try:
            parsed = yaml.safe_load(yaml_content)
            questions = parsed.get("questions_needed", [])
        except yaml.YAMLError:
            questions = []

        entity_id = f"{entity.subtype.lower()}_{user_id}"

        return GeneratedRule(
            id=entity_id,
            entity_type=entity.type.value,
            yaml_content=yaml_content,
            generated_at=datetime.now(),
            source_entity=entity,
            confidence=0.8,
            questions=questions
        )

    def _get_question_for_field(self, field: str, entity: DetectedEntity) -> str:
        """Get a French question for a missing field."""
        questions = {
            "opening_date": f"Quelle est la date d'ouverture de ton {entity.name} ?",
            "current_value": f"Quel est le montant actuel de ton {entity.name} ?",
            "amount": f"Quel est le montant de ton {entity.name} ?",
            "interest_rate": f"Quel est le taux d'intérêt de ton {entity.name} ?",
            "monthly_payment": f"Quelle est ta mensualité pour {entity.name} ?",
            "end_date": f"Quelle est la date de fin de ton {entity.name} ?",
            "deferral_end": "Jusqu'à quand dure ton différé de remboursement ?",
            "broker": f"Chez quel courtier/banque est ton {entity.name} ?",
            "gains": f"Quelle est ta plus-value actuelle sur {entity.name} ?",
        }
        return questions.get(field, f"Quelle est la valeur de {field} pour {entity.name} ?")
