# Data card : corpus PharmaVigil

Corpus de passages extraits des notices et des résumés des caractéristiques du produit (RCP) de médicaments,
utilisé par le RAG de PharmaVigil (recherche hybride Qdrant + BM25, réponses citées).
Les détails des fichiers sources, versions et licences sont dans [`SOURCES.md`](../SOURCES.md).
Les chiffres ci-dessous sont produits par `python -m ingestion.stats_corpus`
(fichier [`figures/stats_corpus.json`](figures/stats_corpus.json)).

> Projet pédagogique : ce n'est pas un dispositif médical et il ne remplace pas l'avis d'un professionnel de santé.

## Récapitulatif

| Source | Contenu indexé | Licence | Spécialités / produits | Documents | Rubriques | Molécules |
|---|---|---|---|---|---|---|
| ANSM, base de données publique des médicaments | RCP et notices HTML | Licence Ouverte (Etalab) | 301 spécialités retenues, dont 276 avec RCP et notice | 276 RCP, 276 notices | 9 388 | 57 |
| EMA, *product information* des EPAR | Annexe I (RCP) et annexe IIIB (notice), PDF en français | Réutilisation autorisée avec citation de l'EMA | 9 produits autorisés au niveau européen | 20 RCP, 23 notices (une par présentation) | 541 (662 avant fusion des présentations) | 9 |
| **Total** | | | | | **9 929** | **64 / 64** |

Les 64 molécules cibles sont listées dans `ingestion/dci_cibles.py`. Sept ne sont couvertes que par l'EMA
(apixaban, rivaroxaban, édoxaban, dapagliflozine, empagliflozine, sémaglutide, desloratadine) ; le dabigatran et
la sitagliptine sont couverts par les deux sources.

Autres sources du projet, non indexées dans ce corpus : thésaurus ANSM des interactions (outil
`check_interaction`), liste des AMM de la DPM Tunisie, SIDER 4.1 et DDInter (jeux d'évaluation).

## Chaîne de traitement

| Étape | Script | Résultat |
|---|---|---|
| Sélection ANSM | `ingest_ansm` | spécialités commercialisées contenant une molécule cible (recherche par mot entier), une par (molécules, forme) |
| Découpage ANSM | `ingest_ansm` | une rubrique par passage, repérée par le sommaire des pages HTML (regex en secours) ; sommaire de notice retiré, en-têtes réunis en un « Préambule » (`section_num` « 0 ») |
| Découpage EMA | `ingest_ema` | annexes I et IIIB, rubriques vérifiées sur les intitulés du gabarit QRD, page de chaque rubrique |
| Fusion EMA | `ingest_ema` | une rubrique identique dans plusieurs présentations devient un seul passage (`variants`) |
| Redécoupage | `rechunk` | filtrage des « Sans objet », découpage sous la limite de tokens bge-m3, chevauchement ~10 % ; en mode 1024, regroupement des rubriques voisines |
| Entrées d'interaction | `rechunk` (`interactions_45`) | modes section et 512 : rubriques 4.5 ANSM au format du thésaurus découpées par entrée « + … », avec `niveau` et `interaction_avec` |

Chaque passage suit le schéma `ingestion/schema.py` : `chunk_id` stable, `drug_name`, `dci`, `atc_code`,
`source`, `doc_type`, `section`, `section_num`, `lang`, `revision_date`, `url`, `page` (PDF), `char_start` /
`char_end` (le texte est une sous-chaîne exacte du document reconstitué), `variants`, `parent_id`, `n_tokens`,
`sections` (mode 1024), `text_hash` (empreinte du texte normalisé), et pour les entrées d'interaction `niveau`,
`interaction_avec` et `interaction_avec_norm` (majuscules sans accents).
Le texte donné au modèle d'embeddings est `texte_pour_embedding()` : un en-tête (médicament (molécules) ·
RCP/Notice · rubrique) suivi du texte ; `n_tokens` et les limites portent sur ce texte complet. Les molécules
cibles (nom français avec accents, en minuscules) ne sont ajoutées entre parenthèses que si le nom de
spécialité ne les cite pas (« DOLIPRANE 1000 mg, comprimé (paracétamol) »). Pour une entrée d'interaction,
l'en-tête se termine par le niveau et le partenaire (« … · 4.5 … · Associations déconseillées · + AINS »).
Le BM25 indexe ce même texte.

