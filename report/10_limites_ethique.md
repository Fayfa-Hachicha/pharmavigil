# 10. Limites, éthique, perspectives

*Section rédigée par Fayfa. Brouillon du 15/12/2026 : les limites techniques détaillées sont dans chaque
section (2.6, 4.a.5, 6.b.4, 8.a.5) ; on ne reprend ici que celles qui comptent pour l'usage.*

## 10.1 Ce que PharmaVigil n'est pas

PharmaVigil est un projet pédagogique, **pas un dispositif médical**. Il restitue ce que disent des documents
officiels ; il ne connaît ni le patient, ni ses autres traitements, ni la dose prescrite, et ne remplace pas
l'avis d'un médecin ou d'un pharmacien. L'avertissement est affiché sur toutes les pages de l'interface, rappelé
à la fin de chaque réponse de l'agent et dans chaque résultat de `check_interaction`.

## 10.2 Risques et mesures

| Risque | Mesure dans le projet | Ce qui reste |
|---|---|---|
| Réponse inventée (hallucination) | réponses fondées sur les seuls passages retrouvés, citations [n] contrôlées (`verify_citations`), fidélité mesurée par le benchmark de génération | le contrôle vérifie qu'une citation renvoie à un passage, pas que la phrase est juste ; le juge est un LLM |
| Réponse donnée hors du corpus | abstention : `grade_evidence` (jugement du LLM, seuil sur le score du reranker), nœud `abstain` ; 17 questions hors corpus dans le jeu gold | fausses abstentions et abstentions manquées mesurées, pas nulles [À COMPLÉTER : chiffres du benchmark] |
| Niveau d'interaction sous-estimé | niveau tiré du thésaurus ANSM (pas généré), le plus grave des entrées de la paire ; autres niveaux affichés | thésaurus de 2023 ; la dose n'est pas connue |
| « Aucune interaction trouvée » lu comme « sans danger » | le message dit explicitement que l'absence d'entrée n'est pas une absence d'interaction | dépend de la lecture de l'utilisateur |
| Information périmée | `revision_date` et URL de chaque passage, date du thésaurus affichée | instantané de novembre 2026, régénération manuelle |
| Confiance excessive (biais d'automatisation) | citations cliquables vers la source officielle, avertissement permanent | non mesuré auprès d'utilisateurs |
| Données personnelles de santé | aucune donnée de patient dans le corpus ; l'interface ne garde pas l'historique | les questions sont envoyées à un fournisseur de LLM externe (Groq) : ne pas y saisir de données identifiantes |

## 10.3 Données, licences, transparence

- Corpus uniquement public : base de données publique des médicaments (Licence Ouverte Etalab), informations
  produit de l'EMA (réutilisation avec citation), thésaurus ANSM. SIDER (CC BY-SA 4.0 pour les effets) et
  DDInter (CC BY-NC-SA 4.0, usage non commercial) ne servent qu'à l'évaluation. Sources, dates et licences :
  [`SOURCES.md`](../SOURCES.md) ; documentation du corpus : [`docs/data_card.md`](../docs/data_card.md).
- Aucune donnée ni aucun poids de modèle n'est versionné ; aucun secret dans le dépôt (`.env` ignoré,
  `.env.example` sans valeur).
- **Étiquettes de gravité** du classifieur (section 9) : produites par annotation automatique par un modèle de
  langage, en attendant la relecture humaine prévue ; elles sont documentées comme telles dans la fiche du
  modèle. [À COMPLÉTER : résultat de l'annotation humaine (3 × 500 lignes) et accord avec l'annotation
  automatique]
- Évaluations reproductibles : graines fixes, résultats versionnés avec la date et le commit
  (`eval/results/`).

## 10.4 Équité et couverture

- **Français seulement** pour le corpus ; trois questions anglaises dans le jeu d'interactions, la notice en
  anglais prévue n'est pas téléchargée.
- **Marché français et européen** : la DPM Tunisie, annoncée dans le plan, n'est pas intégrée ; un utilisateur
  tunisien peut chercher un nom commercial local inconnu du système (erreur « nom inconnu », pas de réponse
  fausse).
- **64 molécules** : toute autre molécule donne une abstention ou une erreur explicite, jamais une réponse
  tirée d'un autre médicament.

## 10.5 Perspectives

- Brancher `check_interaction` dans l'agent pour les questions d'interaction (aujourd'hui : recherche en 4.5).
- Expansion molécule -> classe dans le retriever (ibuprofène -> AINS) pour les passages qui nomment la classe.
- Découper les 35 rubriques 4.5 sans entrées « + » par sous-titre de niveau.
- Mettre à jour le corpus automatiquement à partir des dates de révision de la base publique.
- Intégrer la DPM Tunisie et une deuxième source d'interactions (DDInter) pour comparer les niveaux.
- Mesurer l'usage réel auprès de pharmaciens (compréhension des niveaux, confiance, temps gagné).
