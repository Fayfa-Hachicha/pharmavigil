# Index de recherche : mode d'emploi

Ce document décrit ce que produit `ingestion/build_index.py` et comment l'interroger depuis le retriever
(`rag/`) ou les outils MCP. Le contenu des passages est décrit dans [`data_card.md`](data_card.md).

## Lancer

```bash
docker compose up -d qdrant                       # Qdrant 1.20 sur http://localhost:6333 (tableau de bord : /dashboard)
python -m ingestion.build_index --mode section    # aussi : --mode 512 | 1024, --recreate, --limit N, --batch-size 16
python -m ingestion.smoke_search "posologie du paracétamol chez l'adulte" --dci paracetamol --k 5
```

L'URL de Qdrant peut être changée avec la variable d'environnement `QDRANT_URL`.

## Ce qui est produit

| Élément | Emplacement | Contenu |
|---|---|---|
| Collection Qdrant | `pharmavigil_section`, `pharmavigil_512`, `pharmavigil_1024` | un point par passage ; vecteur de 1024 dimensions, distance cosinus |
| Cache des embeddings | `data/index/emb_{mode}.npy` | vecteurs float32 normalisés, une ligne par passage |
| | `data/index/emb_{mode}_ids.json` | `chunk_id` de chaque ligne, dans le même ordre |
| | `data/index/emb_{mode}_meta.json` | modèle et empreinte du texte de chaque ligne (un texte modifié est recalculé) |
| Index BM25 | `data/index/bm25_{mode}.pkl` | `{"chunk_ids": [...], "bm25": BM25Okapi, "tokenisation": "..."}`, ids alignés sur les lignes du BM25 |

Ces fichiers ne sont pas versionnés : chacun les reconstruit avec la commande ci-dessus.

**Embeddings** : `BAAI/bge-m3` (sentence-transformers, fp16 sur GPU), `max_seq_length=1024`, vecteurs normalisés,
calculés sur `texte_pour_embedding(chunk)` (en-tête « médicament (molécules absentes du nom) · RCP/Notice · rubrique » + texte). Une requête
s'encode avec le même modèle, sans préfixe : `model.encode(requete, normalize_embeddings=True)`.

**Identifiant de point** : `uuid5(NAMESPACE, chunk_id)` (voir `ingestion.build_index.point_id`) ; le `chunk_id`
est aussi dans le payload.

## Payload d'un point

Tous les champs du passage (schéma `ingestion/schema.py`), plus `molecules` :

| Champ | Exemple | Index |
|---|---|---|
| `chunk_id`, `parent_id`, `doc_id`, `position` | `"a15e6e4736cf1115"`, `"ANSM:66313736:rcp"` | |
| `text` | texte exact du passage (à citer) | |
| `drug_name` | `"DOLIPRANE 1000 mg, comprimé"` ; `"Xarelto"` pour un passage fusionné entre dosages | |
| `dci` | `"CHLORHYDRATE DE TRAMADOL"` (substance exacte, sel compris) | keyword |
| `molecules` | `["TRAMADOL"]` : molécules cibles présentes ; **c'est le champ à utiliser pour filtrer par molécule** | keyword |
| `source` | `"ANSM"` ou `"EMA"` | keyword |
| `doc_type` | `"rcp"` ou `"notice"` | keyword |
| `section`, `section_num` | `"4.8. Effets indésirables"`, `"4.8"` (notice : `"4"` ; préambule : `null`) | keyword sur `section_num` |
| `lang` | `"fr"` | keyword |
| `atc_code`, `revision_date` | `"N02BE01"`, `"2026-08-10"` | |
| `url`, `page` | fiche ANSM ou page EPAR ; `page` = page du PDF (EMA), `null` pour l'ANSM | |
| `char_start`, `char_end` | position du texte dans le document reconstitué | |
| `variants` | EMA : présentations dont la rubrique a exactement ce texte | |
| `sections` | mode 1024 : toutes les rubriques regroupées (`section_num` = rubrique de départ) | |
| `n_tokens` | taille en tokens bge-m3 du texte embarqué | |
| `text_hash` | sha1 du texte en minuscules, espaces réduits | keyword |
| `niveau` | entrée d'interaction (4.5 ANSM) : `"contre-indiquée"`, `"déconseillée"`, `"précaution d'emploi"`, `"à prendre en compte"` ; `null` ailleurs | keyword |
| `interaction_avec` | partenaire de l'entrée tel qu'écrit : `"AINS (sauf AINS pyrazolés …)"`, `"Miconazole"` ; `null` ailleurs | |
| `interaction_avec_norm` | le même en majuscules sans accents : `"AINS (SAUF AINS PYRAZOLES …)"` | keyword |

