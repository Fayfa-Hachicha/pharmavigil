# Dossier `data/`

Les données ne sont **pas versionnées** dans git (voir `.gitignore`). Ce fichier décrit ce que
chaque sous-dossier doit contenir et comment le remplir. Les sources, versions et licences
sont détaillées dans [`../SOURCES.md`](../SOURCES.md).

| Dossier | Contenu | Comment l'obtenir |
|---|---|---|
| `sources/` | Fichiers publics téléchargés à la main (ANSM, EMA, DPM Tunisie, SIDER, DDInter) | Télécharger depuis les URL de `SOURCES.md`, en respectant l'arborescence ci-dessous |
| `raw/` | Cache des pages téléchargées par les scripts (`raw/ansm_html/<CIS>.html`) | Créé automatiquement par `ingestion/ingest_ansm.py` ; rien n'est retéléchargé si le fichier existe |
| `processed/` | Passages découpés au format JSONL (`chunks_ansm.jsonl`, `chunks_ema.jsonl`, `chunks_{mode}.jsonl`) et listes de contrôle (`ansm_sans_rcp.csv`) | Produit par les scripts de `ingestion/` |
| `index/` | Embeddings (`emb_{mode}.npy`) et index BM25 (`bm25_{mode}.pkl`) | Produit par `ingestion/build_index.py` |

## Arborescence attendue de `sources/`

```
sources/
├── ansm/
│   ├── CIS_bdpm.txt, CIS_COMPO_bdpm.txt, CIS_CPD_bdpm.txt
│   ├── prescription/   CIS_GENER_bdpm.txt, CIS_InfoImportantes_*.txt, PDF descriptif v5
│   └── interactions/   thesaurus_interactions_2023.pdf, thesaurus_index_*.pdf
├── ema/                *-epar-product-information_fr.pdf, medicines-output-medicines-report_en.xlsx
├── dpm_tunisie/        liste_amm.xls
├── sider/              drug_names.tsv, drug_atc.tsv, meddra_all_se.tsv, meddra_freq.tsv, README
└── ddinter/            ddinter_downloads_code_{A,B,D,H,L,P,R,V}.csv
```

## Ordre de génération

```
python -m ingestion.ingest_ansm      # -> processed/chunks_ansm.jsonl (+ raw/ansm_html/)
python -m ingestion.ingest_ema       # -> processed/chunks_ema.jsonl
python -m ingestion.ingest_thesaurus  # -> processed/thesaurus.json (outil check_interaction)
python -m ingestion.rechunk         # -> processed/chunks_{section,512,1024}.jsonl
python -m ingestion.stats_corpus    # -> docs/figures/ (statistiques reprises dans docs/data_card.md)
python -m ingestion.build_index --mode section   # -> index/ + collection Qdrant
```
