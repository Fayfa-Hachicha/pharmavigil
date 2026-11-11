# PharmaVigil

Assistant de pharmacovigilance qui répond aux questions sur les médicaments (posologie, contre-indications, effets indésirables, interactions) uniquement à partir des notices officielles publiques (ANSM, EMA, DPM Tunisie), avec citations des passages sources.

> Projet pédagogique : ce n'est pas un dispositif médical et il ne remplace pas l'avis d'un professionnel de santé.

## Installation

Prérequis : Python 3.11, et pour les embeddings une carte NVIDIA compatible CUDA 12.6.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate    |    Linux / macOS : source .venv/bin/activate

# 1. torch avec CUDA, à installer à part AVANT le reste
pip install torch --index-url https://download.pytorch.org/whl/cu126

# 2. les autres dépendances
pip install -r requirements.txt
```

Vérifier que le GPU est bien vu : `python -c "import torch; print(torch.cuda.is_available())"`.

Les données ne sont pas versionnées : voir [`SOURCES.md`](SOURCES.md) et [`data/README.md`](data/README.md).