Chaque passage a une rubrique : `section_num` vaut « 0 » pour le préambule d'un document (avertissements,
dénomination, encadré) ; les sommaires de notice ne sont pas indexés.

### Entrées d'interaction

En modes `section` et `512`, une rubrique 4.5 ANSM rédigée au format du thésaurus donne un passage par entrée
« + … » (3 716 passages en mode section), avec `niveau` et `interaction_avec` ; l'introduction de la rubrique et
les compléments (« Interactions avec les examens paracliniques ») sont des passages sans ces champs. Les autres
rubriques 4.5 (format libre, EMA) ne sont pas découpées. Méthode et mesures :
[`interaction_chunks.md`](interaction_chunks.md).

`interaction_avec_norm` contient le nom écrit dans le RCP, souvent une classe (« AINS », « ANTICOAGULANTS
ORAUX ») : un filtre exact sur une molécule ne suffit pas, il faut d'abord passer de la molécule à ses classes.

```python
from qdrant_client import models

filtre = models.Filter(must=[
    models.FieldCondition(key="molecules", match=models.MatchValue(value="WARFARINE")),
    models.FieldCondition(key="niveau", match=models.MatchAny(any=["contre-indiquée", "déconseillée"])),
])
```

### Dédupliquer par `text_hash`

Beaucoup de génériques ont des rubriques mot pour mot identiques : en mode section, 1 342 groupes réunissent
4 699 passages au même `text_hash`, dont 729 groupes d'entrées d'interaction (le plus gros, « Pas d'exigences particulières. », compte 100 passages ;
les formules vides comme « [à compléter ultérieurement par le titulaire] » sont déjà retirées). Rien n'est supprimé à l'indexation, pour pouvoir citer chaque spécialité. Le retriever peut
garder un seul passage par `text_hash` dans les résultats (le mieux classé), puis, s'il le souhaite, citer
les autres spécialités concernées :

```python
vus, uniques = set(), []
for p in points:                      # points triés par score
    if p.payload["text_hash"] not in vus:
        vus.add(p.payload["text_hash"])
        uniques.append(p)
```

Pour retrouver toutes les spécialités qui partagent un texte : filtre
`models.FieldCondition(key="text_hash", match=models.MatchValue(value=h))` avec `client.scroll(...)`.

## Interroger Qdrant avec un filtre

```python
from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("BAAI/bge-m3", device="cuda").half()   # device="cpu" sans GPU (sans .half())
client = QdrantClient(url="http://localhost:6333")

vecteur = model.encode("effets indésirables de l'apixaban", normalize_embeddings=True)
filtre = models.Filter(must=[
    models.FieldCondition(key="molecules", match=models.MatchValue(value="APIXABAN")),
    models.FieldCondition(key="doc_type", match=models.MatchValue(value="rcp")),
])
points = client.query_points("pharmavigil_section", query=vecteur.tolist(), query_filter=filtre,
                             limit=5, with_payload=True).points
for p in points:
    print(round(p.score, 3), p.payload["section"], p.payload["page"], p.payload["url"], p.payload["text"][:120])
```

## BM25

```python
from ingestion.build_index import charger_bm25, tokeniser_bm25
index = charger_bm25("section")
scores = index["bm25"].get_scores(tokeniser_bm25("interaction warfarine ibuprofène"))
# scores[i] correspond à index["chunk_ids"][i] ; les métadonnées sont dans data/processed/chunks_section.jsonl
```

Tokenisation : minuscules, accents retirés (`unidecode`), découpage sur les caractères non alphanumériques,
mots vides français retirés, sans racinisation (les noms de molécules restent entiers). Utiliser la même
fonction `tokeniser_bm25` pour les requêtes. Indexé : `texte_pour_embedding(chunk)`, le même texte que les
embeddings (en-tête avec médicament, molécules, rubrique, niveau et partenaire d'interaction, puis text).
Le BM25 n'a pas de filtre intégré : filtrer les résultats après coup sur les métadonnées.
