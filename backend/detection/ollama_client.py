"""
Ollama Client - Local LLM integration for intelligent detection.

Uses Ollama to run local models (Mistral Nemo, etc.) for:
1. Complex entity detection when fuzzy matching is uncertain
2. Scenario generation
3. Rule generation with legal sources

This is Layer 2 in the hybrid detection architecture:
    Fuzzy+Regex (fast) → Ollama (intelligent) → spaCy NER (future)
"""

import json
import httpx
from dataclasses import dataclass
from typing import Any


@dataclass
class OllamaResponse:
    """Response from Ollama API."""
    content: str
    model: str
    done: bool
    total_duration: int | None = None  # nanoseconds


class OllamaClient:
    """
    Client for Ollama local LLM API.

    Ollama runs as a local server on port 11434.
    Supports streaming and non-streaming responses.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "mistral-nemo",
        timeout: float = 120.0
    ):
        self.base_url = base_url
        self.model = model
        self.timeout = timeout
        self._client = httpx.Client(timeout=timeout)

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> OllamaResponse:
        """
        Generate a response from the local LLM.

        Args:
            prompt: The user prompt
            system: Optional system prompt
            temperature: Randomness (0.0 = deterministic, 1.0 = creative)
            max_tokens: Maximum response length

        Returns:
            OllamaResponse with the generated content
        """
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            }
        }

        if system:
            payload["system"] = system

        try:
            response = self._client.post(
                f"{self.base_url}/api/generate",
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            return OllamaResponse(
                content=data.get("response", ""),
                model=data.get("model", self.model),
                done=data.get("done", True),
                total_duration=data.get("total_duration"),
            )
        except httpx.HTTPError as e:
            raise OllamaError(f"HTTP error: {e}") from e
        except json.JSONDecodeError as e:
            raise OllamaError(f"Invalid JSON response: {e}") from e

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> OllamaResponse:
        """
        Chat completion with message history.

        Args:
            messages: List of {"role": "user"|"assistant"|"system", "content": "..."}
            temperature: Randomness
            max_tokens: Maximum response length

        Returns:
            OllamaResponse with the generated content
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            }
        }

        try:
            response = self._client.post(
                f"{self.base_url}/api/chat",
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

            return OllamaResponse(
                content=data.get("message", {}).get("content", ""),
                model=data.get("model", self.model),
                done=data.get("done", True),
                total_duration=data.get("total_duration"),
            )
        except httpx.HTTPError as e:
            raise OllamaError(f"HTTP error: {e}") from e

    def is_available(self) -> bool:
        """Check if Ollama server is running and model is available."""
        try:
            response = self._client.get(f"{self.base_url}/api/tags")
            if response.status_code == 200:
                data = response.json()
                models = [m["name"] for m in data.get("models", [])]
                # Check if our model (or a variant) is available
                return any(self.model in m for m in models)
            return False
        except Exception:
            return False

    def list_models(self) -> list[str]:
        """List available models."""
        try:
            response = self._client.get(f"{self.base_url}/api/tags")
            if response.status_code == 200:
                data = response.json()
                return [m["name"] for m in data.get("models", [])]
            return []
        except Exception:
            return []


class OllamaError(Exception):
    """Error from Ollama API."""
    pass


# === DETECTION PROMPTS ===

ENTITY_DETECTION_SYSTEM = """Tu es un assistant spécialisé dans l'analyse financière française.
Ta tâche est d'extraire les entités financières d'un message utilisateur.

Types d'entités à détecter:
- envelope: PEA, Assurance Vie (AV), PER, CTO, Livrets
- debt: Prêt étudiant, prêt immobilier, crédit conso
- income: Salaire, revenus freelance, revenus locatifs
- status: Étudiant, salarié, freelance, auto-entrepreneur, chômage
- property: Immobilier, véhicules
- project: Projets de vie (achat immo, création entreprise, etc.)

Réponds UNIQUEMENT en JSON valide, sans texte avant ou après."""

ENTITY_DETECTION_PROMPT = """Analyse ce message et extrais les entités financières:

"{text}"

Réponds avec ce format JSON exact:
{{
  "entities": [
    {{
      "type": "envelope|debt|income|status|property|project",
      "subtype": "PEA|AV|student_loan|salary|...",
      "name": "Nom lisible",
      "attributes": {{
        "broker": "...",
        "current_value": 12345,
        "interest_rate": 0.01,
        ...
      }},
      "confidence": 0.95,
      "source_text": "extrait exact du message"
    }}
  ],
  "missing_info": ["opening_date", "..."]
}}"""


class OllamaEntityDetector:
    """
    Use Ollama for intelligent entity detection.

    Called when fuzzy matching confidence is low or for complex messages.
    """

    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient()

    def detect(self, text: str) -> dict[str, Any]:
        """
        Detect entities using local LLM.

        Args:
            text: User message in French

        Returns:
            Dict with "entities" and "missing_info" keys
        """
        if not self.client.is_available():
            return {"entities": [], "missing_info": [], "error": "Ollama not available"}

        prompt = ENTITY_DETECTION_PROMPT.format(text=text)

        response = self.client.generate(
            prompt=prompt,
            system=ENTITY_DETECTION_SYSTEM,
            temperature=0.3,  # Low temperature for consistent extraction
            max_tokens=1500,
        )

        # Parse JSON from response
        try:
            # Try to extract JSON from response (handle markdown code blocks)
            content = response.content.strip()
            if content.startswith("```"):
                # Remove markdown code block
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()

            data = json.loads(content)
            return data
        except json.JSONDecodeError:
            return {
                "entities": [],
                "missing_info": [],
                "error": f"Failed to parse LLM response: {response.content[:200]}"
            }


# === SCENARIO GENERATION ===

SCENARIO_GENERATION_SYSTEM = """Tu es un expert en simulation de trajectoires de vie.
Tu génères des profils financiers fictifs mais réalistes pour la France.
Inclus des détails précis: montants, dates, taux, etc.
Varie les situations: étudiants, salariés, freelances, retraités, etc."""

SCENARIO_GENERATION_PROMPT = """Génère un profil financier fictif réaliste avec ces caractéristiques:
{characteristics}

Format JSON:
{{
  "profile": {{
    "age": 25,
    "status": "employed|student|freelance|...",
    "location": "Paris|Lyon|..."
  }},
  "income": {{
    "type": "salary|freelance|...",
    "monthly_net": 2500,
    "stability": "stable|variable"
  }},
  "envelopes": [
    {{"type": "PEA", "broker": "...", "value": 10000, "gains": 2000, "opening_date": "2020-01-01"}}
  ],
  "debts": [
    {{"type": "student_loan", "amount": 30000, "rate": 0.01, "monthly_payment": 300}}
  ],
  "goals": ["achat_immobilier", "independance_financiere", "..."],
  "risk_tolerance": "low|medium|high"
}}"""


class OllamaScenarioGenerator:
    """
    Generate diverse financial scenarios using local LLM.

    Used to build a database of scenarios for:
    - Testing the simulation engine
    - Training spaCy NER models
    - Exploring edge cases
    """

    def __init__(self, client: OllamaClient | None = None):
        self.client = client or OllamaClient()

    def generate(self, characteristics: str = "") -> dict[str, Any]:
        """
        Generate a random financial scenario.

        Args:
            characteristics: Optional constraints (e.g., "jeune freelance tech")

        Returns:
            Dict with profile, income, envelopes, debts, goals
        """
        if not characteristics:
            characteristics = "Profil aléatoire varié"

        prompt = SCENARIO_GENERATION_PROMPT.format(characteristics=characteristics)

        response = self.client.generate(
            prompt=prompt,
            system=SCENARIO_GENERATION_SYSTEM,
            temperature=0.9,  # High temperature for diversity
            max_tokens=2000,
        )

        try:
            content = response.content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()

            return json.loads(content)
        except json.JSONDecodeError:
            return {"error": f"Failed to parse: {response.content[:200]}"}

    def generate_batch(self, count: int = 10, characteristics: list[str] | None = None) -> list[dict]:
        """Generate multiple scenarios."""
        if characteristics is None:
            characteristics = [
                "Étudiant en école d'ingénieur avec prêt",
                "Jeune salarié CDI en startup tech",
                "Freelance développeur senior",
                "Couple avec enfants et prêt immobilier",
                "Auto-entrepreneur en reconversion",
                "Retraité avec patrimoine immobilier",
                "Jeune diplômé premier emploi",
                "Cadre supérieur expatrié de retour",
                "Artisan avec entreprise individuelle",
                "Investisseur immobilier locatif",
            ]

        scenarios = []
        for i, char in enumerate(characteristics[:count]):
            scenario = self.generate(char)
            if "error" not in scenario:
                scenario["_generation_id"] = i
                scenario["_characteristics"] = char
                scenarios.append(scenario)

        return scenarios
