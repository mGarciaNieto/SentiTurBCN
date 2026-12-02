# Pipeline d'integració i indicadors (T17)

El comandament integra la mostra Silver amb les sortides de sentiment (T10)
i d'assignació de temes (T13). Cadascuna de les dues sortides ha de tenir
exactament els mateixos `review_id` únics que Silver. Les tres entrades accepten
un fitxer Parquet o un directori amb una taula Delta local.

```bash
python -m sentiturbcn.pipeline \
  --silver data/interim/silver_sample.parquet \
  --sentiments data/interim/sentiments.parquet \
  --review-topics data/interim/review_topics \
  --gold-output data/interim/gold_sample.parquet
```

`--gold-output` és opcional i el destí ha de ser nou. La sortida JSON mostra les
files de Silver i Gold, les files d'indicadors i el total de ressenyes
comptades. Amb la mostra Silver v1, s'esperen 1.000 ressenyes comptades.
Amb `--topic-catalog` també es valida el catàleg de T14 amb els mateixos
requisits que aplica la càrrega i se'n mostra el nombre de files.

## Càrrega a PostgreSQL

Instal·leu les dependències opcionals amb `pip install -e '.[postgres]'` i
configureu les variables `POSTGRES_*` a l'entorn. Amb el PostgreSQL de Docker
i el comandament executat des de l'amfitrió, el servidor és `127.0.0.1`.

Afegiu `--load` i els arguments `--topic-catalog`, `--sentiment-model` i
`--embedding-model`. El catàleg és una entrada Parquet o Delta amb una fila
per `topic_id` i els camps `label` i `keywords`. Ha d'incloure tots els temes
referenciats, també el `-1` si hi ha ressenyes sense tema. Indiqueu els models
que han generat les prediccions i els embeddings. Podeu indicar la data de
la captura amb `--capture-date AAAA-MM-DD`. La càrrega crea un `run_id` i
el retorna al resum JSON.

Si s'ha desat Gold i després ha fallat la càrrega, podeu tornar a provar la
càrrega ometent `--gold-output`. Els recomptes es desen en una sola
transacció a PostgreSQL.
