# CLAUDE.md — Life Trajectory Simulator

> Lu automatiquement par Claude Code. Gardé court pour économiser des tokens.

## Vision

Simulateur de **trajectoire de vie** où l'engine se construit via conversation naturelle.
Pas juste financier: santé, relations, carrière, événements de vie, patrimoine.

**Principes:**
- L'IA génère des règles structurées au fur et à mesure
- Chaque simulation produit des **distributions de probabilités sourcées**
- Les sources varient selon le domaine (INSEE, études, données marché, user input)

## Domaines simulables

| Domaine | Exemples d'événements | Sources de probabilités |
|---------|----------------------|------------------------|
| Patrimoine | Investissements, immobilier | Marchés, données historiques |
| Carrière | Emploi, freelance, promotion | INSEE métiers, études secteur |
| Santé | Maladies, vieillissement | Actuariat, OMS, épidémio |
| Relations | Rencontres, amour, amitiés | Études socio, données démographiques |
| Événements | Catastrophes, opportunités | Climat, assurances, contexte |
| Réseau | Cercle social, influence | Sociologie (Dunbar), contexte user |

## Architecture

```
Input utilisateur → [Détection] → [Génération règles] → [Simulation] → [Monte Carlo] → Distributions
                         ↓              ↓                    ↓
                    Fuzzy+Regex      YAML+Python         Sources web/études
                    + Ollama         selon complexité     selon domaine
```

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python + FastAPI |
| Frontend | React + Vite |
| Database | SQLite → Neo4j (phase 2) |
| AI Detection | Fuzzy/Regex + Ollama/Mistral |
| Rules | YAML (déclaratif) + Python (logique complexe) |
| Probabilités | Sources adaptées au domaine |

## Workflow de développement

Avant chaque tâche:
1. **Check alignment** — Cohérence avec SPECS.md et cette vision
2. **Proposer alternatives** — Format tableau, évaluer complexité justifiée
3. **Documenter trade-offs** — Expliquer les choix

## Décisions actives

| Date | Décision | Raison |
|------|----------|--------|
| 2025-01-24 | Hybrid detection (Fuzzy+Ollama) | Compromis vitesse/intelligence |
| 2025-01-24 | YAML + Python (hybride) | YAML=data, Python=logique complexe |
| 2025-01-24 | Probabilités sourcées | Éviter distributions inventées |
| 2025-01-24 | Vision élargie (vie, pas juste finance) | Simulateur de trajectoire complète |

## Phases

- [x] **Phase 1**: Financial Engine Core
- [x] **Phase 2**: Entity Detection (Fuzzy + Ollama)
- [ ] **Phase 3**: Scenario Generation + Sources de données ← NEXT
- [ ] **Phase 4**: Frontend complet
- [ ] **Phase 5**: Neo4j + spaCy + Domaines étendus

## Guidelines

1. **English for code** — Variables, comments, commits
2. **Simple when possible, complex when justified** — Évaluer alternatives
3. **Hybrid data:** YAML (config) + Python (logique)
4. **Evidence-based probabilities** — Sources adaptées au domaine
5. **Document trade-offs**

## Claude Code Optimizations

- **Tab** = Toggle extended thinking
- **Ctrl+B** = Background running agent
- **/tasks** = See background agents
- **/clear** = Fresh context (new topic)
- **/compact** = Compress conversation
- Parallel agents for independent tasks
- Keep this file < 100 lines

---
*SPECS.md pour détails techniques*
