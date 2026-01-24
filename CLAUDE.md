# CLAUDE.md — Life Trajectory Simulator

> Lu automatiquement par Claude Code. Gardé court pour économiser des tokens.

## Vision (3 phrases)

Simulateur de trajectoire financière où **l'engine se construit lui-même** via conversation naturelle. L'IA génère des règles fiscales structurées (YAML) au fur et à mesure. Chaque simulation produit des **distributions de probabilités**, pas des valeurs uniques.

## Architecture

```
Texte utilisateur → [Fuzzy+Regex] → [Ollama] → [Engine] → [Monte Carlo] → P10/P50/P90
                         ↓              ↓           ↓
                    Détection      Génération   Simulation
                    rapide         intelligente probabiliste
```

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python + FastAPI |
| Frontend | React + Vite |
| Database | SQLite → Neo4j (phase 2) |
| AI Detection | Fuzzy/Regex + Ollama/Mistral |
| Rules | YAML files |

## Workflow de développement

Avant chaque tâche:
1. **Check alignment** — Vérifier cohérence avec SPECS.md
2. **Proposer alternatives** — Format tableau
3. **Documenter** — Ajouter aux décisions ci-dessous si changement

## Décisions actives

| Date | Décision | Raison |
|------|----------|--------|
| 2025-01-24 | Hybrid detection (Fuzzy+Ollama) | Compromis vitesse/intelligence |
| 2025-01-24 | Neo4j pour phase 2 | Relations complexes règles↔entités |
| 2025-01-24 | Agent génération scénarios | Créer base de données d'entraînement |

## Phases

- [x] **Phase 1**: Financial Engine Core
- [ ] **Phase 2**: Entity Detection (Fuzzy + Ollama) ← EN COURS
- [ ] **Phase 3**: Scenario Generation (Agent IA)
- [ ] **Phase 4**: Frontend complet
- [ ] **Phase 5**: Neo4j + spaCy

## Guidelines

1. **English for code** — Variables, comments, commits
2. **Simple first** — Pas d'over-engineering
3. **Rules as data** — YAML, pas Python hardcodé
4. **Probabilities** — Toujours des distributions

---
*Voir SPECS.md pour spécifications techniques détaillées*
