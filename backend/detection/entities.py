"""
Entity Detection - Identifies financial entities from natural language.

This module extracts structured data from user messages like:
    "J'ai un PEA chez Yomoni avec 58k€ dont 16k€ de plus-value"

Becomes:
    DetectedEntity(type="envelope", subtype="PEA", attributes={
        "broker": "Yomoni",
        "current_value": 58000,
        "gains": 16000
    })

The detection can work in two modes:
1. Local (rule-based) — Fast, works offline, limited accuracy
2. AI-powered — Uses Claude API for complex cases
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
import re
from typing import Any, Optional


class EntityType(str, Enum):
    """Types of financial entities we can detect."""
    ENVELOPE = "envelope"      # PEA, AV, PER, CTO
    DEBT = "debt"              # Loans, mortgages
    INCOME = "income"          # Salary, freelance, rental
    EXPENSE = "expense"        # Recurring costs
    STATUS = "status"          # Student, employed, freelance
    PROPERTY = "property"      # Real estate
    PROJECT = "project"        # Life projects (Akiya, startup, etc.)


@dataclass
class DetectedEntity:
    """
    A financial entity detected from user input.

    Attributes:
        type: Category (envelope, debt, income, etc.)
        subtype: Specific type (PEA, student_loan, salary, etc.)
        name: Human-readable name
        attributes: Key-value pairs of detected data
        confidence: How sure we are (0.0 to 1.0)
        source_text: The exact text that triggered detection
        missing_fields: Data we still need to ask about
    """
    type: EntityType
    subtype: str
    name: str
    attributes: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.8
    source_text: str = ""
    missing_fields: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "type": self.type.value,
            "subtype": self.subtype,
            "name": self.name,
            "attributes": self.attributes,
            "confidence": self.confidence,
            "source_text": self.source_text,
            "missing_fields": self.missing_fields
        }


@dataclass
class Question:
    """
    A question to ask the user for missing information.

    Generated when we detect an entity but lack required data.
    """
    field: str              # Which attribute we need
    question: str           # The question in natural language
    entity_id: str          # Which entity this is for
    required: bool = True   # Is this blocking?
    options: list[str] = field(default_factory=list)  # Suggested answers if applicable


class EntityDetector:
    """
    Detects financial entities from natural language text.

    Uses pattern matching for common French financial terms.
    For complex cases, can be extended with AI detection.

    Example usage:
        detector = EntityDetector()
        entities = detector.detect("J'ai un PEA chez Boursorama avec 25000€")
        # Returns: [DetectedEntity(type=ENVELOPE, subtype="PEA", ...)]
    """

    def __init__(self):
        """Initialize with detection patterns."""
        self._setup_patterns()

    def _setup_patterns(self):
        """
        Setup regex patterns for entity detection.

        These patterns match common French financial expressions.
        Order matters — more specific patterns should come first.
        """

        # === ENVELOPE PATTERNS ===
        # Matches: "PEA", "un PEA", "mon PEA chez Boursorama"
        self.envelope_patterns = [
            # PEA with optional details (including common typo "PAE")
            # Only capture broker after "chez" to avoid capturing "de", "avec", etc.
            {
                "pattern": r"(?:un |mon |le )?(?:PEA|PAE)(?:-PME)?(?:\s+chez\s+(\w+))?",
                "subtype": "PEA",
                "extract": ["broker"]
            },
            # Assurance Vie - don't capture "de", "d'", "avec", "environ" as broker
            {
                "pattern": r"(?:une |mon |ma |l[' ])?assurance[- ]vie(?:\s+chez\s+(\w+))?",
                "subtype": "AV",
                "extract": ["broker"]
            },
            # PER (Plan Épargne Retraite)
            {
                "pattern": r"(?:un |mon |le )?PER(?:IN|COL|P)?(?:\s+(?:chez\s+)?(\w+))?",
                "subtype": "PER",
                "extract": ["broker"]
            },
            # CTO (Compte-Titres Ordinaire)
            {
                "pattern": r"(?:un |mon |le )?(?:CTO|compte[- ]titres?)(?:\s+(?:chez\s+)?(\w+))?",
                "subtype": "CTO",
                "extract": ["broker"]
            },
            # Livret A, LDDS, LEP
            {
                "pattern": r"(?:un |mon |le )?(?:livret\s*A|LDDS|LEP|livret\s+jeune)",
                "subtype": "LIVRET",
                "extract": []
            },
        ]

        # === DEBT PATTERNS ===
        # Note: Patterns accept both accented and non-accented versions
        # (e.g., "prêt" or "pret", "étudiant" or "etudiant")
        self.debt_patterns = [
            # Student loan
            {
                "pattern": r"(?:un |mon |le )?(?:prêt|pret|emprunt)\s+[eé]tudiant",
                "subtype": "student_loan",
                "extract": []
            },
            # Mortgage
            {
                "pattern": r"(?:un |mon |le )?(?:prêt|pret|emprunt|crédit|credit)\s+(?:immobilier|immo|maison|appartement)",
                "subtype": "mortgage",
                "extract": []
            },
            # Consumer loan
            {
                "pattern": r"(?:un |mon |le )?(?:prêt|pret|crédit|credit)\s+(?:conso|consommation|auto|voiture)",
                "subtype": "consumer",
                "extract": []
            },
        ]

        # === STATUS PATTERNS ===
        # Note: Patterns require context (je suis, actuellement) to avoid false positives
        # Example: "prêt étudiant" should NOT match student status
        # Also accept non-accented versions (etudiant, salarie, etc.)
        self.status_patterns = [
            # Student: must have "je suis" or "actuellement" to avoid matching "prêt étudiant"
            {"pattern": r"(?:je suis|actuellement|encore)\s+[eé]tudiant(?:e)?", "subtype": "student"},
            # Employed: "salarié" or "en CDI" with context
            {"pattern": r"(?:je suis |actuellement )?salari[eé](?:e)?(?:\s+en\s+(?:CDI|CDD))?", "subtype": "employed"},
            {"pattern": r"(?:je suis |j'ai un |actuellement en )CDI\b", "subtype": "employed"},
            {"pattern": r"(?:je suis |j'ai un |actuellement en )CDD\b", "subtype": "employed_temp"},
            # Freelance
            {"pattern": r"(?:je suis |actuellement )?(?:freelance|ind[eé]pendant(?:e)?)", "subtype": "freelance"},
            # Auto-entrepreneur
            {"pattern": r"(?:je suis |actuellement )?auto[- ]entrepreneur", "subtype": "micro_entrepreneur"},
            # Unemployed
            {"pattern": r"(?:je suis |actuellement )?(?:au ch[oô]mage|demandeur d'emploi)", "subtype": "unemployed"},
        ]

        # === AMOUNT PATTERNS ===
        # Matches: "58k€", "58 000€", "58000 euros", "58,5k€", "17 187€"
        # Note: French uses spaces as thousand separators (17 187)
        self.amount_pattern = re.compile(
            r"(\d+(?:[\s.,]\d+)?)\s*(?:k|K)?\s*(?:€|euros?|EUR)",
            re.IGNORECASE
        )

        # Matches gains/plus-values in both formats:
        # - "16k€ de plus-value" (amount before)
        # - "plus value de 17 187€" (amount after)
        self.gains_pattern = re.compile(
            r"(?:(?:dont\s+)?(\d+(?:[\s.,]\d+)?)\s*(?:k|K)?\s*(?:€|euros?)?\s*(?:de\s+)?(?:plus[- ]?values?|gains?|bénéfices?)|"
            r"(?:plus[- ]?values?|gains?|bénéfices?)\s+(?:de\s+)?(\d+(?:[\s.,]\d+)?)\s*(?:k|K)?\s*(?:€|euros?))",
            re.IGNORECASE
        )

        # Interest rate: "1%", "0.5%", "taux de 1,5%"
        self.rate_pattern = re.compile(
            r"(?:taux\s+(?:de\s+)?)?(\d+(?:[.,]\d+)?)\s*%",
            re.IGNORECASE
        )

        # Duration: "10 ans", "120 mois"
        self.duration_pattern = re.compile(
            r"(\d+)\s*(?:ans?|années?|mois)",
            re.IGNORECASE
        )

    def detect(self, text: str) -> list[DetectedEntity]:
        """
        Detect all financial entities in a text.

        Args:
            text: User message in French

        Returns:
            List of detected entities with their attributes
        """
        entities = []
        text_lower = text.lower()

        # Detect envelopes (PEA, AV, etc.)
        entities.extend(self._detect_envelopes(text, text_lower))

        # Detect debts
        entities.extend(self._detect_debts(text, text_lower))

        # Detect status
        entities.extend(self._detect_status(text, text_lower))

        # Extract amounts and enrich entities
        self._extract_amounts(text, entities)

        # Identify missing required fields
        self._identify_missing_fields(entities)

        return entities

    def _detect_envelopes(self, text: str, text_lower: str) -> list[DetectedEntity]:
        """Detect investment envelopes (PEA, AV, PER, CTO)."""
        entities = []

        for pattern_info in self.envelope_patterns:
            pattern = pattern_info["pattern"]
            matches = re.finditer(pattern, text, re.IGNORECASE)

            for match in matches:
                subtype = pattern_info["subtype"]
                attributes = {}

                # Extract broker if captured
                if pattern_info["extract"] and match.lastindex:
                    broker = match.group(1)
                    if broker:
                        attributes["broker"] = broker.capitalize()

                entity = DetectedEntity(
                    type=EntityType.ENVELOPE,
                    subtype=subtype,
                    name=f"{subtype}" + (f" {attributes.get('broker', '')}" if 'broker' in attributes else ""),
                    attributes=attributes,
                    source_text=match.group(0),
                    confidence=0.9
                )
                entities.append(entity)

        return entities

    def _detect_debts(self, text: str, text_lower: str) -> list[DetectedEntity]:
        """Detect debts (loans, mortgages)."""
        entities = []

        for pattern_info in self.debt_patterns:
            pattern = pattern_info["pattern"]
            matches = re.finditer(pattern, text, re.IGNORECASE)

            for match in matches:
                subtype = pattern_info["subtype"]

                # Friendly names in French
                name_map = {
                    "student_loan": "Prêt étudiant",
                    "mortgage": "Prêt immobilier",
                    "consumer": "Crédit consommation"
                }

                entity = DetectedEntity(
                    type=EntityType.DEBT,
                    subtype=subtype,
                    name=name_map.get(subtype, subtype),
                    attributes={},
                    source_text=match.group(0),
                    confidence=0.85
                )
                entities.append(entity)

        return entities

    def _detect_status(self, text: str, text_lower: str) -> list[DetectedEntity]:
        """Detect employment/life status."""
        entities = []

        for pattern_info in self.status_patterns:
            pattern = pattern_info["pattern"]
            match = re.search(pattern, text, re.IGNORECASE)

            if match:
                subtype = pattern_info["subtype"]

                name_map = {
                    "student": "Étudiant",
                    "employed": "Salarié CDI",
                    "employed_temp": "Salarié CDD",
                    "freelance": "Freelance",
                    "micro_entrepreneur": "Auto-entrepreneur",
                    "unemployed": "Demandeur d'emploi"
                }

                entity = DetectedEntity(
                    type=EntityType.STATUS,
                    subtype=subtype,
                    name=name_map.get(subtype, subtype),
                    attributes={},
                    source_text=match.group(0),
                    confidence=0.9
                )
                entities.append(entity)

        return entities

    def _extract_amounts(self, text: str, entities: list[DetectedEntity]) -> None:
        """
        Extract monetary amounts and associate them with the NEAREST entity.

        Handles formats like: 58k€, 58000€, 58 000 euros
        Each amount is assigned to the entity that appears closest to it in the text.
        """
        # Find all amounts with their positions
        amounts = []
        for match in self.amount_pattern.finditer(text):
            # Remove spaces (French thousand separator) and normalize decimal
            amount_str = match.group(1).replace(" ", "").replace(",", ".")
            amount = float(amount_str)

            # Check if it's in thousands (k)
            full_match = match.group(0).lower()
            if "k" in full_match:
                amount *= 1000

            amounts.append({
                "value": amount,
                "position": match.start(),
                "text": match.group(0),
                "used": False
            })

        # Find entity positions in text
        entity_positions = []
        for entity in entities:
            # Find where this entity's source_text appears in the original text
            pos = text.lower().find(entity.source_text.lower())
            if pos == -1:
                pos = 0
            entity_positions.append({
                "entity": entity,
                "position": pos
            })

        # Find gains with position (handles both "16k€ de plus-value" and "plus value de 17€")
        gains_match = self.gains_pattern.search(text)
        gains_info = None
        if gains_match:
            # Group 1 is amount before "plus-value", Group 2 is amount after
            gains_str = gains_match.group(1) or gains_match.group(2)
            if gains_str:
                # Remove spaces (French thousand separator) and normalize
                gains_str = gains_str.replace(" ", "").replace(",", ".")
                gains_value = float(gains_str)
                if "k" in gains_match.group(0).lower():
                    gains_value *= 1000
                gains_info = {"value": gains_value, "position": gains_match.start()}

        # Find interest rates with position
        rate_matches = list(self.rate_pattern.finditer(text))

        # For each entity, find the closest amount AFTER the entity mention
        for ep in entity_positions:
            entity = ep["entity"]
            entity_pos = ep["position"]

            if entity.type == EntityType.ENVELOPE:
                # Find the closest amount after this entity
                best_amount = None
                best_distance = float('inf')

                for amount in amounts:
                    if amount["used"]:
                        continue
                    # Prefer amounts that come AFTER the entity mention
                    distance = amount["position"] - entity_pos
                    if 0 <= distance < best_distance:
                        best_distance = distance
                        best_amount = amount

                if best_amount:
                    entity.attributes["current_value"] = best_amount["value"]
                    best_amount["used"] = True

                # Find gains near this entity
                if gains_info:
                    gains_distance = gains_info["position"] - entity_pos
                    # Only associate gains if they're reasonably close (within 200 chars)
                    if 0 <= gains_distance < 200:
                        entity.attributes["gains"] = gains_info["value"]
                        if "current_value" in entity.attributes:
                            entity.attributes["total_contributions"] = (
                                entity.attributes["current_value"] - gains_info["value"]
                            )

            elif entity.type == EntityType.DEBT:
                # Find the closest amount after this entity
                best_amount = None
                best_distance = float('inf')

                for amount in amounts:
                    if amount["used"]:
                        continue
                    distance = amount["position"] - entity_pos
                    if 0 <= distance < best_distance:
                        best_distance = distance
                        best_amount = amount

                if best_amount:
                    entity.attributes["amount"] = best_amount["value"]
                    best_amount["used"] = True

                # Find interest rate near this entity
                for rate_match in rate_matches:
                    rate_distance = rate_match.start() - entity_pos
                    if 0 <= rate_distance < 200:  # Within 200 chars
                        rate_str = rate_match.group(1).replace(",", ".")
                        entity.attributes["interest_rate"] = float(rate_str) / 100
                        break

    def _identify_missing_fields(self, entities: list[DetectedEntity]) -> None:
        """
        Identify required fields that are missing for each entity.

        This determines what questions we need to ask the user.
        """
        required_fields = {
            EntityType.ENVELOPE: {
                "PEA": ["opening_date", "current_value"],
                "AV": ["opening_date", "current_value"],
                "PER": ["opening_date", "current_value"],
                "CTO": ["current_value"],
                "LIVRET": ["current_value"],
            },
            EntityType.DEBT: {
                "student_loan": ["amount", "interest_rate", "monthly_payment", "end_date"],
                "mortgage": ["amount", "interest_rate", "monthly_payment", "end_date"],
                "consumer": ["amount", "interest_rate", "monthly_payment"],
            }
        }

        for entity in entities:
            if entity.type in required_fields:
                subtype_fields = required_fields[entity.type].get(
                    entity.subtype,
                    []
                )

                entity.missing_fields = [
                    field for field in subtype_fields
                    if field not in entity.attributes
                ]

    def generate_questions(self, entities: list[DetectedEntity]) -> list[Question]:
        """
        Generate questions to ask the user for missing information.

        Returns natural-sounding French questions.
        """
        questions = []

        # Question templates in French
        question_templates = {
            "opening_date": "Quelle est la date d'ouverture de ton {entity_name} ?",
            "current_value": "Quel est le montant actuel de ton {entity_name} ?",
            "amount": "Quel est le montant de ton {entity_name} ?",
            "interest_rate": "Quel est le taux d'intérêt de ton {entity_name} ?",
            "monthly_payment": "Quelle est ta mensualité pour ton {entity_name} ?",
            "end_date": "Quelle est la date de fin de remboursement de ton {entity_name} ?",
            "deferral_end": "Jusqu'à quand dure ton différé de remboursement ?",
            "broker": "Chez quel courtier/banque est ton {entity_name} ?",
        }

        for entity in entities:
            for field in entity.missing_fields:
                template = question_templates.get(field)
                if template:
                    question_text = template.format(entity_name=entity.name)
                    questions.append(Question(
                        field=field,
                        question=question_text,
                        entity_id=f"{entity.type.value}_{entity.subtype}",
                        required=field in ["opening_date", "current_value", "amount"]
                    ))

        return questions