## Passages après redécoupage

1 110 rubriques sans contenu ont été retirées : « Sans objet », « Non applicable » et formules laissées vides
par le titulaire (« [à compléter ultérieurement par le titulaire] » et variantes, 475 rubriques) ; 1 102 ANSM,
8 EMA.

| | mode section | mode 512 | mode 1024 |
|---|---:|---:|---:|
| Passages | 16 317 | 23 643 | 8 728 |
| ANSM RCP | 11 815 | 15 541 | 4 902 |
| ANSM notice | 3 252 | 5 802 | 2 724 |
| EMA RCP | 953 | 1 736 | 825 |
| EMA notice | 297 | 564 | 277 |
| n_tokens min | 22 | 22 | 22 |
| n_tokens médiane | 234 | 301 | 760 |
| n_tokens p95 | 958 | 484 | 995 |
| n_tokens max | 1 023 | 512 | 1 024 |
| Rubriques redécoupées (rubriques 4.5 découpées par entrée comprises) | 1 745 | 2 748 | 1 704 |
| Rubriques 4.5 ANSM découpées par entrée (passages produits) | 170 (3 716) | 170 (3 777) | 0 |
| Passages regroupant plusieurs rubriques | 0 | 0 | 1 598 |
| Groupes de textes identiques (`text_hash`) | 1 342 | 2 035 | 307 |
| Molécules sans passage | 0 | 0 | 0 |

- **section** : une rubrique par passage, redécoupée seulement si elle dépasse 1 024 tokens ; exception : une
  rubrique 4.5 ANSM au format du thésaurus donne un passage par entrée « + … » (voir
  [`interaction_chunks.md`](interaction_chunks.md)).
- **512** : même principe avec une limite de 512 tokens (4.5 ANSM découpées par entrée aussi).
- **1024** (taille fixe) : dans un même document, les rubriques voisines sont regroupées jusqu'à 1 024 tokens
  (sans chevauchement entre passages regroupés) ; `section` et `section_num` sont ceux de la rubrique de départ
  et `sections` liste toutes les rubriques couvertes. Un filtre sur `section_num` ne voit donc que la rubrique
  de départ d'un passage regroupé.

Les sommaires de notice (« Que contient cette notice ? », simple liste des rubriques 1 à 6) ne sont pas
indexés : ils remontaient en tête du BM25 sur toute requête contenant le nom du médicament. Les rubriques non
numérotées du début d'un document (avertissement « ATTENTION », dénomination, encadré, triangle de surveillance
renforcée) forment un seul passage « Préambule » (`section_num` « 0 ») ; aucun passage n'est sans rubrique.

![Passages par source et type de document](figures/passages_par_source.png)

![Taille des passages en tokens](figures/n_tokens_par_mode.png)

![Passages par molécule](figures/passages_par_molecule.png)

## Limites connues

- **Dates EMA** : les PDF ne contiennent pas de date de révision (gabarit `{MM/AAAA}`). `revision_date` est la
  colonne « Last updated date » du rapport EMA, c'est-à-dire la dernière mise à jour de la page EPAR du produit,
  pas exactement la date du texte.
- **25 spécialités ANSM sans RCP ni notice** sur la base publique : 22 autorisations européennes (couvertes par
  les PDF EMA quand la molécule est une cible) et 3 importations parallèles (liste dans
  `data/processed/ansm_sans_rcp.csv`).
