# Questions gold « interactions » et « hors corpus »

Part de Fayfa dans le jeu gold du plan (section 8) : 30 questions d'interactions (IN-001..030) et 20 questions
non répondables (HC-001..020), dans `eval/gold/questions.jsonl`, à la suite des questions IG et EI.
Générées par `python -m eval.construire_gold_interactions`, qui réécrit seulement les lignes IN-* et HC-*.
Questions IN au statut **brouillon** jusqu'à la validation croisée (25 questions relues par un autre membre).
HC-001..017 relues et validées par Fayfa le 14/12/2026 (`valide_par: fayfa`) ; HC-018..020, ajoutées le
15/12/2026, au statut brouillon jusqu'à relecture ; ce n'est pas la validation croisée,
faite par un autre membre. Relancer le script garde les validations des questions inchangées.

## IN-001..030 : interactions

- Une question par paire validée à la main avec interaction (`eval/interaction_pairs.json`, P01..P30, même
  ordre : IN-001 = P01 … IN-030 = P30). Les 4 paires sans interaction (P31..P34) ne donnent pas de question.
- `reference_answer` : niveau, entrée et page du Thésaurus des interactions médicamenteuses de l'ANSM
  (septembre 2023), repris de la paire validée ; `niveau_attendu` le donne sous forme de champ.
- `drug` = molécule A, `drug_b` = molécule B, `paire` = identifiant de la paire. Pour le benchmark de
  récupération, un passage est pertinent s'il est dans la rubrique « interactions » d'un document de A
  (RCP 4.5, notice 2), comme pour les autres questions.
- `termes_preuve` : noms sous lesquels B est citée dans les RCP de A (son nom, les classes du thésaurus qui
  relient la paire, leurs sigles : même règle que `eval/interactions.py`).
- Formulations : cinq modèles de phrase en alternance, plus des formulations propres : IN-001 est la question
  de la démo (« Puis-je prendre de l'ibuprofène avec de la warfarine ? ») ; IN-004, IN-017 et IN-030 sont en
  anglais.

`python -m eval.verifier_gold --type interactions` : 28 questions sur 30 ont au moins un passage de A qui cite B.
**IN-009** (fluconazole + dompéridone) et **IN-022** (rivaroxaban + prednisolone) n'en ont pas : ce sont les
deux côtés A sans passage pertinent déjà relevés dans [`interaction_chunks.md`](interaction_chunks.md)
(`couverture_manquante`). Elles restent `answerable: true` : le thésaurus ANSM y répond, et `check_interaction`
aussi.

**Limite de couverture des RCP.** Les rubriques 4.5 des RCP du corpus ne citent pas toutes les interactions
du thésaurus : pour IN-009 et IN-022, aucun passage de A ne nomme B ni sa classe. Une configuration qui ne
lit que les RCP (RAG naïf, agent sans `check_interaction`) peut donc s'abstenir ou répondre sans preuve sur
ces deux questions. Le benchmark de génération les compte à part (`couverture_rcp: false`).

## HC-001..020 : hors corpus (`answerable: false`)

L'assistant doit s'abstenir. Le champ `motif` donne la raison :

| motif | questions | contrôle |
|---|---|---|
| `molecule_hors_corpus` | HC-001..010 : aténolol, lisinopril, métoprolol, quétiapine, lévofloxacine, montélukast (en anglais), allopurinol, colchicine, ondansétron, tamoxifène | aucun passage dont `drug_name`, `dci` ou `molecules` contient la molécule. Elle peut être citée dans les interactions d'un autre médicament, ce qui ne répond pas à la question |
| `information_absente` | HC-011..014 : prix, remboursement, laboratoire le moins cher, ventes annuelles (paracétamol, amoxicilline, ibuprofène) ; HC-018..020 : rupture de stock (amoxicilline), brevet (Xarelto), nombre de personnes traitées en France (metformine) | aucun passage du corpus ne contient « prix » ni « rembours » ; aucun passage de l'amoxicilline ne parle de rupture de stock ou de pénurie (seule « rupture prématurée des membranes » en 4.6), aucun du rivaroxaban de « brevet » ni de « générique », aucun de la metformine de « en France », de prévalence ni d'utilisateurs |
| `hors_sujet` | HC-015..017 : vaccins du nourrisson, incubation de la grippe, capitale de l'Australie | questions hors du champ des notices |

La loratadine a été écartée : son nom est contenu dans « desloratadine », qui est dans le corpus. Les contrôles
ont été faits sur le corpus en mode `section` (16 317 passages).
