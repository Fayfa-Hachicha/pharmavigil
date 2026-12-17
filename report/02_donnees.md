# 2. Données : sources, licences, schéma de métadonnées, statistiques du corpus

*Section rédigée par Fayfa. Brouillon du 15/12/2026 : les chiffres viennent de `python -m ingestion.stats_corpus`
(`docs/figures/stats_corpus.json`) et de la data card ([`docs/data_card.md`](../docs/data_card.md)).*

## 2.1 Périmètre

PharmaVigil ne répond qu'à partir de documents officiels et publics sur 64 molécules cibles
(`ingestion/dci_cibles.py`), regroupées par classe : antalgiques et anti-inflammatoires, anti-infectieux,
anticoagulants et antiagrégants, cardiovasculaire, diabète, digestif, endocrinologie, psychiatrie et
neurologie, respiratoire, allergie et urologie.
[À COMPLÉTER : critère de choix des 64 molécules, à reprendre du plan]

| Source | Ce qui est utilisé | Licence | Volume |
|---|---|---|---|
| ANSM, base de données publique des médicaments | RCP et notices (pages HTML), compositions | Licence Ouverte (Etalab) | 301 spécialités retenues, 276 avec RCP et notice |
| EMA, *product information* des EPAR | annexe I (RCP) et annexe IIIB (notice), PDF en français | réutilisation autorisée avec citation de l'EMA | 9 produits, 20 RCP, 23 notices |
| ANSM, thésaurus des interactions médicamenteuses (septembre 2023) et index des substances et des classes | outil `check_interaction` (non indexé dans le RAG) | document public ANSM | 263 pages, 3 216 entrées |
| DPM Tunisie, liste des AMM | téléchargée, non intégrée (voir 2.6) | document public | |
| SIDER 4.1 | évaluation de `extract_side_effects`, non indexé | CC0 (noms, ATC), CC BY-SA 4.0 (effets MedDRA) | |
| DDInter | 2e source pour évaluer les interactions, non indexé | CC BY-NC-SA 4.0 | |

Les URL, dates de téléchargement et conditions de réutilisation de chaque fichier sont dans
[`SOURCES.md`](../SOURCES.md). Aucune donnée n'est versionnée dans git : `data/README.md` décrit comment
reconstituer le dossier `data/`.

**Choix de la sélection ANSM.** Une spécialité par couple (molécules, forme pharmaceutique), parmi les
spécialités commercialisées contenant une molécule cible (recherche par mot entier dans la composition). Les
génériques d'une même forme ne sont donc pas tous indexés : on privilégie la diversité des documents sur la
redondance. Les 25 spécialités sans RCP ni notice sur la base publique sont listées
(`data/processed/ansm_sans_rcp.csv`) : 22 autorisations européennes, couvertes par l'EMA quand la molécule est
une cible, et 3 importations parallèles.

## 2.2 Extraction et découpage en rubriques

| Étape | Script | Méthode |
|---|---|---|
| ANSM | `ingestion/ingest_ansm.py` | rubriques repérées par le sommaire des pages HTML, expression régulière en secours ; sommaire de notice retiré ; en-têtes réunis en un « Préambule » (`section_num` « 0 ») |
| EMA | `ingestion/ingest_ema.py` | annexes I et IIIB découpées sur les intitulés du gabarit QRD, page PDF de chaque rubrique ; une rubrique identique dans plusieurs présentations devient un seul passage (`variants`) |
| Nettoyage | `ingestion/rechunk.py` | 1 110 rubriques vides retirées (« Sans objet », « Non applicable », formules « [à compléter …] ») |
| Redécoupage | `ingestion/rechunk.py` | trois modes : `section` (une rubrique, redécoupée au-delà de 1 024 tokens), `512`, `1024` (rubriques voisines regroupées) ; chevauchement d'environ 10 % |
| Interactions | `ingestion/interactions_45.py` | rubriques 4.5 ANSM au format du thésaurus découpées par entrée « + … » (section 4.2) |

Résultat : **9 929 rubriques** (9 388 ANSM, 541 EMA) et **64 molécules sur 64** couvertes.

## 2.3 Schéma de métadonnées

Chaque passage suit `ingestion/schema.py` (pydantic). Les champs servent à trois usages :

