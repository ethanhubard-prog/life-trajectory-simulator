# Session Summary - 2025-01-24

> À lire au début de la prochaine session pour reprendre le contexte.

## Ce qui a été fait

### Phase 1: Financial Engine ✅
- WorldState, Envelope, Debt, LifePolicies (models.py)
- FinancialEngine: simulation mois par mois (financial.py)
- MonteCarloEngine: distributions P10/P50/P90 (probability.py)
- RuleLoader: chargement YAML (loader.py)
- Règles de base: PEA, income tax

### Phase 2: Entity Detection ✅
- **Fuzzy matching** avec rapidfuzz (typos: PAE→PEA)
- **Ollama client** créé (ollama_client.py)
- Architecture hybride: Fuzzy → Ollama → Regex
- 28 tests passent

### Frontend MVP ✅
- React + Vite
- Chat panel + Dashboard
- Inline styles (Tailwind avait des problèmes)

### Infrastructure ✅
- Git configuré, pushé sur GitHub
- Ollama installé (modèle à télécharger: `ollama pull mistral-nemo`)

## Décisions techniques

| Décision | Raison |
|----------|--------|
| Fuzzy + Ollama (hybride) | Compromis vitesse/intelligence |
| YAML + Python (hybride) | YAML=data, Python=logique |
| Mistral Nemo (pas Mixtral) | RTX 3060 = 12GB VRAM max |
| Neo4j prévu phase 5 | Relations complexes règles↔entités |

## Points à clarifier (prochaine session)

L'utilisateur veut:
1. **Session de planification** avant de continuer le dev
2. **Système de fichiers .md tentaculaire** (contexte à la demande)
3. **Explorer**: Rust (performance), COBOL (finance), Cypher (graph DB)
4. **Objectif d'apprentissage**: Apprendre ces technos via le projet

## Questions ouvertes pour la session de planification

1. Structure des fichiers .md de contexte?
2. Rust pour quelles parties? (engine? simulation?)
3. COBOL vraiment pertinent? (legacy vs modern)
4. Priorité: apprentissage vs livraison rapide?
5. Domaines à simuler en priorité? (finance seule ou vie complète?)

## Fichiers clés

```
CLAUDE.md           → Vision (compact)
SPECS.md            → Specs techniques détaillées
USER_GUIDE.txt      → Guide utilisateur (raccourcis, tips)
backend/
  engine/           → Moteur financier + Monte Carlo
  detection/        → Fuzzy + Ollama
  api/              → FastAPI endpoints
frontend/src/       → React app
```

## Commandes pour reprendre

```bash
# Backend (déjà en cours probablement)
cd backend && uvicorn main:app --reload

# Frontend
cd frontend && npm run dev

# Télécharger le modèle Ollama
ollama pull mistral-nemo

# Tests
pytest tests/ -v
```
