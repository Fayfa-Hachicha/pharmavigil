# Sources de données (data card)

Toutes les données sont publiques. Date de téléchargement : 08/11/2026.

| Dossier | Fichier(s) | Source | Version / date | Licence | Usage dans le projet |
|---|---|---|---|---|---|
| `ansm/` | `CIS_bdpm.txt`, `CIS_COMPO_bdpm.txt`, `CIS_CPD_bdpm.txt` | Base de données publique des médicaments, https://base-donnees-publique.medicaments.gouv.fr (page Téléchargement) | mise à jour 03/11/2026 | Licence Ouverte (Etalab) | Liste des médicaments, DCI, métadonnées |
| `ansm/prescription/` | `CIS_GENER_bdpm.txt`, `CIS_InfoImportantes_20261108_bdpm.txt`, `Contenu_et_format_des_fichiers_telechargeables_dans_la_BDM_v5.pdf` (descriptif v5) | Même site, page Téléchargement | mise à jour 03/11/2026 | Licence Ouverte (Etalab) | Groupes génériques, alertes de sécurité, description des fichiers |
| `raw/ansm_html/` (via script) | notices et RCP HTML, `<CIS>.html` | Même site, `/medicament/<CIS>/extrait` | dates « Mis à jour le » par fiche | Licence Ouverte (Etalab) | Corpus principal du RAG |
| `ansm/interactions/` | `thesaurus_interactions_2023.pdf`, `thesaurus_index_substances_2023-09.pdf`, `thesaurus_index_classes_2023-09.pdf` | ANSM, Thésaurus des interactions médicamenteuses : page https://ansm.sante.fr/documents/reference/thesaurus-des-interactions-medicamenteuses-1 , PDF https://ansm.sante.fr/uploads/2023/09/15/20230915-thesaurus-interactions-medicamenteuses-septembre-2023.pdf | version du 15/09/2023 (mis en ligne 07/06/2024), plus mise à jour, en ligne jusqu'au 15/06/2027 | Document public ANSM | Outil `check_interaction` (`data/processed/thesaurus.json`) |
| `ema/` | `*-epar-product-information_fr.pdf` (Eliquis, Xarelto, Pradaxa, Januvia, Forxiga, Jardiance, Lixiana, Ozempic ; Aerius téléchargé le 12/11/2026) | EMA, https://www.ema.europa.eu/en/medicines | pas de date de révision dans les PDF (gabarit « {MM/AAAA} ») ; `revision_date` = colonne « Last updated date » du rapport EMA (dernière mise à jour de la page EPAR) | Réutilisation autorisée avec citation de l'EMA | Corpus RAG (2e source, format PDF, multilingue) |
| `ema/` | `medicines-output-medicines-report_en.xlsx` | EMA, page « Download medicine data » | généré le 08/11/2026 | Réutilisation autorisée avec citation de l'EMA | Métadonnées (DCI, code ATC, statut) |
| `dpm_tunisie/` | `liste_amm.xls` | Direction de la Pharmacie et du Médicament, http://www.dpm.tn (Médicament > Humain > Liste des médicaments) | page : 07/10/2026 ; date d'AMM la plus récente du fichier : 09/01/2024 | Document public | Noms commerciaux tunisiens ↔ DCI |
| `sider/` | `drug_names.tsv`, `drug_atc.tsv`, `meddra_all_se.tsv`, `meddra_freq.tsv`, `README` | SIDER 4.1, http://sideeffects.embl.de | 2015 | CC0 (noms, ATC) ; CC BY-SA 4.0 (effets MedDRA) | Vérité terrain pour évaluer `extract_side_effects` (anglais) |
| `ddinter/` | `ddinter_downloads_code_{A,B,D,H,L,P,R,V}.csv` | DDInter, https://ddinter.scbdd.com | téléchargé le 08/11/2026 | CC BY-NC-SA 4.0 | 2e source pour évaluer `check_interaction` |

## Limites connues
- Thésaurus ANSM : plus mis à jour depuis sa version du 15/09/2023, il reste en ligne jusqu'au 15/06/2027 ; les
  interactions plus récentes peuvent manquer et les RCP font référence.
- SIDER date de 2015 : pas d'édoxaban ni de sémaglutide.
- Fichier DPM : contenu probablement figé à janvier 2024.
- EMA : seules les versions françaises sont présentes ; la notice Eliquis en anglais (`eliquis-epar-product-information_en.pdf`), prévue pour le multilingue, n'a pas encore été téléchargée.
- ANSM : 25 spécialités retenues n'ont ni RCP ni notice sur la base publique (22 autorisations européennes, à couvrir par l'EMA ; 3 importations parallèles) ; liste dans `data/processed/ansm_sans_rcp.csv`.
- Noms de molécules différents selon les sources (FR/EN, sels) : table de correspondance dans `ingestion/dci_cibles.py`.

## Avertissement
Projet pédagogique. Ce n'est pas un dispositif médical et il ne remplace pas l'avis d'un professionnel de santé.