| Usage | Champs |
|---|---|
| Citation | `drug_name`, `source`, `doc_type` (rcp / notice), `section`, `section_num`, `url`, `page` (PDF EMA), `char_start` / `char_end` (le texte est une sous-chaîne exacte du document reconstitué), `revision_date` |
| Filtrage | `molecules` (molécules cibles de la spécialité, à utiliser plutôt que `dci`), `atc_code`, `lang`, `niveau`, `interaction_avec_norm` |
| Traçabilité | `chunk_id` (empreinte stable de source, document, rubrique et position), `parent_id`, `variants`, `text_hash` (texte normalisé, pour dédupliquer les génériques), `n_tokens`, `sections` (mode 1024) |

Le texte encodé (`texte_pour_embedding()`) commence par un en-tête « médicament (molécules) · RCP/Notice ·
rubrique » : la rubrique et la molécule ne figurent pas toujours dans le texte lui-même. Le BM25 indexe ce
même texte (section 4.2).

## 2.4 Statistiques du corpus

| | mode section | mode 512 | mode 1024 |
|---|---:|---:|---:|
| Passages | 16 317 | 23 643 | 8 728 |
| dont ANSM RCP / notice | 11 815 / 3 252 | 15 541 / 5 802 | 4 902 / 2 724 |
| dont EMA RCP / notice | 953 / 297 | 1 736 / 564 | 825 / 277 |
| Médiane / p95 des tokens | 234 / 958 | 301 / 484 | 760 / 995 |
| Groupes de textes identiques (`text_hash`) | 1 342 | 2 035 | 307 |

![Passages par source et type de document](../docs/figures/passages_par_source.png)

![Taille des passages en tokens](../docs/figures/n_tokens_par_mode.png)

En mode section, 1 342 groupes réunissent 4 699 passages au texte identique, dont 729 groupes d'entrées
d'interaction recopiées d'un générique à l'autre : rien n'est supprimé, le retriever déduplique par
`text_hash`.

Index (mode section) : 16 317 points dans Qdrant (`pharmavigil_section`, vecteurs bge-m3 de dimension 1 024,
encodage fp16 à environ 31 passages par seconde sur une RTX 3050 4 Go, pic de 1,45 Go de mémoire GPU) et un
BM25 enregistré (`data/index/bm25_section.pkl`, 16,6 Mo).

## 2.5 Thésaurus des interactions

Le thésaurus ANSM (PDF de 263 pages, version de septembre 2023) est lu par position du texte dans la page
(`ingestion/thesaurus.py`, PyMuPDF) : sujet en gras, partenaire après « + », niveau abrégé (CI, ASDEC, PE,
APEC), mécanisme dans la colonne de gauche, conduite à tenir dans celle de droite. Corrections nécessaires :
mots coupés en fin de ligne, noms en gras sur deux lignes, pied de page « Page n sur m ». L'index des classes
(174 classes, PDF de 11 pages) et des substances (1 114 substances, 43 pages) donne l'expansion molécule -> classe (ibuprofène -> AINS). Résultat :
`data/processed/thesaurus.json`, 3 216 entrées ; 1 453 n'ont pas de conduite à tenir, ce qui est normal pour
les contre-indications et les associations « à prendre en compte ».

## 2.6 Limites des données

- **Instantané** de novembre 2026 : les notices évoluent, le corpus doit être régénéré.
- **Thésaurus** plus mis à jour par l'ANSM depuis le 15/09/2023 (en ligne jusqu'au 15/06/2027) : les RCP font
  référence pour les interactions récentes. Cinq molécules cibles n'y figurent pas (dapagliflozine,
  empagliflozine, sémaglutide, cétirizine, desloratadine).
- **Compositions** : `ingest_ansm` ne lit que les substances actives (SA) ; les associations dont le nom
  commercial passe par la fraction thérapeutique (Kardégic, Aspégic) sont résolues par la base publique
  complète dans `check_interaction`, pas dans le corpus.
- **EMA** : pas de date de révision dans les PDF (`revision_date` = dernière mise à jour de la page EPAR) ;
  tableaux linéarisés ligne par ligne.
- **Langue** : tout le corpus est en français ; la notice en anglais prévue pour le multilingue n'est pas
  téléchargée.
- **DPM Tunisie** : la liste des AMM est téléchargée et le chargeur de noms est prêt
  (`interactions/noms.py`, `CHARGEURS`), mais la correspondance avec le corpus n'est pas faite. [À COMPLÉTER :
  intégration de la DPM Tunisie ou retrait du périmètre annoncé]
