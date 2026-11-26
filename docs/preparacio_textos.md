# T09: preparació de textos per a NLP

Responsable: Arnau. Dependències: T08 per identificar l'anglès i T06 per
disposar de textos anonimitzats. El mòdul `sentiturbcn.text_preparation`
treballa sobre la mostra silver anglesa amb les vuit columnes acordades.
Reutilitza la validació i la lectura/escriptura de `storage.py`.
El contracte valida l'estructura, però la revisió de l'anonimització correspon
a l'etapa anterior.

Normalitza Unicode a NFC, descodifica entitats HTML, substitueix etiquetes
habituals de format (`p`, `br`, `div`, `span`, `b`, `strong`, `i`, `em`, `u`,
`ul`, `ol`, `li`, `a`) per espais i unifica els espais i salts de línia.
Elimina l'espai d'amplada zero i el marcador BOM. Conserva majúscules,
negacions, accents, puntuació, emojis i marcadors com `[PERSON]` o `<PERSON>`.
El tractament HTML és conservador i es limita a aquestes etiquetes de format.
La tokenització i el límit de tokens es resoldran amb el model a T10.

El resultat conserva les vuit columnes, els identificadors, les metadades,
l'ordre i el recompte. Només actualitza `text_clean`. Si algun text queda
buit, rebutja l'operació per poder revisar-lo sense perdre files silenciosament.
La sortida utilitza l'escriptura protegida existent, que conserva els fitxers
de destí i publica el Parquet complet.

## Execució

Amb l'entorn virtual activat, des de l'arrel del projecte:

```bash
python -m sentiturbcn.text_preparation --input data/interim/silver_sample.parquet --output data/interim/silver_nlp.parquet
```

Les dues rutes són arguments obligatoris. L'entrada de l'exemple ha de ser
la mostra anonimitzada generada a T06; `reviews_languages.parquet` encara
conté `text` original i no compleix aquest contracte. El comandament mostra
només el nombre de files i el de textos modificats. Els fitxers reals es
conserven fora de Git.

## Validació

Les proves utilitzen exemples artificials de format HTML, Unicode,
marcadors, negacions i emojis, així com casos buits i contractes incorrectes.
També comproven la preservació de metadades i l'execució del comandament amb
lectura i escriptura Parquet, inclòs el rebuig de sobreescriptures.

```bash
python -m pytest tests/test_text_preparation.py
python -m ruff check .
python -m ruff format --check .
```

## Prova local amb dades reals

S'ha executat una prova local a partir de les 927.599 files de T08, amb
546.789 candidates etiquetades com a anglès. S'han seleccionat 1.000 ressenyes
amb `sha256-v1` i llavor 42, comprovant la mateixa selecció en invertir l'ordre
de les candidates.

Per preparar l'entrada provisional s'ha utilitzat un script local de prova,
conservat fora de Git a `data/interim/t09_real/run_local_trial.py`, amb regex
de correus i telèfons i NER `en_core_web_sm` 3.8.0 (spaCy 3.8.18). Per a aquesta
prova s'ha instal·lat spaCy separadament amb `pip install 'spacy>=3.8,<3.9'`
i el model `en_core_web_sm` 3.8.0. T09 utilitza les dependències existents del
projecte. Aquesta prova complementa la
dependència pendent de T06, que encara necessita una implementació versionada.

S'han substituït 405 mencions detectades com a persones. Les regex no han
detectat correus ni telèfons residuals. Aquestes comprovacions no certifiquen
l'absència d'altres formes de dades personals. La normalització s'ha aplicat
abans del NER per tractar entitats HTML; el comandament T09 posterior ha
conservat les 1.000 files i no ha introduït més canvis en els textos.

Per aïllar l'efecte de T09, s'ha comparat el text original de T08 amb el
resultat d'aplicar-hi directament `prepare_text()`: 328 de les 1.000 ressenyes
presenten canvis de format. La comparació posterior amb l'anonimització
provisional mostra 279 textos amb substitucions addicionals. Aquest recompte
és de textos afectats; les 405 mencions de persones poden correspondre a
diverses substitucions dins d'una mateixa ressenya.

La sortida provisional es conserva a
`data/interim/t09_real/silver_nlp_candidate.parquet`. També s'ha preparat una
selecció reproduïble de 100 textos per a revisió manual i visors HTML locals
amb totes les columnes. La revisió humana i la validació de privacitat estan
pendents abans de compartir la mostra o carregar-la al núvol.
