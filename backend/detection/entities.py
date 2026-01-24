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

Detection modes:
1. Fuzzy matching — Handles typos (PAE→PEA, assurnace→assurance)
2. Regex patterns — Precise extraction of amounts, dates, etc.
3. AI-powered (future) — Ollama for complex/ambiguous cases
"""

from dataclasses import dataclass, field
from enum import Enum
import re
from typing import Any

from rapidfuzz import fuzz, process

# Import Ollama client (optional, for intelligent detection)
try:
    from .ollama_client import OllamaClient, OllamaEntityDetector
    OLLAMA_AVAILABLE = True
except ImportError:
    OLLAMA_AVAILABLE = False


class EntityType(str, Enum):
    """Types of financial entities we can detect."""
    ENVELOPE = "envelope"      # PEA, AV, PER, CTO
    DEBT = "debt"              # Loans, mortgages
    INCOME = "income"          # Salary, freelance, rental
    EXPENSE = "expense"        # Recurring costs
    STATUS = "status"          # Student, employed, freelance
    PROPERTY = "property"      # Real estate
    PROJECT = "project"        # Life projects (Akiya, startup, etc.)


# === FUZZY MATCHING CONFIGURATION ===
# Known terms for fuzzy matching (handles typos)
FUZZY_TERMS = {
    # Envelopes
    "envelope": {
        "pea": ["pea", "pae", "plan epargne action", "plan d'epargne en actions"],
        "av": ["assurance vie", "assurance-vie", "av", "assurnace vie", "asurence vie"],
        "per": ["per", "plan epargne retraite", "perp", "perin", "percol"],
        "cto": ["cto", "compte titre", "compte-titre", "compte titres ordinaire"],
        "livret": ["livret a", "livret", "ldds", "lep", "livret jeune"],
    },
    # Debts
    "debt": {
        "student_loan": ["pret etudiant", "prêt étudiant", "emprunt etudiant", "credit etudiant"],
        "mortgage": ["pret immobilier", "prêt immobilier", "credit immo", "emprunt maison"],
        "consumer": ["credit conso", "pret conso", "credit consommation", "pret auto"],
    },
    # Status
    "status": {
        "student": ["etudiant", "étudiant", "etudiante", "étudiante"],
        "employed": ["salarie", "salarié", "salariée", "cdi", "en cdi"],
        "employed_temp": ["cdd", "en cdd", "interim", "intérim"],
        "freelance": ["freelance", "independant", "indépendant", "indépendante"],
        "micro_entrepreneur": ["auto entrepreneur", "auto-entrepreneur", "micro entrepreneur"],
        "unemployed": ["chomage", "chômage", "demandeur emploi", "sans emploi"],
    }
}

# Minimum confidence threshold for fuzzy matches
FUZZY_THRESHOLD = 75  # 75% similarity required


class FuzzyMatcher:
    """
    Fuzzy string matching for financial terms.

    Handles typos like:
    - "PAE" → "PEA" (transposition)
    - "assurnace vie" → "assurance vie" (typo)
    - "pret etudant" → "prêt étudiant" (missing accent + typo)
    """

    def __init__(self, threshold: int = FUZZY_THRESHOLD):
        self.threshold = threshold
        self._build_index()

    def _build_index(self):
        """Build flat index of all known terms."""
        self.term_index: dict[str, tuple[str, str]] = {}  # term -> (category, subtype)

        for category, subtypes in FUZZY_TERMS.items():
            for subtype, variants in subtypes.items():
                for variant in variants:
                    self.term_index[variant.lower()] = (category, subtype)

    def find_match(self, text: str) -> list[tuple[str, str, int, str]]:
        """
        Find all fuzzy matches in text.

        Returns:
            List of (category, subtype, confidence, matched_text) tuples
        """
        matches = []
        text_lower = text.lower()

        # Try to find each known term in the text
        for term, (category, subtype) in self.term_index.items():
            # Use partial ratio for substring matching
            result = process.extractOne(
                term,
                [text_lower],
                scorer=fuzz.partial_ratio,
                score_cutoff=self.threshold
            )

            if result:
                score = result[1]
                # Find approximate position of match
                matched_text = self._find_matched_substring(text_lower, term)
                if matched_text:
                    # Get position for overlap detection
                    pos = text_lower.find(matched_text)
                    matches.append((category, subtype, score, matched_text, pos))

        # Remove duplicates and overlapping matches
        unique_matches = self._filter_overlapping_matches(matches)

        return unique_matches

    def _filter_overlapping_matches(
        self, matches: list[tuple[str, str, int, str, int]]
    ) -> list[tuple[str, str, int, str]]:
        """
        Filter out overlapping and duplicate matches.

        Rules:
        1. Keep highest confidence per (category, subtype)
        2. If two matches overlap in text, keep the longer/more specific one
        3. "etudiant" in "pret etudiant" should not match status
        """
        # First pass: dedupe by (category, subtype)
        by_key: dict[tuple[str, str], tuple[str, str, int, str, int]] = {}
        for cat, sub, score, matched, pos in matches:
            key = (cat, sub)
            if key not in by_key or score > by_key[key][2]:
                by_key[key] = (cat, sub, score, matched, pos)

        candidates = list(by_key.values())

        # Second pass: remove overlapping matches (prefer debt over status when overlapping)
        # This handles "pret etudiant" matching both debt and student status
        filtered = []
        used_ranges: list[tuple[int, int, str]] = []  # (start, end, category)

        # Sort by: category priority (debt > status), then by confidence descending
        priority = {"debt": 0, "envelope": 1, "status": 2}
        candidates.sort(key=lambda x: (priority.get(x[0], 99), -x[2]))

        # Track which subtypes we've already matched per category
        matched_subtypes: dict[str, set[str]] = {}

        # Conflicting subtypes (only one should match)
        conflicts = {
            "employed": {"employed_temp"},  # CDI conflicts with CDD
            "employed_temp": {"employed"},
        }

        for cat, sub, score, matched, pos in candidates:
            match_start = pos
            match_end = pos + len(matched)

            # Check if this overlaps with existing matches
            overlaps = False
            for start, end, existing_cat in used_ranges:
                # Check overlap
                if match_start < end and match_end > start:
                    # Overlaps! Only allow if same category
                    if cat != existing_cat:
                        overlaps = True
                        break

            # Check for conflicting subtypes already matched
            if cat not in matched_subtypes:
                matched_subtypes[cat] = set()

            conflicting = conflicts.get(sub, set())
            if conflicting & matched_subtypes[cat]:
                # A conflicting subtype already matched, skip this one
                continue

            if not overlaps:
                filtered.append((cat, sub, score, matched))
                used_ranges.append((match_start, match_end, cat))
                matched_subtypes[cat].add(sub)

        return filtered

    def _find_matched_substring(self, text: str, term: str) -> str | None:
        """Find the substring in text that best matches term."""
        words = text.split()
        term_words = term.split()
        term_len = len(term_words)

        best_match = None
        best_score = 0

        # Slide window over text
        for i in range(len(words) - term_len + 1):
            window = " ".join(words[i:i + term_len])
            score = fuzz.ratio(window, term)
            if score > best_score and score >= self.threshold:
                best_score = score
                best_match = window

        # Also try single words for short terms
        if term_len == 1:
            for word in words:
                score = fuzz.ratio(word, term)
                if score > best_score and score >= self.threshold:
                    best_score = score
                    best_match = word

        return best_match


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

    Uses a hybrid 3-layer approach:
    1. Fuzzy matching — Fast, catches typos (PAE→PEA, assurnace→assurance)
    2. Ollama LLM — Intelligent, for complex/ambiguous cases
    3. Regex patterns — Extracts amounts, dates, rates

    Example usage:
        detector = EntityDetector()
        entities = detector.detect("J'ai un PAE chez Boursorama avec 25000€")
        # Returns: [DetectedEntity(type=ENVELOPE, subtype="PEA", ...)]
        # Note: "PAE" typo is corrected to "PEA"
    """

    def __init__(
        self,
        fuzzy_threshold: int = FUZZY_THRESHOLD,
        use_ollama: bool = True,
        ollama_model: str = "mistral-nemo"
    ):
        """Initialize with fuzzy matcher, Ollama client, and regex patterns."""
        self.fuzzy_matcher = FuzzyMatcher(threshold=fuzzy_threshold)
        self.use_ollama = use_ollama and OLLAMA_AVAILABLE
        self.ollama_detector = None

        if self.use_ollama:
            try:
                client = OllamaClient(model=ollama_model)
                if client.is_available():
                    self.ollama_detector = OllamaEntityDetector(client)
            except Exception:
                self.ollama_detector = None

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

        Uses hybrid approach:
        1. Fuzzy matching for entity types (handles typos)
        2. Regex for extracting amounts, rates, dates

        Args:
            text: User message in French

        Returns:
            List of detected entities with their attributes
        """
        entities = []
        text_lower = text.lower()

        # Step 1: Fuzzy matching for entity detection (handles typos)
        fuzzy_matches = self.fuzzy_matcher.find_match(text)

        for category, subtype, confidence, matched_text in fuzzy_matches:
            entity = self._create_entity_from_fuzzy(
                category, subtype, confidence / 100.0, matched_text, text
            )
            if entity:
                entities.append(entity)

        # Step 2: If no fuzzy matches or low confidence, try Ollama
        avg_confidence = sum(e.confidence for e in entities) / len(entities) if entities else 0

        if (not entities or avg_confidence < 0.7) and self.ollama_detector:
            ollama_result = self._detect_with_ollama(text)
            if ollama_result:
                # Merge Ollama results with fuzzy results
                entities = self._merge_detections(entities, ollama_result)

        # Step 3: If still no matches, fall back to regex (for edge cases)
        if not entities:
            entities.extend(self._detect_envelopes(text, text_lower))
            entities.extend(self._detect_debts(text, text_lower))
            entities.extend(self._detect_status(text, text_lower))

        # Step 3: Extract amounts and enrich entities (always use regex)
        self._extract_amounts(text, entities)

        # Step 4: Extract broker names (regex for "chez X")
        self._extract_brokers(text, entities)

        # Step 5: Identify missing required fields
        self._identify_missing_fields(entities)

        return entities

    def _create_entity_from_fuzzy(
        self, category: str, subtype: str, confidence: float, matched_text: str, full_text: str
    ) -> DetectedEntity | None:
        """Create a DetectedEntity from a fuzzy match."""

        # Map category to EntityType
        type_map = {
            "envelope": EntityType.ENVELOPE,
            "debt": EntityType.DEBT,
            "status": EntityType.STATUS,
        }

        entity_type = type_map.get(category)
        if not entity_type:
            return None

        # Friendly names
        name_map = {
            # Envelopes
            "pea": "PEA",
            "av": "Assurance Vie",
            "per": "PER",
            "cto": "Compte-Titres",
            "livret": "Livret",
            # Debts
            "student_loan": "Prêt étudiant",
            "mortgage": "Prêt immobilier",
            "consumer": "Crédit consommation",
            # Status
            "student": "Étudiant",
            "employed": "Salarié CDI",
            "employed_temp": "Salarié CDD",
            "freelance": "Freelance",
            "micro_entrepreneur": "Auto-entrepreneur",
            "unemployed": "Demandeur d'emploi",
        }

        return DetectedEntity(
            type=entity_type,
            subtype=subtype.upper() if entity_type == EntityType.ENVELOPE else subtype,
            name=name_map.get(subtype, subtype),
            attributes={},
            confidence=confidence,
            source_text=matched_text,
        )

    def _detect_with_ollama(self, text: str) -> list[DetectedEntity]:
        """Use Ollama LLM for intelligent entity detection."""
        if not self.ollama_detector:
            return []

        try:
            result = self.ollama_detector.detect(text)
            if "error" in result:
                return []

            entities = []
            for entity_data in result.get("entities", []):
                entity = self._ollama_entity_to_detected(entity_data)
                if entity:
                    entities.append(entity)

            return entities
        except Exception:
            return []

    def _ollama_entity_to_detected(self, data: dict) -> DetectedEntity | None:
        """Convert Ollama response entity to DetectedEntity."""
        type_map = {
            "envelope": EntityType.ENVELOPE,
            "debt": EntityType.DEBT,
            "income": EntityType.INCOME,
            "expense": EntityType.EXPENSE,
            "status": EntityType.STATUS,
            "property": EntityType.PROPERTY,
            "project": EntityType.PROJECT,
        }

        entity_type = type_map.get(data.get("type", "").lower())
        if not entity_type:
            return None

        return DetectedEntity(
            type=entity_type,
            subtype=data.get("subtype", "unknown"),
            name=data.get("name", "Unknown"),
            attributes=data.get("attributes", {}),
            confidence=data.get("confidence", 0.8),
            source_text=data.get("source_text", ""),
        )

    def _merge_detections(
        self, fuzzy_entities: list[DetectedEntity], ollama_entities: list[DetectedEntity]
    ) -> list[DetectedEntity]:
        """Merge fuzzy and Ollama detections, preferring higher confidence."""
        # Create a map by (type, subtype)
        merged = {}

        # Add fuzzy results first
        for entity in fuzzy_entities:
            key = (entity.type, entity.subtype.lower())
            merged[key] = entity

        # Add Ollama results, keeping higher confidence
        for entity in ollama_entities:
            key = (entity.type, entity.subtype.lower())
            if key not in merged or entity.confidence > merged[key].confidence:
                merged[key] = entity

        return list(merged.values())

    def _extract_brokers(self, text: str, entities: list[DetectedEntity]) -> None:
        """Extract broker names for envelope entities using 'chez X' pattern."""
        broker_pattern = re.compile(r"chez\s+(\w+)", re.IGNORECASE)

        for entity in entities:
            if entity.type == EntityType.ENVELOPE and "broker" not in entity.attributes:
                # Find "chez X" near the entity's source text
                entity_pos = text.lower().find(entity.source_text.lower())
                if entity_pos == -1:
                    entity_pos = 0

                # Look for broker within 100 chars after entity mention
                search_region = text[entity_pos:entity_pos + 100]
                match = broker_pattern.search(search_region)
                if match:
                    broker = match.group(1).capitalize()
                    # Filter out common false positives
                    if broker.lower() not in ["de", "le", "la", "les", "un", "une", "des", "mon", "ma"]:
                        entity.attributes["broker"] = broker
                        entity.name = f"{entity.name} {broker}"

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
