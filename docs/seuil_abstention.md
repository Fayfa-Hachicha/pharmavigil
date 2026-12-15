# Seuil d'abstention sur le score du reranker

Code : `eval/calibrer_seuil.py` (calibration), `rag/reranker.py` (`SEUIL_ABSTENTION`, `seuil_abstention`),
`agent/nodes/grade_evidence.py` (filtre), `api/main.py` (branchement). Tests : `tests/test_calibrer_seuil.py`,
`tests/test_reranker.py`. Plan, section 6 : reranker et seuil d'abstention (Fayfa).

## Principe

Le cross-encoder `BAAI/bge-reranker-v2-m3` donne à chaque passage une probabilité de pertinence entre 0 et 1,
d'échelle stable d'une question à l'autre (ce n'est pas le cas du score RRF ou cosinus). `grade_evidence`
écarte les passages sous le seuil avant le jugement du LLM ; s'il n'en reste aucun, l'agent s'abstient
(`abstention = "aucun_passage"`) sans appeler le LLM. Le seuil est un garde-fou, pas un remplacement du
jugement du LLM.

Le seuil ne s'applique qu'avec le reranker : `seuil_abstention(retriever)` renvoie `None` pour un autre
retriever. L'API le lit au démarrage de l'agent :

| Variable | Effet |
|---|---|
| `PHARMAVIGIL_RETRIEVER=hybride+reranker` | active le reranker, donc le seuil |
| `PHARMAVIGIL_SEUIL=0.2` | remplace le seuil calibré |
| `PHARMAVIGIL_SEUIL=aucun` | désactive le seuil |

Tant que la calibration n'a pas été lancée, `SEUIL_ABSTENTION = None` : aucun changement de comportement.

## Calibration

```bash
python -m eval.calibrer_seuil                                   # jeu gold eval/gold/questions.jsonl
python -m eval.calibrer_seuil --cible-fausses-abstentions 0.02
```

1. Pour chaque question du jeu gold : recherche hybride sans filtre sur la question brute, reclassement des 30
   premiers candidats, score du meilleur passage.
2. Partage stratifié par type de question, moitié calibration, moitié test (graine 20261215).
3. Seuil = le plus haut score observé qui laisse au plus 5 % de fausses abstentions (questions avec réponse
   dont le meilleur score est sous le seuil) sur la calibration.
4. Mesures sur le test : rappel d'abstention sur les questions hors corpus (HC), taux de fausses abstentions
   par type, précision de l'abstention.

Le jeu doit contenir les questions hors corpus (branche `eval/gold-interactions`) : sans elles, le rappel
d'abstention vaut `null`. Sortie : `eval/results/seuil_abstention_<date>_<commit>.json`, avec le score de
chaque question et l'empreinte du fichier gold.

## Résultats

[À COMPLÉTER : seuil retenu, rappel d'abstention et taux de fausses abstentions sur le test ; le modèle
BAAI/bge-reranker-v2-m3 (environ 2,3 Go) n'est plus dans le cache local et n'a pas été retéléchargé]

## Limites

- L'agent cherche avec les filtres du routeur (molécule, rubrique) et reformule les questions d'interaction ;
  le meilleur score sous filtre peut être plus bas que sans filtre : les fausses abstentions de l'agent
  peuvent dépasser celles mesurées ici.
- Le seuil filtre aussi les passages faibles d'une question à laquelle l'agent répond : moins de passages
  arrivent au LLM.
- Avec `PHARMAVIGIL_AGENT_RETRIEVER=mcp`, les passages passent par l'outil `search_leaflets` : le seuil n'est
  pas appliqué (le retriever n'est pas un `RetrieverRerank`).
- 17 questions hors corpus, dont environ la moitié en test : le rappel mesuré a une grande marge d'erreur.
