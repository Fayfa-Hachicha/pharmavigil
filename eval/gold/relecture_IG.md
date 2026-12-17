# Relecture des 50 réponses de référence « infos générales »

Les réponses ont été rédigées par l'assistant IA Claude à partir des passages du corpus, puis placées dans le champ
`reference_answer` de `questions.jsonl`. **Elles restent au statut « brouillon ».** Chaque extrait cité a été retrouvé
mot pour mot dans le passage indiqué ; cela ne garantit pas que la réponse soit complète ni bien formulée.

Pour chaque question :

1. comparer la réponse à l'extrait et, en cas de doute, ouvrir la source ;
2. corriger `reference_answer` dans `questions.jsonl` si besoin, puis cocher « Relu » ;
3. faire ensuite valider 25 questions par un autre membre (`statut` : « validée », `valide_par` : son prénom).

**À regarder en premier** : IG-002, IG-003 et IG-042, dont la question ne correspond pas exactement aux médicaments du
corpus ; IG-047, dont la source concerne la forme injectable ; IG-049 et IG-050, dont la réponse est en anglais.

### IG-001 — Quelle est la posologie du paracétamol chez l'adulte ?

- [ ] Relu

**Réponse proposée.** Chez l'adulte à partir de 50 kg : 1 g par prise au maximum, avec au moins 4 heures entre deux prises, sans dépasser 3 g par jour. Sur avis médical et sans facteur de risque, la dose peut aller jusqu'à 4 g par jour. Elle est réduite notamment en cas d'insuffisance hépatique ou rénale.