- **Une spécialité par (molécules, forme)** côté ANSM : les génériques d'une même forme ne sont pas tous
  indexés, et une même molécule peut avoir des RCP légèrement différents selon le titulaire.
- **Mise en forme des PDF** : les intertitres soulignés sont reconnus d'après les traits dessinés sous le texte
  (heuristique) ; les tableaux sont linéarisés ligne par ligne et perdent leur structure en colonnes.
- **Code ATC** : lu dans la rubrique 5.1 du RCP ; 16 spécialités ANSM n'ont qu'un code partiel (« N02B »,
  « N »), tel qu'écrit dans leur RCP, et 6 ont repris le code d'une spécialité aux mêmes substances et même voie.
- **Langue** : tout le corpus est en français ; la notice Eliquis en anglais, prévue pour tester le
  multilingue, n'est pas encore téléchargée.
- **Textes identiques entre génériques** : en mode section, 1 342 groupes réunissent 4 699 passages au texte
  identique (`text_hash`), dont 729 groupes d'entrées d'interaction recopiées du thésaurus d'un générique à
  l'autre. Les plus gros sont des contenus courts répétés (« Pas d'exigences particulières. » × 100, « 3 ans. »
  × 96, conditions de prescription en rubrique 12) ; rien n'est supprimé, le retriever peut dédupliquer par
  `text_hash`.
- **Interactions (rubrique 4.5)** : le thésaurus ANSM nomme souvent des classes (« + AINS ») plutôt que les
  molécules ; une entrée courte « + AINS » d'un RCP de la warfarine ne contient donc pas « ibuprofène »
  (l'expansion molécule -> classe reviendra à `check_interaction` et au retriever). 35 rubriques 4.5 ANSM ont des
  sous-titres de niveau sans entrées « + » et ne sont pas découpées par entrée. Détails et mesures :
  [`interaction_chunks.md`](interaction_chunks.md).
- **Molécules absentes du thésaurus des interactions** (ANSM, 2023) : dapagliflozine, empagliflozine,
  sémaglutide, cétirizine et desloratadine n'y figurent ni en propre ni par une classe ; elles n'ont donc
  aucune paire dans le jeu d'évaluation des interactions et `check_interaction` ne pourra s'appuyer que sur
  leurs RCP.
- **Thésaurus des interactions figé** : l'ANSM ne met plus à jour le thésaurus depuis sa version du 15/09/2023,
  qui reste en ligne jusqu'au 15/06/2027. Les interactions décrites depuis peuvent y manquer : les RCP font
  référence, et `check_interaction` joint toujours les passages 4.5 des RCP à la réponse du thésaurus.
- **Compositions lues seulement par la substance active (SA)** : `ingest_ansm` cherche les molécules cibles dans
  les substances actives de `CIS_COMPO_bdpm.txt`, sans les fractions thérapeutiques (FT) ni les écritures
  inversées (« ACÉTYLSALICYLIQUE (ACIDE) »). Des spécialités comme Kardégic ou Aspégic (SA : acétylsalicylate de
  lysine) sont donc absentes du corpus. `check_interaction` les reconnaît par la base publique complète et répond
  par le thésaurus, mais ne peut citer aucun passage de leur RCP. Correction prévue : branche
  `fix/ingestion-compositions`.
- **Fusion des présentations** (EMA) : un passage fusionné porte la page et les positions de la première
  présentation qui contient le texte ; `variants` liste toutes les présentations concernées.
- **Ancienneté** : instantané de novembre 2026 ; les notices évoluent et le corpus doit être régénéré pour
  suivre les mises à jour.

## Reproduire

```bash
python -m ingestion.ingest_ansm      # data/processed/chunks_ansm.jsonl
python -m ingestion.ingest_ema       # data/processed/chunks_ema.jsonl
python -m ingestion.rechunk          # data/processed/chunks_{section,512,1024}.jsonl
python -m ingestion.stats_corpus     # docs/figures/*.png et stats_corpus.json
```
