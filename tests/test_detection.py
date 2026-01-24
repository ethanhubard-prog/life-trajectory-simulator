"""
Tests for Entity Detection.

Run with: pytest tests/test_detection.py -v
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from detection.entities import EntityDetector, EntityType


class TestEntityDetector:
    """Tests for the EntityDetector."""

    def setup_method(self):
        """Create detector for each test."""
        self.detector = EntityDetector()

    # === ENVELOPE DETECTION ===

    def test_detect_pea_simple(self):
        """Detects a simple PEA mention."""
        entities = self.detector.detect("J'ai un PEA")

        assert len(entities) == 1
        assert entities[0].type == EntityType.ENVELOPE
        assert entities[0].subtype == "PEA"

    def test_detect_pea_with_broker(self):
        """Detects PEA with broker name."""
        entities = self.detector.detect("J'ai un PEA chez Boursorama")

        assert len(entities) == 1
        assert entities[0].subtype == "PEA"
        assert entities[0].attributes.get("broker") == "Boursorama"

    def test_detect_pea_with_amount(self):
        """Detects PEA with value."""
        entities = self.detector.detect("Mon PEA vaut 58000€")

        assert len(entities) == 1
        assert entities[0].attributes.get("current_value") == 58000

    def test_detect_pea_with_k_amount(self):
        """Detects amounts with 'k' notation (58k€ = 58000€)."""
        entities = self.detector.detect("J'ai un PEA avec 58k€")

        assert len(entities) == 1
        assert entities[0].attributes.get("current_value") == 58000

    def test_detect_pea_with_gains(self):
        """Detects PEA with gains/plus-value."""
        entities = self.detector.detect(
            "J'ai un PEA chez Yomoni avec 58k€ dont 16k€ de plus-value"
        )

        assert len(entities) == 1
        entity = entities[0]
        assert entity.attributes.get("current_value") == 58000
        assert entity.attributes.get("gains") == 16000
        assert entity.attributes.get("total_contributions") == 42000

    def test_detect_assurance_vie(self):
        """Detects Assurance Vie."""
        entities = self.detector.detect("J'ai une assurance vie chez Linxea")

        assert len(entities) == 1
        assert entities[0].subtype == "AV"
        assert entities[0].attributes.get("broker") == "Linxea"

    def test_detect_per(self):
        """Detects PER (Plan Épargne Retraite)."""
        entities = self.detector.detect("Mon PER contient 15000€")

        assert len(entities) == 1
        assert entities[0].subtype == "PER"

    def test_detect_cto(self):
        """Detects CTO (Compte-Titres)."""
        entities = self.detector.detect("J'ai un compte-titres chez Degiro")

        assert len(entities) == 1
        assert entities[0].subtype == "CTO"

    # === DEBT DETECTION ===

    def test_detect_student_loan(self):
        """Detects student loan."""
        entities = self.detector.detect("J'ai un prêt étudiant de 50000€")

        assert len(entities) == 1
        assert entities[0].type == EntityType.DEBT
        assert entities[0].subtype == "student_loan"
        assert entities[0].attributes.get("amount") == 50000

    def test_detect_student_loan_with_rate(self):
        """Detects student loan with interest rate."""
        entities = self.detector.detect(
            "Mon prêt étudiant de 50k€ à 1%"
        )

        assert len(entities) == 1
        assert entities[0].attributes.get("amount") == 50000
        assert entities[0].attributes.get("interest_rate") == 0.01

    def test_detect_mortgage(self):
        """Detects mortgage/home loan."""
        entities = self.detector.detect("J'ai un prêt immobilier")

        assert len(entities) == 1
        assert entities[0].subtype == "mortgage"

    # === STATUS DETECTION ===

    def test_detect_student_status(self):
        """Detects student status."""
        entities = self.detector.detect("Je suis étudiant en master")

        assert len(entities) == 1
        assert entities[0].type == EntityType.STATUS
        assert entities[0].subtype == "student"

    def test_detect_employed_status(self):
        """Detects employed status."""
        entities = self.detector.detect("Je suis salarié en CDI")

        assert len(entities) == 1
        assert entities[0].subtype == "employed"

    def test_detect_freelance_status(self):
        """Detects freelance status."""
        entities = self.detector.detect("Je suis freelance")

        assert len(entities) == 1
        assert entities[0].subtype == "freelance"

    def test_detect_auto_entrepreneur(self):
        """Detects auto-entrepreneur status."""
        entities = self.detector.detect("Je suis auto-entrepreneur")

        assert len(entities) == 1
        assert entities[0].subtype == "micro_entrepreneur"

    # === MULTIPLE ENTITIES ===

    def test_detect_multiple_entities(self):
        """Detects multiple entities in one message."""
        text = """
        Je suis étudiant, j'ai un PEA chez Boursorama avec 25k€
        et un prêt étudiant de 40k€ à 0.5%
        """
        entities = self.detector.detect(text)

        types = {e.type for e in entities}
        assert EntityType.STATUS in types
        assert EntityType.ENVELOPE in types
        assert EntityType.DEBT in types

    # === MISSING FIELDS ===

    def test_missing_fields_pea(self):
        """Identifies missing required fields for PEA."""
        entities = self.detector.detect("J'ai un PEA")

        assert len(entities) == 1
        missing = entities[0].missing_fields

        # PEA requires opening_date and current_value
        assert "opening_date" in missing
        assert "current_value" in missing

    def test_missing_fields_with_value(self):
        """Less missing fields when value is provided."""
        entities = self.detector.detect("J'ai un PEA avec 50k€")

        missing = entities[0].missing_fields
        assert "opening_date" in missing
        assert "current_value" not in missing

    # === QUESTION GENERATION ===

    def test_generate_questions(self):
        """Generates questions for missing fields."""
        entities = self.detector.detect("J'ai un PEA chez Yomoni")
        questions = self.detector.generate_questions(entities)

        # Should have questions for opening_date and current_value
        assert len(questions) >= 2

        fields_asked = {q.field for q in questions}
        assert "opening_date" in fields_asked
        assert "current_value" in fields_asked

    def test_questions_are_in_french(self):
        """Generated questions should be in French."""
        entities = self.detector.detect("J'ai un PEA")
        questions = self.detector.generate_questions(entities)

        # At least one question should contain French words
        all_text = " ".join(q.question for q in questions)
        assert "date" in all_text.lower() or "quel" in all_text.lower()


class TestComplexScenarios:
    """Tests for complex, real-world scenarios."""

    def setup_method(self):
        self.detector = EntityDetector()

    def test_full_profile_description(self):
        """Parse a complete user profile description."""
        text = """
        Salut ! Je suis étudiant en dernière année, je finis en janvier 2027.
        J'ai un PEA chez Yomoni avec environ 58k€ dont 16k€ de plus-value,
        ouvert en juillet 2021.
        J'ai aussi un prêt étudiant de 50000€ à 1% avec un différé jusqu'à
        la fin de mes études, ensuite je rembourse 438€/mois pendant 10 ans.
        """

        entities = self.detector.detect(text)

        # Should find: student status, PEA, student loan
        assert len(entities) >= 3

        # Check PEA details
        pea = next((e for e in entities if e.subtype == "PEA"), None)
        assert pea is not None
        assert pea.attributes.get("broker") == "Yomoni"
        assert pea.attributes.get("current_value") == 58000
        assert pea.attributes.get("gains") == 16000

        # Check loan details
        loan = next((e for e in entities if e.subtype == "student_loan"), None)
        assert loan is not None


class TestFuzzyMatching:
    """Tests for fuzzy matching / typo tolerance."""

    def setup_method(self):
        self.detector = EntityDetector()

    def test_pea_typo_pae(self):
        """Detects PEA even when typed as PAE (transposition)."""
        entities = self.detector.detect("J'ai un PAE chez Yomoni")

        assert len(entities) == 1
        assert entities[0].type == EntityType.ENVELOPE
        assert entities[0].subtype == "PEA"
        assert entities[0].attributes.get("broker") == "Yomoni"

    def test_assurance_vie_typo(self):
        """Detects assurance vie with typo."""
        entities = self.detector.detect("J'ai une assurnace vie")

        assert len(entities) == 1
        assert entities[0].subtype == "AV"

    def test_pret_etudiant_no_accents(self):
        """Detects pret etudiant without accents."""
        entities = self.detector.detect("Mon pret etudiant de 30000 euros")

        assert len(entities) == 1
        assert entities[0].type == EntityType.DEBT
        assert entities[0].subtype == "student_loan"
        assert entities[0].attributes.get("amount") == 30000

    def test_pret_etudiant_no_false_positive_student(self):
        """'pret etudiant' should NOT trigger student status."""
        entities = self.detector.detect("Mon pret etudiant de 50000 euros")

        # Should only have debt, not status
        assert len(entities) == 1
        assert entities[0].type == EntityType.DEBT

    def test_cdi_no_false_positive_cdd(self):
        """CDI should NOT also match CDD."""
        entities = self.detector.detect("Je suis salarie en CDI")

        # Should only have one status
        status_entities = [e for e in entities if e.type == EntityType.STATUS]
        assert len(status_entities) == 1
        assert status_entities[0].subtype == "employed"

    def test_salarie_no_accent(self):
        """Detects salarie without accent."""
        entities = self.detector.detect("Je suis salarie")

        assert len(entities) == 1
        assert entities[0].subtype == "employed"

    def test_freelance_independant(self):
        """Detects independant as freelance."""
        entities = self.detector.detect("Je suis independant")

        assert len(entities) == 1
        assert entities[0].subtype == "freelance"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