**Source.** [DAFALGAN 1000 mg, gélule · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/67154532/extrait#tab-rcp) (`5f2f72670a369cf0`)

> 1000 mg soit 1 g (1 gélule) 4 heures minimum 3000 mg par jour soit 3 g (3 gélules)
>
> la posologie peut être augmentée jusqu'à 4000 mg (4 g) par jour

### IG-002 — Combien de comprimés de Doliprane 1000 mg peut-on prendre au maximum par jour ?

- [ ] Relu

**Réponse proposée.** 3 unités de 1000 mg par jour au maximum (3 g) chez l'adulte et l'enfant à partir de 50 kg, une par prise, avec au moins 4 heures entre deux prises. Jusqu'à 4 par jour (4 g) uniquement sur avis médical et en l'absence de facteurs de risque.

**Source.** [DOLIPRANE 1000 mg, poudre pour solution buvable en sachet-dose · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/61681702/extrait#tab-rcp) (`1617c02ce7fb42aa`)

> 1000 mg soit 1 g (1 sachet) 4 heures minimum 3000 mg par jour soit 3 g (3 sachets)
>
> soit 4 sachets par jour

**À noter.** Le corpus ne contient pas Doliprane 1000 mg en comprimé, seulement en sachet. Remplacer « comprimés » par « sachets » dans la question ?

### IG-003 — Quel intervalle respecter entre deux prises d'Efferalgan ?

- [ ] Relu

**Réponse proposée.** L'intervalle dépend du poids et de la présentation : au moins 4 ou 6 heures entre deux prises chez l'enfant. En cas d'insuffisance rénale, il est d'au moins 6 heures (clairance de 10 à 50 mL/min) ou 8 heures (clairance inférieure à 10 mL/min).

**Source.** [EFFERALGAN 150 mg, poudre effervescente pour solution buvable en sachet · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/64796108/extrait#tab-rcp) (`bc71e3266aa0e2ff`)

> soit environ 15 mg/kg toutes les 6 heures ou 10 mg/kg toutes les 4 heures
>
> 10-50 mL/min 6 heures minimum <10 mL/min 8 heures minimum

**À noter.** Les Efferalgan du corpus sont des présentations pour enfants. Préciser « chez l'enfant » dans la question ?

### IG-004 — Que se passe-t-il en cas de surdosage en paracétamol ?

- [ ] Relu

**Réponse proposée.** Le surdosage peut provoquer une atteinte grave du foie, pouvant aller jusqu'à l'insuffisance hépatocellulaire, le coma et le décès. Nausées, vomissements, anorexie, pâleur et douleurs abdominales apparaissent en général dans les 24 premières heures. Il impose un transfert immédiat à l'hôpital ; l'antidote est la N-acétylcystéine, à donner le plus tôt possible.

**Source.** [DOLIPRANE 100 mg, suppositoire sécable · ANSM RCP · 4.9](https://base-donnees-publique.medicaments.gouv.fr/medicament/66057393/extrait#tab-rcp) (`30ca4ac13ae05814`)

> Nausées, vomissements, anorexie, pâleur, douleurs abdominales apparaissent généralement dans les 24 premières heures
>
> Transfert immédiat en milieu hospitalier
>
> l'antidote N-acétylcystéine

### IG-005 — Quelles sont les contre-indications de l'ibuprofène ?

- [ ] Relu

**Réponse proposée.** Par voie orale, l'ibuprofène est contre-indiqué notamment en cas d'hypersensibilité, d'antécédent d'asthme déclenché par un AINS ou l'aspirine, d'ulcère peptique évolutif ou d'antécédents d'ulcère ou d'hémorragie digestive, d'hémorragie en évolution, d'insuffisance hépatique, rénale ou cardiaque sévère, de lupus érythémateux disséminé, et à partir du début du 6ème mois de grossesse.

**Source.** [ADVIL 200 mg, comprimé enrobé · ANSM RCP · 4.3](https://base-donnees-publique.medicaments.gouv.fr/medicament/68634000/extrait#tab-rcp) (`817e3762d3716310`)

> ulcère peptique évolutif, antécédents d'ulcère peptique
>
> insuffisance cardiaque sévère (classe IV NYHA)
>
> lupus érythémateux disséminé
>
> grossesse, à partir du début du 6ème mois (24 semaines d’aménorrhée)

**À noter.** La liste varie selon la forme : les gels ont moins de contre-indications.

### IG-006 — Peut-on prendre de l'Advil pendant la grossesse ?

- [ ] Relu

**Réponse proposée.** Non à partir du début du 6ème mois (24 semaines d'aménorrhée) : toute prise, même ponctuelle, est contre-indiquée. Avant ce terme, Advil ne doit pas être prescrit sauf nécessité absolue, à la dose la plus faible et pendant la durée la plus courte possibles.

**Source.** [ADVIL 200 mg, comprimé enrobé · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/68634000/extrait#tab-rcp) (`b830591f92bd38fa`)

> toute prise de ADVIL 200 mg, comprimé enrobé, même ponctuelle, est contre-indiquée
>
> Sauf nécessité absolue, ADVIL 200 mg, comprimé enrobé ne doit pas être prescrit chez une femme qui envisage une grossesse ou au cours des 5 premiers mois

### IG-007 — Quelle dose d'ibuprofène pour un adulte qui a de la fièvre ?

- [ ] Relu

**Réponse proposée.** 200 à 400 mg par prise, à renouveler si besoin au bout de 6 heures, sans dépasser 1200 mg par jour, à la dose efficace la plus faible. Un avis médical est conseillé si la fièvre dure plus de 3 jours.

**Source.** [SPEDIFEN 400 mg, granulés pour solution buvable en sachet-dose · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/60776617/extrait#tab-rcp) (`fdf7f8416e021ec8`)

> 1 sachet à 400 mg par prise, à renouveler si besoin au bout de 6 heures
>
> soit 1200 mg par jour
>
> si la fièvre persiste plus de trois jours

**À noter.** La dose de 200 mg par prise vient d'un autre passage : Advil 200 mg, RCP 4.2 (d0513f86a3ae4e0c).

### IG-008 — Le kétoprofène est-il contre-indiqué en cas d'ulcère de l'estomac ?

- [ ] Relu

**Réponse proposée.** Oui. Le kétoprofène est contre-indiqué en cas d'ulcère peptique évolutif ou de tout antécédent d'hémorragie gastro-intestinale, d'ulcération ou de perforation.

**Source.** [BI PROFENID LP 100 mg, comprimé sécable à libération prolongée · ANSM RCP · 4.3](https://base-donnees-publique.medicaments.gouv.fr/medicament/61165486/extrait#tab-rcp) (`fc6b70938a4c532d`)

> Ulcère peptique évolutif ou tout antécédent d’hémorragie gastro-intestinale, d’ulcération ou de perforation

### IG-009 — Le diclofénac peut-il être utilisé au troisième trimestre de grossesse ?

- [ ] Relu

**Réponse proposée.** Non. Par voie orale, toute prise de diclofénac, même ponctuelle, est contre-indiquée à partir du début du 6ème mois de grossesse (24 semaines d'aménorrhée), ce qui couvre tout le troisième trimestre.

**Source.** [DICLOFENAC ARROW 50 mg, comprimé gastro-résistant · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/67411717/extrait#tab-rcp) (`5572c69d92ddcfc1`)

> A partir du début du 6ème mois de grossesse (24 semaines d'aménorrhée)
>
> même ponctuelle, est contre-indiquée

### IG-010 — Quelles précautions d'emploi pour le Voltarène chez le sujet âgé ?

- [ ] Relu

**Réponse proposée.** La prudence est recommandée, surtout chez les patients âgés fragiles ou de faible poids, car le risque d'hémorragie et de perforation gastro-intestinales, parfois fatales, est accru. Il faut utiliser la dose minimale efficace, envisager un protecteur de la muqueuse et signaler tout symptôme abdominal inhabituel.

**Source.** [VOLTARENE 100 mg, suppositoire · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/66691390/extrait#tab-rcp) (`1e88c39db372e53e`)

> La prudence est recommandée chez les sujets âgés
>
> le traitement doit être débuté et maintenu à la dose minimale efficace
>
> doivent signaler tout symptôme abdominal inhabituel

### IG-011 — Le tramadol peut-il gêner la conduite automobile ?

- [ ] Relu

**Réponse proposée.** Oui. Même pris correctement, le tramadol peut entraîner somnolence, vision floue et vertiges, et diminuer les réactions du conducteur, en particulier avec l'alcool ou d'autres psychotropes.

**Source.** [CONTRAMAL 100 mg/ml, solution buvable · ANSM RCP · 4.7](https://base-donnees-publique.medicaments.gouv.fr/medicament/60477650/extrait#tab-rcp) (`63d31fd48ba35343`)

> peut entraîner des effets à type de somnolence, vision floue, vertige
>
> en cas d’association avec l’alcool ou d’autres psychotropes

### IG-012 — Quelle est la dose maximale journalière de tramadol ?

- [ ] Relu

**Réponse proposée.** 400 mg par jour au total chez l'adulte et l'adolescent de plus de 12 ans, sauf circonstances cliniques exceptionnelles.

**Source.** [OROZAMUDOL 50 mg, comprimé orodispersible · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/64045143/extrait#tab-rcp) (`a0ea78ea26d71002`)

> Une dose journalière totale de 400 mg ne doit pas être dépassée sauf dans certaines circonstances cliniques exceptionnelles

### IG-013 — Quels sont les signes d'un surdosage en morphine ?

- [ ] Relu

**Réponse proposée.** La somnolence est un signe d'appel précoce de la dépression respiratoire. Les autres signes sont un myosis extrême, une bradycardie, une hypotension, une hypothermie, une rhabdomyolyse, une pneumopathie d'inhalation, puis la stupeur ou le coma, parfois fatal.

**Source.** [SKENAN L.P. 10 mg, microgranules à libération prolongée en gélule · ANSM RCP · 4.9](https://base-donnees-publique.medicaments.gouv.fr/medicament/61227030/extrait#tab-rcp) (`0b9e1d5c741cf384`)

> La somnolence constitue un signe d'appel précoce de l'apparition d'une dépression respiratoire
>
> un myosis extrême
>
> une bradycardie, une hypotension, une hypothermie

### IG-014 — La codéine est-elle autorisée pendant l'allaitement ?

- [ ] Relu

**Réponse proposée.** Non. Paderyl (codéine) est contre-indiqué pendant l'allaitement : la codéine passe dans le lait maternel et, si la mère est métaboliseur ultrarapide du CYP2D6, des effets opiacés pouvant être fatals sont possibles chez le nourrisson.

**Source.** [PADERYL 19,5 mg, comprimé enrobé · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/60811833/extrait#tab-rcp) (`c452ad1d2eddf9b8`)

> PADERYL est contre-indiqué pendant l’allaitement
>
> La codéine passe dans le lait maternel

### IG-015 — À quoi sert l'amoxicilline ?

- [ ] Relu

**Réponse proposée.** C'est un antibiotique indiqué chez l'adulte et l'enfant contre des infections bactériennes : sinusite, otite moyenne, angine à streptocoque, bronchite chronique exacerbée, pneumonie communautaire, infections urinaires, abcès dentaire, Helicobacter pylori, maladie de Lyme, entre autres. Il est aussi indiqué en prévention de l'endocardite.

**Source.** [AMOXICILLINE ALMUS 1 g, comprimé dispersible · ANSM RCP · 4.1](https://base-donnees-publique.medicaments.gouv.fr/medicament/60151544/extrait#tab-rcp) (`a640481f6c792570`)

> Angine et pharyngite aiguës à streptocoque
>
> Éradication de Helicobacter pylori
>
> prophylaxie de l’endocardite

### IG-016 — Quelle est la posologie de l'amoxicilline chez l'enfant ?

- [ ] Relu

**Réponse proposée.** Pour un enfant de moins de 40 kg, par voie orale : en général 20 à 90 mg/kg/jour en plusieurs prises selon l'infection, et 40 à 90 mg/kg/jour pour une angine à streptocoque. À partir de 40 kg, la posologie de l'adulte s'applique.

**Source.** [AMOXICILLINE ALMUS 1 g, comprimé dispersible · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/60151544/extrait#tab-rcp) (`c3beec31859206dd`)

> 20 à 90 mg/kg/jour en plusieurs prises
>
> 40 à 90 mg/kg/jour en plusieurs prises
>
> Pour les enfants pesant 40 kg ou plus

### IG-017 — Qui ne doit pas prendre d'amoxicilline ?

- [ ] Relu

**Réponse proposée.** Les personnes allergiques à l'amoxicilline, aux pénicillines ou à l'un des excipients, et celles qui ont eu une réaction d'hypersensibilité immédiate sévère à une autre bêta-lactamine (céphalosporine, carbapénème, monobactame).

**Source.** [AMOXICILLINE ALMUS 1 g, comprimé dispersible · ANSM RCP · 4.3](https://base-donnees-publique.medicaments.gouv.fr/medicament/60151544/extrait#tab-rcp) (`8bd9aaed703831ce`)

> Hypersensibilité à la substance active, aux pénicillines
>
> à une autre bêta-lactamine

### IG-018 — Faut-il éviter le soleil pendant un traitement par doxycycline ?

- [ ] Relu

**Réponse proposée.** Oui. En raison du risque de photosensibilisation, il est conseillé d'éviter toute exposition directe au soleil et aux UV pendant le traitement, et de l'interrompre si un érythème apparaît.

**Source.** [DOXY 100 mg, comprimé pelliculé · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/61722191/extrait#tab-rcp) (`1b8fd7df8e6658a8`)

> il est conseillé d'éviter toute exposition directe au soleil et aux U.V.

### IG-019 — Peut-on boire de l'alcool avec le Flagyl ?

- [ ] Relu

**Réponse proposée.** Non, l'association du métronidazole (Flagyl) et de l'alcool est déconseillée.

**Source.** [FLAGYL 125 mg/5 ml, suspension buvable · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/65020253/extrait#tab-rcp) (`7dd8c648e8d91b8d`)

> L’utilisation concomitante de métronidazole et d’alcool est déconseillée

### IG-020 — Quelles sont les mises en garde de la ciprofloxacine concernant les tendons ?

- [ ] Relu

**Réponse proposée.** Des tendinites et des ruptures de tendon, surtout du tendon d'Achille, peuvent survenir dès les 48 premières heures et jusqu'à plusieurs mois après l'arrêt. Le risque augmente avec l'âge, l'insuffisance rénale, une greffe d'organe ou les corticoïdes, à éviter. Le traitement doit être arrêté dès les premiers signes de tendinite.

**Source.** [CIFLOX 500 mg, comprimé pelliculé sécable · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/65636245/extrait#tab-rcp) (`d022a1a42de1947e`)

> peuvent survenir dès les premières 48 heures du traitement
>
> l’utilisation concomitante de corticoïdes doit être évitée
>
> Dès les premiers signes de tendinite

### IG-021 — Comment prendre l'azithromycine et pendant combien de jours ?

- [ ] Relu

**Réponse proposée.** Chez l'adulte, en une prise par jour, pendant ou en dehors des repas. Angine ou infection stomatologique : 500 mg par jour pendant 3 jours. Surinfection de bronchite aiguë ou exacerbation de bronchite chronique : 500 mg le premier jour puis 250 mg les 4 jours suivants, soit 5 jours.

**Source.** [AZITHROMYCINE ARROW LAB 500 mg, comprimé pelliculé sécable · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/64350928/extrait#tab-rcp) (`bacbd2d0efee6f8f`)

> 500 mg (1 comprimé) par jour pendant 3 jours
>
> La durée de traitement sera de 5 jours
>
> pendant ou en dehors des repas, en une prise unique journalière

### IG-022 — Le fluconazole est-il contre-indiqué pendant la grossesse ?

- [ ] Relu

**Réponse proposée.** Le RCP ne parle pas de contre-indication absolue : à dose standard et en traitement court, le fluconazole ne doit pas être utilisé pendant la grossesse sauf nécessité absolue. À forte dose ou en traitement prolongé, il est réservé aux infections pouvant mettre la vie en jeu.

**Source.** [BEAGYNE 150 mg, gélule · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/66332081/extrait#tab-rcp) (`82fe2ba8f07ac694`)

> ne doivent pas être utilisés pendant la grossesse sauf nécessité absolue
>
> mettant potentiellement en jeu le pronostic vital

### IG-023 — Quelle est la dose de Xarelto en cas d'insuffisance rénale ?

- [ ] Relu

**Réponse proposée.** Chez l'adulte avec une insuffisance rénale modérée ou sévère (clairance de 15 à 49 ml/min), la dose est de 15 mg une fois par jour dans la fibrillation atriale non valvulaire. Pour une thrombose veineuse ou une embolie pulmonaire : 15 mg deux fois par jour pendant 3 semaines, puis passage de 20 à 15 mg par jour à envisager si le risque de saignement l'emporte. Xarelto n'est pas recommandé si la clairance est inférieure à 15 ml/min.

**Source.** [Xarelto 15 mg comprimés pelliculés · EMA RCP · 4.2 · p. 64](https://www.ema.europa.eu/en/medicines/human/EPAR/xarelto) (`00a5db3375d53d91`)

> la dose recommandée est de 15 mg en une seule prise par jour
>
> deux prises par jour de 15 mg pendant les 3 premières semaines
>
> < 15 ml/min

### IG-024 — Quelles sont les contre-indications de l'apixaban ?

- [ ] Relu

**Réponse proposée.** Hypersensibilité, saignement actif cliniquement significatif, atteinte hépatique associée à une coagulopathie et à un risque de saignement, lésion ou affection à risque significatif d'hémorragie majeure, et traitement concomitant par un autre anticoagulant, sauf relais ou cas particuliers d'héparine non fractionnée.

**Source.** [Eliquis · EMA RCP · 4.3 · p. 7](https://www.ema.europa.eu/en/medicines/human/EPAR/eliquis) (`01f6ac9d81494d83`)

> Saignement actif cliniquement significatif
>
> Atteinte hépatique associée à une coagulopathie
>
> Traitement concomitant avec d’autres anticoagulants

### IG-025 — Que faire en cas de surdosage en dabigatran ?

- [ ] Relu

**Réponse proposée.** Le surdosage augmente le risque de saignement : des tests de coagulation aident à l'évaluer et une diurèse suffisante doit être maintenue. En cas d'hémorragie, il faut arrêter le traitement et rechercher l'origine du saignement. Chez l'adulte, un agent de réversion spécifique existe, l'idarucizumab ; le dabigatran peut aussi être dialysé, avec des données limitées.

**Source.** [Pradaxa · EMA RCP · 4.9 · p. 21](https://www.ema.europa.eu/en/medicines/human/EPAR/pradaxa) (`46ca1c4d779372f3`)

> une diurèse suffisante doit être maintenue
>
> doit être arrêté et l’origine du saignement recherchée
>
> l’agent de réversion spécifique (idarucizumab)

### IG-026 — Quelles précautions avec la warfarine (Coumadine) en cas de risque hémorragique ?

- [ ] Relu

**Réponse proposée.** La warfarine est généralement déconseillée en cas de risque hémorragique : la décision dépend du rapport bénéfice/risque de chaque patient (ulcère récent, hypertension non contrôlée, antécédent d'AVC hémorragique, insuffisance rénale…). Le patient doit être informé du risque de saignement, prendre son traitement chaque jour à la même heure, faire contrôler régulièrement l'INR et se méfier des médicaments associés.

**Source.** [COUMADINE 2 mg, comprimé sécable · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/64631925/extrait#tab-rcp) (`cb7c38c730b844e4`)

> Ce médicament est généralement déconseillé : · en cas de risque hémorragique
>
> Le patient doit être informé du risque de saignement
>
> d'effectuer régulièrement le contrôle biologique (INR)

### IG-027 — Le Previscan peut-il être pris pendant la grossesse ?

- [ ] Relu

**Réponse proposée.** Non : Previscan est contre-indiqué pendant la grossesse (malformations, hémorragies fœtales, fausses couches), sauf chez certaines femmes portant une valve cardiaque mécanique à risque élevé de thromboembolie. Une contraception efficace est nécessaire pendant le traitement et jusqu'à 7 jours après son arrêt.

**Source.** [PREVISCAN 20 mg, comprimé quadrisécable · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/68133651/extrait#tab-rcp) (`15d8aeacd2959617`)

> PREVISCAN est contre-indiqué chez les femmes enceintes, excepté chez les femmes enceintes portant une valve cardiaque mécanique
>
> jusqu’à 7 jours après l’arrêt

### IG-028 — À quoi sert le clopidogrel ?

- [ ] Relu

**Réponse proposée.** Il prévient les événements athérothrombotiques chez l'adulte, notamment après un infarctus du myocarde, un AVC ischémique ou en cas d'artériopathie des membres inférieurs, et dans le syndrome coronaire aigu en association à l'aspirine. Il est aussi indiqué, avec l'aspirine, dans certaines fibrillations auriculaires quand un antivitamine K est impossible.

**Source.** [CLOPIDOGREL ACCORD 75 mg, comprimé pelliculé · ANSM RCP · 4.1](https://base-donnees-publique.medicaments.gouv.fr/medicament/67971897/extrait#tab-rcp) (`6db9791ae0c3a5bd`)

> Prévention secondaire des événements athérothrombotiques
>
> artériopathie oblitérante des membres inférieurs établie
>
> qui ne peuvent être traités par un antivitamine K (AVK)

### IG-029 — Quelle est la posologie de l'amlodipine dans l'hypertension ?

- [ ] Relu

**Réponse proposée.** Chez l'adulte, 5 mg une fois par jour au départ, avec une augmentation possible jusqu'à 10 mg par jour au maximum selon la réponse.

**Source.** [AMLODIPINE ALMUS 10 mg, gélule · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/69622809/extrait#tab-rcp) (`e0a683c45e234668`)

> la posologie initiale habituelle est de 5 mg de AMLODIPINE ALMUS une fois par jour
>
> une posologie maximale de 10 mg

### IG-030 — Le bisoprolol est-il contre-indiqué en cas d'asthme sévère ?

- [ ] Relu

**Réponse proposée.** Oui, l'asthme sévère fait partie des contre-indications du bisoprolol.

**Source.** [BISOPROLOL CRISTERS 1,25 mg, comprimé · ANSM RCP · 4.3](https://base-donnees-publique.medicaments.gouv.fr/medicament/66552355/extrait#tab-rcp) (`90caf02e20e8fcc5`)

> asthme sévère

### IG-031 — Les IEC comme le ramipril sont-ils autorisés pendant la grossesse ?

- [ ] Relu

**Réponse proposée.** Le ramipril est déconseillé pendant le premier trimestre et contre-indiqué aux deuxième et troisième trimestres, car il est toxique pour le fœtus. Si une grossesse est diagnostiquée, le traitement doit être arrêté immédiatement.

**Source.** [RAMIPRIL ALMUS 10 mg, comprimé sécable · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/60049895/extrait#tab-rcp) (`1400205eae455dd3`)

> RAMIPRIL ALMUS est déconseillé pendant le 1er trimestre de la grossesse
>
> aux 2ème et 3ème trimestres de la grossesse
>
> le traitement par IEC doit être arrêté immédiatement

### IG-032 — Quelles précautions d'emploi pour le furosémide (Lasilix) ?

- [ ] Relu

**Réponse proposée.** Surveiller régulièrement la natrémie, la kaliémie (l'hypokaliémie est le risque majeur) et la créatininémie, ainsi que la glycémie chez le diabétique. Prudence en cas d'hypotension, d'insuffisance hépatique, de goutte, de risque de déshydratation ou d'obstruction des voies urinaires.

**Source.** [LASILIX 10 mg/ml, solution buvable · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/63736250/extrait#tab-rcp) (`eb3174832a09035d`)

> La déplétion potassique avec hypokaliémie constitue le risque majeur des diurétiques de l'anse
>
> Le contrôle de la glycémie sera renforcé chez le diabétique
>
> Le contrôle régulier de la créatininémie est généralement recommandé

**À noter.** Complété par le début de la même rubrique (d7bab67995083a92) : foie, hypotension, voies urinaires.

### IG-033 — Quels sont les signes d'un surdosage en digoxine ?

- [ ] Relu

**Réponse proposée.** Des troubles cardiaques avec anomalies de l'ECG, potentiellement graves voire mortels, des troubles digestifs (anorexie, nausées, vomissements, diarrhées), des céphalées, des vertiges et une coloration jaune de la vision.

**Source.** [DIGOXINE NATIVELLE 0,25 mg, comprimé · ANSM RCP · 4.9](https://base-donnees-publique.medicaments.gouv.fr/medicament/67681303/extrait#tab-rcp) (`1f6ba052d0195944`)

> troubles cardiaques avec perturbation de l'ECG potentiellement graves voire mortels
>
> coloration en jaune de la vision

### IG-034 — À quel moment de la journée prendre l'atorvastatine ?

- [ ] Relu

**Réponse proposée.** À n'importe quel moment de la journée, en une seule prise quotidienne, pendant ou en dehors des repas.

**Source.** [ATORVASTATINE ALMUS PHARMA 10 mg, comprimé pelliculé · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/60519117/extrait#tab-rcp) (`afaea5c61a251b3f`)

> quel que soit le moment de la journée, pendant ou en dehors des repas

### IG-035 — Quelles précautions avec la simvastatine concernant les muscles ?

- [ ] Relu

**Réponse proposée.** La simvastatine peut provoquer des atteintes musculaires, parfois une rhabdomyolyse, et le risque augmente avec la dose. Le patient doit signaler rapidement toute douleur, sensibilité ou faiblesse musculaire inexpliquée ; il faut alors mesurer la CPK et arrêter le traitement si elle dépasse 5 fois la normale. La CPK est aussi mesurée avant le traitement chez les patients à risque.

**Source.** [SIMVASTATINE ALMUS 20 mg, comprimé pelliculé · ANSM RCP · 4.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/62039768/extrait#tab-rcp) (`fc45d4f97a15b311`)

> la nécessité de signaler rapidement toute douleur musculaire inexpliquée
>
> le taux de CPK doit être mesuré avant d'initier un traitement

**À noter.** Complété par deux passages de la même rubrique : abdc5c3948d37471 (risque selon la dose) et 295d4b7a777eadc7 (arrêt si CPK > 5x LSN).

### IG-036 — La metformine est-elle contre-indiquée en cas d'insuffisance rénale ?

- [ ] Relu

**Réponse proposée.** Oui si l'insuffisance rénale est sévère (DFG inférieur à 30 mL/min), ou en cas d'affection aiguë pouvant altérer la fonction rénale (déshydratation, infection grave, choc). Au-dessus de ce seuil, la dose est adaptée à la fonction rénale.

**Source.** [STAGID 700 mg, comprimé sécable · ANSM RCP · 4.3](https://base-donnees-publique.medicaments.gouv.fr/medicament/61232102/extrait#tab-rcp) (`507781dc2871452f`)

> Insuffisance rénale sévère (DFG < 30 mL/min)
>
> déshydratation, infection grave, choc

**À noter.** L'adaptation de la dose vient du RCP 4.2 de Glucophage (1f75aff6895e665d).

### IG-037 — Comment prendre le Glucophage par rapport aux repas ?

- [ ] Relu

**Réponse proposée.** Au cours ou à la fin des repas, en 2 ou 3 prises par jour.

**Source.** [GLUCOPHAGE 1000 mg, comprimé pelliculé sécable · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/61052830/extrait#tab-rcp) (`1f75aff6895e665d`)

> 2 ou 3 fois par jour, administré au cours ou à la fin des repas

### IG-038 — Le gliclazide peut-il provoquer une hypoglycémie au volant ?

- [ ] Relu

**Réponse proposée.** Le gliclazide a un effet nul ou négligeable sur la conduite en lui-même, mais les patients doivent connaître les symptômes d'hypoglycémie et être prudents au volant, surtout en début de traitement.

**Source.** [GLICLAZIDE BIOGARAN 80 mg, comprimé sécable · ANSM RCP · 4.7](https://base-donnees-publique.medicaments.gouv.fr/medicament/60707699/extrait#tab-rcp) (`2b13b9b77cccddb8`)

> devront être sensibilisés sur les symptômes d'hypoglycémie
>
> spécialement en début de traitement

### IG-039 — Comment conserver un stylo d'Ozempic ?

- [ ] Relu

**Réponse proposée.** Avant la première utilisation : au réfrigérateur, entre 2 °C et 8 °C, sans congeler. Après ouverture : à moins de 30 °C ou au réfrigérateur, pendant 6 semaines (stylos de 4 doses) ou 8 semaines (stylos de 8 doses). Garder le capuchon pour protéger le stylo de la lumière.

**Source.** [Ozempic 0,25 mg, solution injectable en stylo prérempli · EMA RCP · 6.3 · p. 28](https://www.ema.europa.eu/en/medicines/human/EPAR/ozempic) (`eb9f8221eee88b25`)

> (stylos de 4 doses) 6 semaines
>
> (stylos de 8 doses) 8 semaines
>
> À conserver à une température ne dépassant pas 30°C ou au réfrigérateur

**À noter.** La conservation avant ouverture vient du RCP 6.4 (ab106f8335c02bb4).

### IG-040 — Quand prendre la lévothyroxine dans la journée ?

- [ ] Relu

**Réponse proposée.** Le matin à jeun, en une seule prise, au moins une demi-heure avant le premier repas de la journée.

**Source.** [L-THYROXINE SERB 150 microgrammes/ml, solution buvable en gouttes · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/65532702/extrait#tab-rcp) (`985209c8dee16d9c`)

> La dose journalière totale doit être prise le matin à jeun, au moins une demi-heure avant le premier repas de la journée

### IG-041 — Quelle est la posologie de l'oméprazole pour un reflux gastro-œsophagien ?

- [ ] Relu

**Réponse proposée.** Reflux symptomatique chez l'adulte : 20 mg par jour, 10 mg pouvant suffire ; des examens sont recommandés si les symptômes persistent après 4 semaines. Œsophagite par reflux : 20 mg une fois par jour pendant 4 à 8 semaines, ou 40 mg si elle est sévère.

**Source.** [MOPRAL 10 mg, gélule gastro-résistante · ANSM RCP · 4.2](https://base-donnees-publique.medicaments.gouv.fr/medicament/69606819/extrait#tab-rcp) (`71097014698119db`)

> Traitement du reflux gastro-œsophagien symptomatique La dose recommandée est 20 mg de MOPRAL par jour
>
> Certains patients répondent à la dose de 10 mg par jour
>
> la dose recommandée est 40 mg de MOPRAL une fois par jour

### IG-042 — Quelle est la composition des gélules d'Inexium (ésoméprazole) ?

- [ ] Relu

**Réponse proposée.** Dans le corpus, Inexium est présent en sachets de 10 mg : chaque sachet contient 10 mg d'ésoméprazole, sous forme d'ésoméprazole magnésique trihydraté, avec 6,8 mg de saccharose et 2,8 g de glucose.

**Source.** [INEXIUM 10 mg, granulés pour suspension buvable gastrorésistante en sachet · ANSM RCP · 2](https://base-donnees-publique.medicaments.gouv.fr/medicament/63451237/extrait#tab-rcp) (`94d02c1d489b1dcd`)

> Chaque sachet contient 10mg d’ésoméprazole sous forme d’ésoméprazole magnésique trihydraté
>
> 6,8 mg de saccharose et 2,8 g de glucose

**À noter.** À corriger : le corpus ne contient pas de gélules d'Inexium. Reformuler avec « sachets d'Inexium », ou avec « gélules d'Esomeprazole Almus 20 mg » (6a9b7d754efe7410).

### IG-043 — Le Dépakine (valproate) est-il dangereux pendant la grossesse ?

- [ ] Relu

**Réponse proposée.** Oui. Le valproate est contre-indiqué pendant la grossesse, sauf en l'absence d'alternative thérapeutique appropriée. Environ 11 % des enfants exposés en monothérapie ont une malformation majeure, contre 2 à 3 % dans la population générale, et le risque de troubles neuro-développementaux est accru.

**Source.** [DEPAKINE 200 mg, comprimé gastro-résistant · ANSM RCP · 4.6](https://base-donnees-publique.medicaments.gouv.fr/medicament/67623734/extrait#tab-rcp) (`40da7562e935e58d`)

> environ 11 % des enfants nés de mères épileptiques traitées par le valproate en monothérapie
>
> (environ 2-3 %)
>
> troubles neuro-développementaux

**À noter.** La contre-indication vient du premier passage de la même rubrique (c19483ed58317a55).

### IG-044 — Le Tegretol peut-il provoquer une somnolence au volant ?

- [ ] Relu

**Réponse proposée.** Oui. Le Tegretol a une influence modérée sur la conduite et peut provoquer somnolence, étourdissements, sensations vertigineuses, ataxie et vision trouble ou double.

**Source.** [TEGRETOL 200 mg, comprimé sécable · ANSM RCP · 4.7](https://base-donnees-publique.medicaments.gouv.fr/medicament/61009918/extrait#tab-rcp) (`9f40d87972594aea`)

> a une influence modérée sur l’aptitude à conduire
>
> étourdissement, somnolence, sensations vertigineuses, ataxie

### IG-045 — Quelles sont les contre-indications de l'escitalopram ?

- [ ] Relu

**Réponse proposée.** Hypersensibilité, association à un IMAO non sélectif irréversible, à un inhibiteur réversible de la MAO-A (moclobémide) ou au linézolide, allongement acquis ou congénital de l'intervalle QT, et association à d'autres médicaments qui allongent le QT.

**Source.** [ESCITALOPRAM ALMUS 5 mg, comprimé pelliculé · ANSM RCP · 4.3](https://base-donnees-publique.medicaments.gouv.fr/medicament/62527664/extrait#tab-rcp) (`938adbcf44ef8071`)

> inhibiteur de la monoamine oxydase (IMAO) non sélectif et irréversible est contre-indiquée
>
> allongement acquis ou congénital de l’intervalle QT

### IG-046 — Le zolpidem (Stilnox) entraîne-t-il une somnolence le lendemain ?

- [ ] Relu

**Réponse proposée.** Oui, c'est possible : somnolence, baisse de la vigilance et altération de la conduite peuvent persister le lendemain matin. Il est recommandé de dormir 8 heures sans interruption entre la prise et la conduite, et de ne pas boire d'alcool.

**Source.** [STILNOX 10 mg, comprimé pelliculé sécable · ANSM RCP · 4.7](https://base-donnees-publique.medicaments.gouv.fr/medicament/63179285/extrait#tab-rcp) (`19e850a0a1df23dd`)

> altération de la conduite le matin suivant la prise du traitement
>
> une durée de sommeil ininterrompue de 8 heures est recommandée

### IG-047 — Quelle est la conduite à tenir en cas de surdosage en salbutamol ?

- [ ] Relu

**Réponse proposée.** Surveillance et traitement symptomatique. La kaliémie doit être surveillée, car une hypokaliémie peut survenir, ainsi que le lactate sérique en raison du risque d'acidose lactique.

**Source.** [SALBUTAMOL RENAUDIN 5 mg/5 ml, solution injectable · ANSM RCP · 4.9](https://base-donnees-publique.medicaments.gouv.fr/medicament/63266758/extrait#tab-rcp) (`93ea5b0fcb57ab3b`)

> La kaliémie doit donc être surveillée en cas de surdosage
>
> surveiller les taux sériques de lactate
>
> Conduite à tenir : surveillance et traitement symptomatique

**À noter.** Ce passage concerne la forme injectable. Préciser la forme dans la question ?

### IG-048 — Comment conserver la cétirizine ?

- [ ] Relu

**Réponse proposée.** Cela dépend de la spécialité : à une température ne dépassant pas 30 °C pour Cétirizine Almus 10 mg ; d'autres présentations ne demandent pas de précautions particulières de conservation.

**Source.** [CETIRIZINE ALMUS 10 mg, comprimé pelliculé sécable · ANSM RCP · 6.4](https://base-donnees-publique.medicaments.gouv.fr/medicament/62005883/extrait#tab-rcp) (`b48390d431e59bb3`)

> A conserver à une température ne dépassant pas 30°C

**À noter.** Exemple sans précaution particulière : Cétirizine Arrow en gouttes (93bcc4ed78117b18).

### IG-049 — What is the recommended dose of Eliquis for preventing stroke in atrial fibrillation?

- [ ] Relu

**Réponse proposée.** The recommended dose for adults with non-valvular atrial fibrillation is 5 mg taken orally twice daily. It is reduced to 2.5 mg twice daily in patients with at least two of the following: age 80 or over, body weight 60 kg or less, serum creatinine 1.5 mg/dL (133 micromol/L) or more.

**Source.** [Eliquis 2,5 mg comprimés pelliculés · EMA RCP · 4.2 · p. 2](https://www.ema.europa.eu/en/medicines/human/EPAR/eliquis) (`c4ee07af75fc70ff`)

> La dose recommandée d’apixaban est de deux prises orales de 5 mg par jour
>
> âge ≥ 80 ans, poids corporel ≤ 60 kg, ou créatinine sérique ≥ 1,5 mg/dL

**À noter.** Réponse en anglais, comme la question ; le prompt de l'agent impose le français. À trancher avec Fayfa.

### IG-050 — What are the possible side effects when driving with desloratadine (Aerius)?

- [ ] Relu

**Réponse proposée.** Aerius has no or negligible influence on the ability to drive. Most people do not feel drowsy, but responses vary, so patients should check how they react to it before driving or using machines.

**Source.** [Aerius · EMA RCP · 4.7 · p. 4](https://www.ema.europa.eu/en/medicines/human/EPAR/aerius) (`82e85349126ee8a6`)

> Aerius n’a qu’un effet négligeable, voire inexistant
>
> la plupart des personnes ne ressentent pas de somnolence

**À noter.** Réponse en anglais, comme IG-049.
