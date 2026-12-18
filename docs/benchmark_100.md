# Benchmark de génération sur 100 questions (modèle local)

## Résumé

1. Modèle : `pharmavigil-qwen2.5-7b` (qwen2.5:7b Q4_K_M, contexte 8 192) servi par Ollama en local, retriever hybride, commit 2166f78, nuit du 17 au 18/12/2026.
2. Questions : 100 (`eval/gold/benchmark_100.jsonl`, graine 42) : 30 interactions, 25 informations générales, 25 effets indésirables, 20 hors corpus ; 80 répondables.
3. Configurations : `rag_naif` (5 passages, un appel) et `agent` (graphe LangGraph complet) ; 200 mesures, toutes faites.
4. Fidélité (sur les réponses produites) : RAG naïf 0,90 ; agent 0,76.
5. Exactitude des citations : RAG naïf 0,88 ; agent 0,70 (couverture des phrases par une citation : 0,63 contre 0,90).
6. Abstention correcte sur les 20 questions hors corpus (rappel) : agent 20/20 (1,00) ; RAG naïf 17/20 (0,85).
7. Fausses abstentions sur les 80 répondables : agent 34/80 (0,425) ; RAG naïf 26/80 (0,325).
8. Interactions : l'agent répond à 29 des 30 questions, toutes au bon niveau (niveau exact 1,00) ; le RAG naïf n'en traite que 11, au bon niveau dans 27 % des cas.
9. Latence p50 / p95 : RAG naïf 12,7 s / 66,0 s ; agent 91,1 s / 261,6 s (GPU 4 Go : 11 couches sur 29 seulement sur la carte ; embeddings et reranker sur CPU).
10. Limites : le générateur et le juge sont le même modèle local, qui note ses propres réponses (scores sans doute optimistes) ; aucun contrôle humain ; modèle 7B très différent du modèle de la démo.

## Cadrage

- **Agent de la démo = `openai/gpt-oss-120b`** (Groq). Son résultat de référence est celui de Yosra sur 12 questions
  (`eval/results/generation_20261217-1726_f3035bb.json`, juge distinct) : fidélité 0,82, exactitude des citations 0,89,
  précision et rappel d'abstention 1,00, fausses abstentions 0,00, latence p50 30,9 s et p95 103,6 s.
- **Le run local sert de référence reproductible** : 100 questions, sans quota ni clé, relançable à l'identique.
  Il ne mesure pas l'agent tel qu'il sera montré.
- **Les abstentions de l'agent en 7B relèvent de la sécurité de `verify_citations`** : sur les 34 fausses abstentions,
  29 sont des `citations_invalides`, c'est-à-dire des réponses dont les citations n'ont pas passé la vérification
  après deux régénérations. Il s'agit surtout de questions d'information générale (22 abstentions sur 25) et d'effets
  indésirables (11 sur 25). L'agent préfère ne pas répondre plutôt que de donner une réponse mal sourcée. Le RAG naïf
  répond plus souvent, mais sans vérification, et répond à 3 questions hors corpus.

## Détail

| mesure | rag_naif | agent |
|---|---|---|
| fidélité | 0,90 | 0,76 |
| exactitude des citations | 0,88 | 0,70 |
| couverture des citations | 0,63 | 0,90 |
| pertinence | 0,99 | 0,90 |
| accord avec la référence | 0,97 | 1,00 |
| niveau d'interaction exact | 0,27 | 1,00 |
| précision / rappel d'abstention | 0,40 / 0,85 | 0,37 / 1,00 |
| fausses abstentions | 0,325 | 0,425 |
| latence p50 / p95 (s) | 12,7 / 66,0 | 91,1 / 261,6 |
| appels LLM par question | 1,0 | 5,0 |

Les scores de fidélité, de citations et de pertinence ne portent que sur les réponses produites : l'agent est noté sur
46 réponses, le RAG naïf sur 57. Au premier passage, une mesure (RAG naïf, EI-025) n'a pas été notée parce que le
juge n'avait pas noté chaque phrase ; elle a été refaite en relançant la même commande, qui reprend le journal.

Fichiers : `eval/results/generation_benchmark100.{json,csv}` (configuration et commit dans `meta` et sur chaque ligne
du CSV, visibles dans `/api/benchmarks`), journal `eval/results/benchmark_100.journal.jsonl`, sortie
`eval/results/benchmark_100.log`.

```bash
ollama create pharmavigil-qwen2.5-7b -f eval/Modelfile.qwen2.5-7b
python -m eval.run_generation --llm ollama --modele pharmavigil-qwen2.5-7b --configs rag_naif agent \
    --gold eval/gold/benchmark_100.jsonl --n 100 --retriever hybride \
    --journal eval/results/benchmark_100.journal.jsonl --sortie generation_benchmark100
```
