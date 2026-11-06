# T08: detecció d'idioma

Responsable: Arnau.

Entrada: base local preparada per Manuel (T05/T06), amb les columnes `review_id` i `text` de tipus string.

No requereix que l'anonimització de T06 estigui acabada: s'executa íntegrament en local.

***

El mòdul `sentiturbcn.language` utilitza els perfils inclosos de `langdetect`, amb llavor 42 i un detector nou per ressenya.

No modifica el text, no elimina files i conserva les metadades i l'ordre.

Afegeix `language` amb el codi detectat; els nuls, textos sense lletres i errors de detecció reben `und`.

No aplica cap llindar de confiança: els textos curts o multilingües poden rebre etiquetes incorrectes encara que l'execució sigui reproduïble.

Cal revisar una selecció de textos localment abans de donar les etiquetes reals per validades. Les proves artificials no acrediten precisió en dades reals.

## Execució local

Des de l'arrel del projecte, amb l'entorn virtual activat:

```bash
python -m pip install -e '.[dev]'
python -m sentiturbcn.language --input data/interim/reviews_base.parquet --output data/interim/reviews_languages.parquet
```

Les rutes són arguments obligatoris; `--seed` (42) i `--batch-size` (1000) són opcionals.

El processament es fa per blocs per limitar la memòria.

No sobreescriu fitxers. En cas d'error no publica una sortida parcial.

El resum JSON inclou files totals, recomptes per idioma, casos `und`, llavor i versió de `langdetect`, sense textos ni identificadors.

També es pot executar amb Docker (PowerShell, dependències instal·lades al contenidor):

```powershell
docker run --rm -v "${PWD}:/app" -w /app python:3.12-slim sh -c "pip install -q -e . && python -m sentiturbcn.language --input data/interim/reviews_base.parquet --output data/interim/reviews_languages.parquet"
```

La sortida continua contenint text original: no és silver ni està anonimitzada.

No s'ha de pujar a Git ni a Databricks. No s'han executat dades reals com a part
d'aquesta implementació; els recomptes reals i la revisió manual estan pendents.

## Integració posterior

Cal filtrar `language == "en"` abans de cridar `sampling.select_reviews`, que exigeix candidates exclusivament angleses. El mostreig i l'anonimització no formen part de T08. Els altres idiomes es conserven en aquesta base intermèdia per al recompte, però no entren a la primera mostra.

## Comprovacions

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

Les proves utilitzen dades artificials: anglès, castellà, català, francès, casos no detectables, repetibilitat i ordre, preservació de camps, contracte d'entrada, processament per blocs, protecció contra sobreescriptura i CLI.

Referència: [documentació oficial de langdetect](https://github.com/Mimino666/langdetect).
