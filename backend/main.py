"""
Life Trajectory Simulator - FastAPI Entry Point

Main API server for the simulator.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from engine import WorldState, Envelope, Debt, LifePolicies, FinancialEngine
from engine.models import EnvelopeType, DebtType, EmploymentStatus, IncomeSource
from engine.probability import MonteCarloEngine, UncertainValue, SimulationResult
from rules import RuleLoader
from api.onboarding import OnboardingManager

app = FastAPI(
    title="Life Trajectory Simulator",
    description="Probabilistic financial simulation with AI-generated rules",
    version="0.1.0"
)

# CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize engines
RULES_DIR = Path(__file__).parent / "rules"
rule_loader = RuleLoader(RULES_DIR)
rules = rule_loader.load_all()

financial_engine = FinancialEngine(rules=rules)
monte_carlo_engine = MonteCarloEngine(n_simulations=1000)
onboarding_manager = OnboardingManager(rules_dir=RULES_DIR, use_ai=False)


# ============ Pydantic Models for API ============

class SimulationRequest(BaseModel):
    """Request to run a simulation."""
    horizon_months: int = 120  # Default 10 years
    initial_capital: float = 0
    monthly_income: float = 0
    lifestyle_level: int = 3
    savings_rate: float = 0.20


class SimulationResponse(BaseModel):
    """Response with simulation results."""
    patrimony_p10: float
    patrimony_p25: float
    patrimony_p50: float
    patrimony_p75: float
    patrimony_p90: float
    success_rate: float
    risk_level: str


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    rules_loaded: int
    version: str


class OnboardingMessageRequest(BaseModel):
    """Request to send a message in onboarding."""
    message: str


class OnboardingMessageResponse(BaseModel):
    """Response from onboarding conversation."""
    message: str
    entities_detected: list[dict]
    rules_generated: list[str]
    pending_questions: list[dict]
    world_state_summary: dict
    next_question: Optional[dict] = None


class SessionResponse(BaseModel):
    """Response when creating a new session."""
    session_id: str
    welcome_message: str


# ============ API Endpoints ============

@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        rules_loaded=len(rules),
        version="0.1.0"
    )


@app.get("/rules")
async def list_rules():
    """List all loaded rules."""
    return {
        "count": len(rules),
        "rules": [
            {
                "id": r.id,
                "name": r.name,
                "description": r.description,
                "confidence": r.confidence,
                "legal_source": r.legal_source
            }
            for r in rules.values()
        ]
    }


@app.post("/simulate/simple", response_model=SimulationResponse)
async def simulate_simple(request: SimulationRequest):
    """
    Run a simple simulation without complex scenario setup.

    Good for quick testing and basic projections.
    """
    # Create a basic WorldState from request
    initial_state = WorldState(
        current_date=date.today(),
        start_date=date.today(),
        capital=Decimal(str(request.initial_capital)),
        policies=LifePolicies(
            lifestyle_level=request.lifestyle_level,
            savings_rate=Decimal(str(request.savings_rate))
        )
    )

    # Add income if provided
    if request.monthly_income > 0:
        initial_state.income_sources.append(
            IncomeSource(
                id="main_income",
                name="Main Income",
                type="salary",
                monthly_amount=Decimal(str(request.monthly_income))
            )
        )

    # Run Monte Carlo simulation
    result = monte_carlo_engine.simulate_scenario(
        initial_state=initial_state,
        horizon_months=request.horizon_months,
        uncertain_params={
            "investment_return": UncertainValue(
                min_value=0.02,
                typical=0.07,
                max_value=0.12,
                source="historical"
            )
        }
    )

    return SimulationResponse(
        patrimony_p10=result.patrimony_p10,
        patrimony_p25=result.patrimony_p25,
        patrimony_p50=result.patrimony_p50,
        patrimony_p75=result.patrimony_p75,
        patrimony_p90=result.patrimony_p90,
        success_rate=result.success_rate,
        risk_level=result.risk_level
    )


# ============ Onboarding Endpoints ============

@app.post("/onboarding/start", response_model=SessionResponse)
async def start_onboarding():
    """
    Start a new onboarding conversation.

    Returns a session ID to use for subsequent messages.
    """
    session = onboarding_manager.create_session()

    return SessionResponse(
        session_id=session.id,
        welcome_message=session.messages[0].content
    )


@app.post("/onboarding/{session_id}/message", response_model=OnboardingMessageResponse)
async def send_onboarding_message(session_id: str, request: OnboardingMessageRequest):
    """
    Send a message in an onboarding conversation.

    The system will:
    1. Detect financial entities in your message
    2. Generate rules for detected entities
    3. Ask follow-up questions for missing data
    4. Build your financial profile (WorldState)

    Example messages:
    - "J'ai un PEA chez Boursorama avec 25000€"
    - "Je suis étudiant avec un prêt de 40k€ à 1%"
    - "Mon salaire sera de 3200€ net par mois"
    """
    try:
        result = onboarding_manager.process_message(session_id, request.message)
        return OnboardingMessageResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/onboarding/{session_id}/state")
async def get_session_state(session_id: str):
    """
    Get the current state of an onboarding session.

    Returns the WorldState being built and conversation history.
    """
    session = onboarding_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    return {
        "session_id": session.id,
        "started_at": session.started_at.isoformat(),
        "messages_count": len(session.messages),
        "entities_count": len(session.detected_entities),
        "rules_generated": len(session.generated_rules),
        "pending_questions": [
            {"field": q.field, "question": q.question}
            for q in session.pending_questions
        ],
        "world_state": {
            "capital": float(session.world_state.capital),
            "total_patrimony": float(session.world_state.total_patrimony),
            "employment_status": session.world_state.employment_status.value,
            "envelopes": [
                {
                    "id": e.id,
                    "type": e.type.value,
                    "broker": e.broker,
                    "value": float(e.current_value),
                    "gains": float(e.gains)
                }
                for e in session.world_state.envelopes
            ],
            "debts": [
                {
                    "id": d.id,
                    "type": d.type.value,
                    "remaining": float(d.remaining_amount),
                    "monthly_payment": float(d.monthly_payment)
                }
                for d in session.world_state.debts
            ]
        }
    }


@app.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Life Trajectory Simulator API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/health",
        "endpoints": {
            "onboarding": "/onboarding/start",
            "simulation": "/simulate/simple",
            "rules": "/rules"
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
