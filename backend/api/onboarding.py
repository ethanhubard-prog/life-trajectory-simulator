"""
Onboarding API - Handles the conversational profile building.

This is where users describe their financial situation in natural language,
and the system:
1. Detects entities (PEA, loans, status...)
2. Generates rules
3. Asks follow-up questions
4. Builds their WorldState

Example conversation:
    User: "J'ai un PEA chez Yomoni avec 58k€"
    System: Detects PEA, asks for opening date
    User: "Ouvert en juillet 2021"
    System: Generates complete PEA rule with maturity date
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional
import uuid

from detection.entities import EntityDetector, DetectedEntity, Question, EntityType
from detection.rule_generator import RuleGenerator, GeneratedRule
from engine.models import (
    WorldState, Envelope, Debt, IncomeSource, LifePolicies,
    EnvelopeType, DebtType, EmploymentStatus
)


@dataclass
class ConversationMessage:
    """A single message in the conversation."""
    role: str  # "user" or "assistant"
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    entities_detected: list[DetectedEntity] = field(default_factory=list)
    rules_generated: list[str] = field(default_factory=list)


@dataclass
class OnboardingSession:
    """
    An onboarding conversation session.

    Tracks the user's profile as it's being built through conversation.
    """
    id: str
    started_at: datetime
    messages: list[ConversationMessage] = field(default_factory=list)

    # Accumulated data
    detected_entities: list[DetectedEntity] = field(default_factory=list)
    generated_rules: list[GeneratedRule] = field(default_factory=list)
    pending_questions: list[Question] = field(default_factory=list)

    # The WorldState being built
    world_state: Optional[WorldState] = None

    def __post_init__(self):
        """Initialize WorldState if not provided."""
        if self.world_state is None:
            self.world_state = WorldState(
                current_date=date.today(),
                start_date=date.today(),
                capital=Decimal("0")
            )


class OnboardingManager:
    """
    Manages the onboarding conversation flow.

    Coordinates between:
    - EntityDetector (finds things in messages)
    - RuleGenerator (creates YAML rules)
    - WorldState (the profile being built)
    """

    def __init__(
        self,
        rules_dir: Path,
        use_ai: bool = False,
        api_key: Optional[str] = None
    ):
        """
        Initialize the onboarding manager.

        Args:
            rules_dir: Where to save generated rules
            use_ai: Whether to use Claude API for rule generation
            api_key: Anthropic API key (optional if in env)
        """
        self.rules_dir = rules_dir
        self.detector = EntityDetector()
        self.generator = RuleGenerator(use_ai=use_ai, api_key=api_key)

        # Active sessions
        self.sessions: dict[str, OnboardingSession] = {}

    def create_session(self) -> OnboardingSession:
        """Create a new onboarding session."""
        session = OnboardingSession(
            id=str(uuid.uuid4()),
            started_at=datetime.now()
        )
        self.sessions[session.id] = session

        # Add welcome message
        welcome = ConversationMessage(
            role="assistant",
            content=self._get_welcome_message()
        )
        session.messages.append(welcome)

        return session

    def process_message(
        self,
        session_id: str,
        user_message: str
    ) -> dict:
        """
        Process a user message and return response.

        This is the main entry point for the conversation.

        Args:
            session_id: The session to process in
            user_message: What the user said

        Returns:
            Dict with response, detected entities, questions, etc.
        """
        session = self.sessions.get(session_id)
        if not session:
            raise ValueError(f"Session {session_id} not found")

        # Record user message
        user_msg = ConversationMessage(
            role="user",
            content=user_message
        )
        session.messages.append(user_msg)

        # 1. Detect entities in the message
        entities = self.detector.detect(user_message)
        user_msg.entities_detected = entities

        # 2. Check if this answers a pending question
        answered = self._check_pending_questions(session, user_message, entities)

        # 3. Add new entities to session
        for entity in entities:
            if not self._entity_exists(session, entity):
                session.detected_entities.append(entity)

        # 4. Generate rules for new entities
        new_rules = []
        for entity in entities:
            if entity.type.value in ["envelope", "debt"]:  # Only generate for these types
                rule = self.generator.generate(entity)
                session.generated_rules.append(rule)
                new_rules.append(rule)
                user_msg.rules_generated.append(rule.id)

                # Save rule to disk
                rule.save(self.rules_dir)

        # 5. Update WorldState with detected entities
        self._update_world_state(session, entities)

        # 6. Collect questions for missing data
        new_questions = self.detector.generate_questions(entities)
        for q in new_questions:
            if not self._question_exists(session, q):
                session.pending_questions.append(q)

        # 7. Generate response
        response = self._generate_response(session, entities, new_rules, answered)

        # Record assistant response
        assistant_msg = ConversationMessage(
            role="assistant",
            content=response["message"]
        )
        session.messages.append(assistant_msg)

        return response

    def _check_pending_questions(
        self,
        session: OnboardingSession,
        message: str,
        entities: list[DetectedEntity]
    ) -> list[Question]:
        """Check if the message answers any pending questions."""
        answered = []
        message_lower = message.lower()

        for question in session.pending_questions[:]:  # Copy to allow removal
            # Check for date answers
            if question.field == "opening_date":
                date_match = self._extract_date(message)
                if date_match:
                    # Update the relevant entity
                    self._update_entity_field(session, question.entity_id, "opening_date", date_match)
                    answered.append(question)
                    session.pending_questions.remove(question)

            # Check for amount answers
            elif question.field in ["current_value", "amount", "monthly_payment"]:
                amount = self._extract_amount(message)
                if amount:
                    self._update_entity_field(session, question.entity_id, question.field, amount)
                    answered.append(question)
                    session.pending_questions.remove(question)

        return answered

    def _extract_date(self, text: str) -> Optional[str]:
        """Extract a date from text."""
        import re

        # Patterns for French dates
        patterns = [
            # "juillet 2021", "mars 2020"
            r"(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+(\d{4})",
            # "07/2021", "7/2021"
            r"(\d{1,2})/(\d{4})",
            # "2021-07-01"
            r"(\d{4})-(\d{2})-(\d{2})",
        ]

        month_map = {
            "janvier": 1, "février": 2, "mars": 3, "avril": 4,
            "mai": 5, "juin": 6, "juillet": 7, "août": 8,
            "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12
        }

        for pattern in patterns:
            match = re.search(pattern, text.lower())
            if match:
                groups = match.groups()

                if len(groups) == 2:
                    if groups[0] in month_map:
                        # French month name
                        month = month_map[groups[0]]
                        year = int(groups[1])
                    else:
                        # MM/YYYY
                        month = int(groups[0])
                        year = int(groups[1])
                    return f"{year}-{month:02d}-01"

                elif len(groups) == 3:
                    # YYYY-MM-DD
                    return f"{groups[0]}-{groups[1]}-{groups[2]}"

        return None

    def _extract_amount(self, text: str) -> Optional[float]:
        """Extract a monetary amount from text."""
        import re

        pattern = r"(\d+(?:[.,]\d+)?)\s*(?:k|K)?\s*(?:€|euros?|EUR)?"
        match = re.search(pattern, text)

        if match:
            amount_str = match.group(1).replace(",", ".")
            amount = float(amount_str)

            if "k" in text.lower():
                amount *= 1000

            return amount

        return None

    def _update_entity_field(
        self,
        session: OnboardingSession,
        entity_id: str,
        field: str,
        value: any
    ):
        """Update a field on an existing entity."""
        for entity in session.detected_entities:
            if f"{entity.type.value}_{entity.subtype}" == entity_id:
                entity.attributes[field] = value
                if field in entity.missing_fields:
                    entity.missing_fields.remove(field)
                break

    def _entity_exists(self, session: OnboardingSession, entity: DetectedEntity) -> bool:
        """Check if a similar entity already exists."""
        for existing in session.detected_entities:
            if existing.type == entity.type and existing.subtype == entity.subtype:
                # Could be more sophisticated (allow multiple PEAs, etc.)
                return True
        return False

    def _question_exists(self, session: OnboardingSession, question: Question) -> bool:
        """Check if this question is already pending."""
        for existing in session.pending_questions:
            if existing.field == question.field and existing.entity_id == question.entity_id:
                return True
        return False

    def _update_world_state(
        self,
        session: OnboardingSession,
        entities: list[DetectedEntity]
    ):
        """Update the WorldState with detected entities."""
        state = session.world_state

        for entity in entities:
            attrs = entity.attributes

            if entity.type == EntityType.ENVELOPE:
                envelope = Envelope(
                    id=f"{entity.subtype.lower()}_{session.id[:8]}",
                    type=EnvelopeType[entity.subtype] if entity.subtype in EnvelopeType.__members__ else EnvelopeType.CTO,
                    broker=attrs.get("broker", "Unknown"),
                    current_value=Decimal(str(attrs.get("current_value", 0))),
                    total_contributions=Decimal(str(attrs.get("total_contributions", attrs.get("current_value", 0)))),
                    opening_date=self._parse_date(attrs.get("opening_date")) or date.today()
                )
                # Don't duplicate
                if not any(e.id == envelope.id for e in state.envelopes):
                    state.envelopes.append(envelope)

            elif entity.type == EntityType.DEBT:
                debt_type = DebtType.STUDENT_LOAN if entity.subtype == "student_loan" else DebtType.OTHER
                debt = Debt(
                    id=f"{entity.subtype}_{session.id[:8]}",
                    type=debt_type,
                    initial_amount=Decimal(str(attrs.get("amount", 0))),
                    remaining_amount=Decimal(str(attrs.get("remaining_amount", attrs.get("amount", 0)))),
                    interest_rate=Decimal(str(attrs.get("interest_rate", 0))),
                    start_date=date.today(),
                    end_date=self._parse_date(attrs.get("end_date")) or date(2035, 1, 1),
                    monthly_payment=Decimal(str(attrs.get("monthly_payment", 0))),
                    deferral_end=self._parse_date(attrs.get("deferral_end"))
                )
                if not any(d.id == debt.id for d in state.debts):
                    state.debts.append(debt)

            elif entity.type == EntityType.STATUS:
                status_map = {
                    "student": EmploymentStatus.STUDENT,
                    "employed": EmploymentStatus.EMPLOYED,
                    "freelance": EmploymentStatus.FREELANCE,
                    "micro_entrepreneur": EmploymentStatus.FREELANCE,
                    "unemployed": EmploymentStatus.UNEMPLOYED,
                }
                state.employment_status = status_map.get(entity.subtype, EmploymentStatus.EMPLOYED)

    def _parse_date(self, date_str: Optional[str]) -> Optional[date]:
        """Parse a date string to date object."""
        if not date_str or date_str == "UNKNOWN":
            return None

        try:
            if isinstance(date_str, date):
                return date_str
            return datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return None

    def _generate_response(
        self,
        session: OnboardingSession,
        entities: list[DetectedEntity],
        new_rules: list[GeneratedRule],
        answered: list[Question]
    ) -> dict:
        """Generate the response to send back to the user."""

        messages = []

        # Acknowledge detected entities
        if entities:
            entity_names = [e.name for e in entities]
            messages.append(f"J'ai bien noté : {', '.join(entity_names)}.")

        # Acknowledge answered questions
        if answered:
            messages.append("Merci pour ces informations !")

        # Note any opportunities
        for rule in new_rules:
            if "opportunities" in rule.yaml_content and "potential_gain" in rule.yaml_content:
                messages.append("J'ai détecté une opportunité d'optimisation fiscale !")

        # Ask next pending question
        next_question = None
        if session.pending_questions:
            next_q = session.pending_questions[0]
            messages.append(next_q.question)
            next_question = next_q

        # If no questions, summarize or ask for more
        if not messages:
            messages.append("D'accord ! Tu as d'autres éléments à me partager ? (revenus, autres placements, projets...)")
        elif not next_question:
            messages.append("Autre chose à ajouter ?")

        return {
            "message": " ".join(messages),
            "entities_detected": [e.to_dict() for e in entities],
            "rules_generated": [r.id for r in new_rules],
            "pending_questions": [
                {"field": q.field, "question": q.question}
                for q in session.pending_questions
            ],
            "world_state_summary": self._summarize_world_state(session.world_state),
            "next_question": {
                "field": next_question.field,
                "question": next_question.question
            } if next_question else None
        }

    def _summarize_world_state(self, state: WorldState) -> dict:
        """Create a summary of the current WorldState."""
        return {
            "capital": float(state.capital),
            "total_patrimony": float(state.total_patrimony),
            "employment_status": state.employment_status.value,
            "envelopes_count": len(state.envelopes),
            "debts_count": len(state.debts),
            "envelopes": [
                {
                    "type": e.type.value,
                    "broker": e.broker,
                    "value": float(e.current_value)
                }
                for e in state.envelopes
            ],
            "debts": [
                {
                    "type": d.type.value,
                    "remaining": float(d.remaining_amount)
                }
                for d in state.debts
            ]
        }

    def _get_welcome_message(self) -> str:
        """Get the welcome message for new sessions."""
        return """Salut ! Je suis ton assistant pour simuler ta trajectoire financière.

Parle-moi de ta situation : revenus, placements (PEA, assurance-vie...), dettes, projets...

Par exemple : "J'ai un PEA chez Boursorama avec 25000€" ou "Je suis étudiant avec un prêt de 40k€"."""

    def get_session(self, session_id: str) -> Optional[OnboardingSession]:
        """Get a session by ID."""
        return self.sessions.get(session_id)
