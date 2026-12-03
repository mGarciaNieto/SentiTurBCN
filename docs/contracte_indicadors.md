# Contracte dels indicadors

Aquest document defineix la estrcutura de les taules PostgreSQL que alimenten el dashboard. L'esquema es crea amb
[db/postgres/001_indicators.sql](../db/postgres/001_indicators.sql), que es pot
tornar a executar sense efectes si les taules ja existeixen.

PostgreSQL només conté recomptes agregats. No s'hi desen textos de ressenyes,
`review_id`, `listing_id` ni cap altre identificador.

## Origen

Cada ressenya de gold té un sentiment (`positive`, `neutral` o `negative`) i un
únic tema de BERTopic. Les ressenyes sense tema reben el tema `-1`. L'agregació
creua aquests resultats amb els camps de silver `review_date`, `district`,
`room_type` i `language`, i amb la font de cada ressenya.

L'agregació tradueix els camps propis de cada font a un vocabulari comú, de
manera que es puguin combinar diverses fonts sense canviar l'esquema.

## Tipus d'establiment

Es guarden dos nivells:

- `establishment_type`: categoria general, comparable entre fonts.
- `establishment_subtype`: detall propi de la font.

| Font | Valor d'origen | `establishment_type` | `establishment_subtype` |
| --- | --- | --- | --- |
| `inside_airbnb_bcn` | `room_type = Entire home/apt` | `tourist_apartment` | `entire_home` |
| `inside_airbnb_bcn` | `room_type = Private room` | `tourist_apartment` | `private_room` |
| `inside_airbnb_bcn` | `room_type = Shared room` | `tourist_apartment` | `shared_room` |
| `inside_airbnb_bcn` | `room_type = Hotel room` | `hotel` | `hotel_room` |
| Qualsevol | Valor absent o no reconegut | `unknown` | `unknown` |

`data_source` indica la plataforma d'origen i `establishment_type` el tipus
d'establiment. Una habitació d'hotel publicada a Airbnb es classifica com a
`hotel` amb `data_source = inside_airbnb_bcn`.

Valors admesos per a `establishment_type`: `tourist_apartment`, `hotel` i
`unknown`. Una font nova que necessiti altres valors (per exemple `restaurant`)
els ha d'afegir primer en aquesta taula. Això implica un canvi d'abast que s'ha
de recollir a la memòria i en una acta.

## Taules

Totes les taules són a l'esquema `indicators`.

### `pipeline_run`

Una fila per execució del pipeline. Cada execució afegeix dades noves i no
esborra les anteriors.

| Camp | Contingut |
| --- | --- |
| `run_id` | Identificador de l'execució, generat per PostgreSQL. |
| `created_at` | Moment de la càrrega. |
| `review_count` | Ressenyes processades en l'execució, sumant totes les fonts. |
| `sentiment_model` | Model de sentiments utilitzat. |
| `embedding_model` | Model d'embeddings utilitzat. |

La vista `latest_run` retorna l'execució més recent, que és la que mostra el
quadre de comandament.

### `run_source`

Fonts processades en cada execució. Una execució pot combinar-ne diverses.

| Camp | Contingut |
| --- | --- |
| `run_id` | Execució. |
| `data_source` | Font de les ressenyes, per exemple `inside_airbnb_bcn`. |
| `source_capture_date` | Data de la captura d'origen. |
| `review_count` | Ressenyes processades d'aquesta font. |

### `topic`

Temes detectats en cada execució.

| Camp | Contingut |
| --- | --- |
| `run_id` | Execució. |
| `topic_id` | Identificador del tema de BERTopic; `-1` per a les ressenyes sense tema. |
| `label` | Etiqueta assignada (neteja, transport, preu...). |
| `keywords` | Paraules més representatives del tema. |
| `is_outlier` | Cert per al tema `-1`. |

### `review_counts`

Recompte de ressenyes per mes, font, districte, tipus i subtipus
d'establiment, idioma i tema, desglossat per sentiment.

| Camp | Contingut |
| --- | --- |
| `run_id` | Execució. |
| `period_month` | Primer dia del mes de la ressenya. |
| `data_source` | Font; ha d'existir a `run_source` per a la mateixa execució. |
| `district` | Districte; `unknown` si no se'n disposa. |
| `establishment_type` | Tipus d'establiment; vegeu [Tipus d'establiment](#tipus-destabliment). |
| `establishment_subtype` | Subtipus propi de la font; `unknown` si no se'n disposa. |
| `language` | `en`, `es` o `ca`. |
| `topic_id` | Tema. |
| `review_count` | Total de ressenyes del grup. |
| `positive_count`, `neutral_count`, `negative_count` | Ressenyes de cada sentiment. La suma ha de coincidir amb `review_count`. |

Només s'hi desen grups amb almenys una ressenya.

## Càlcul dels indicadors

Es guarden recomptes, no percentatges, perquè es puguin sumar en qualsevol
agrupació. El quadre de comandament calcula els indicadors a partir de les sumes:

| Indicador | Càlcul |
| --- | --- |
| Evolució de la satisfacció | `(positive - negative) / review_count` per `period_month` |
| Motius de queixa | Temes amb més ressenyes `negative` |
| Aspectes valorats | Temes amb més ressenyes `positive` |
| Diferències per zona o establiment | Els indicadors anteriors agrupats per `district`, `establishment_type` o `establishment_subtype` |
| Diferències per font | Els indicadors anteriors agrupats per `data_source` |
| Ressenyes sense tema | Percentatge de `review_count` amb `topic_id = -1` |

Per evitar conclusions basades en molt poques ressenyes, el quadre de
comandament no mostra cap valor calculat sobre menys de 5 ressenyes.

## Integració dels resultats per ressenya (T16)

He definit [la unió de T16](../src/sentiturbcn/integration.py) a partir de
Silver, les prediccions de T10 (`review_id`, `sentiment`) i les assignacions de
T13 (`review_id`, `topic_id`). Les dues entrades de resultats han de contenir els
mateixos identificadors únics que Silver, encara que arribin en ordres diferents.
Conservo l'ordre de Silver al Parquet Gold i els valors `-1` assignats a les
ressenyes sense tema. El fitxer Gold conté els tres camps que consumeix l'agregació.

En la prova amb Silver v1, les dues sortides reals han coincidit exactament
amb els 1.000 identificadors únics de Silver. T16 ha retornat 1.000 files
Gold i el recompte d'indicadors posterior també ha conservat les 1.000
ressenyes.

## Agregació

El mòdul [indicators.py](../src/sentiturbcn/indicators.py) genera les files de
`review_counts` amb la funció `aggregate_review_counts`. Rep dues taules que es
relacionen per `review_id`:

| Entrada | Camps utilitzats |
| --- | --- |
| Silver | `review_id`, `review_date`, `language`, `district`, `room_type` |
| Resultats per ressenya (gold) | `review_id`, `sentiment`, `topic_id` |

- Les ressenyes d'idiomes diferents de `en`, `es` i `ca` es descarten.
- Totes les altres han de tenir un resultat; si no, l'agregació s'atura.
- Els districtes absents o buits es desen com a `unknown`.
- El resultat no conté `run_id`, que s'assigna en carregar les files a PostgreSQL.

Les proves de [test_indicators.py](../tests/test_indicators.py) utilitzen dades
artificials. També he carregat 1.474 files agregades a partir de 2.000 ressenyes
artificials en un PostgreSQL 16 creat amb l'esquema, sense cap rebuig de les
restriccions.

## Càrrega

El mòdul [indicators_db.py](../src/sentiturbcn/indicators_db.py) carrega una
execució amb `load_run`. Rep els recomptes de `aggregate_review_counts` i la
taula de temes (`topic_id`, `label`, `keywords`), i omple `pipeline_run`,
`run_source`, `topic` i `review_counts` en una sola transacció: si alguna fila
incompleix una restricció, no es desa res. Cada càrrega crea un `run_id` nou.

Abans de connectar, comprova que tots els temes dels recomptes tenen etiqueta.
Els totals de `pipeline_run` i `run_source` se sumen a partir dels recomptes.

La connexió es llegeix de les variables `POSTGRES_*` del fitxer `.env`, de
manera que passar del PostgreSQL local al del núvol només és un canvi de
configuració.

### PostgreSQL local

El servei `postgres` de `docker-compose.yaml` (perfil `postgres`) és l'alternativa
local a la instància del núvol. En crear el volum executa els fitxers de
`db/postgres/`. Al `.env` cal posar `POSTGRES_HOST=postgres`,
`POSTGRES_SSLMODE=disable` i una contrasenya a `POSTGRES_PASSWORD`.

```bash
docker compose --profile postgres up -d --wait postgres
docker compose run --rm dashboard python -m sentiturbcn.synthetic_indicators --load
```

El segon comandament genera 5.000 ressenyes artificials amb llavor 42, les
agrega i les carrega com una execució amb el model `synthetic`. Admet
`--reviews`, `--seed` i `--languages en,es,ca`. Serveix per desenvolupar el
quadre de comandament sense dades reals.

### Càrrega de resultats reals

El mateix mòdul es pot executar com a comandament. Llegeix silver, gold
(`review_id`, `sentiment`, `topic_id`, generat a T16) i els temes etiquetats de
T14, en formats Delta o Parquet, n'agrega els recomptes i els carrega com una
execució nova:

```bash
docker compose run --rm -v ./data:/app/data:ro dashboard \
  python -m sentiturbcn.indicators_db \
  --silver data/silver/sample.parquet --gold data/gold/gold.parquet \
  --topics data/gold/topic_labels \
  --data-source inside_airbnb_bcn --capture-date 2026-09-17
```

- Fa servir el contenidor `dashboard` perquè ja té el client de PostgreSQL. El
  directori `data/` s'hi munta només en lectura i només per a aquesta ordre; el
  quadre de comandament continua sense accés a les dades.
- `--dry-run` fa totes les comprovacions i l'agregació i mostra el resum sense
  connectar a PostgreSQL.
- Els models que es desen a `pipeline_run` són, per defecte, els de T10 i T12;
  es poden canviar amb `--sentiment-model` i `--embedding-model`.
- Si algun tema de gold no té etiqueta, s'atura abans de connectar.

He provat el comandament amb 3.000 ressenyes artificials que han passat per
embeddings, BERTopic i T14: s'han carregat 2.465 files de `review_counts` que
sumen 3.000 ressenyes, amb la data de captura i els noms dels models.

Si canvia l'esquema, cal recrear el volum (s'esborren les dades locals):

```bash
docker compose --profile postgres down -v
```

He comprovat aquests comandaments amb PostgreSQL 16: les 5.000 ressenyes
artificials generen 3.518 files de `review_counts` que sumen 5.000, i una
càrrega amb un idioma no admès es rebutja sense deixar cap execució a mitges.

## Gràfics del quadre de comandament (T19)

El mòdul [dashboard_charts.py](../src/sentiturbcn/dashboard_charts.py) genera
els gràfics amb Altair a partir de les taules de
[dashboard_data.py](../src/sentiturbcn/dashboard_data.py). La funció
`sentiment_shares` passa els recomptes a una fila per grup i sentiment, i omet
els grups amb menys de 5 ressenyes.

| Pestanya | Gràfic |
| --- | --- |
| Resum | Barra única amb el repartiment del sentiment i el percentatge de cada tram |
| Evolució | Línia de satisfacció mensual sobre l'escala de −1 a +1 amb la línia del 0, i ressenyes per mes apilades per sentiment |
| Temes | Motius de queixa (vermell) i aspectes valorats (blau), i repartiment del sentiment per tema |
| Zones i establiments | Repartiment del sentiment per districte, tipus i subtipus, de més a menys satisfacció |

Els colors són els mateixos a tots els gràfics: vermell per al negatiu, gris per
al neutre i blau per al positiu. He comprovat que el vermell i el blau es
distingeixen amb els tres tipus de daltonisme habituals, sobre fons clar i fosc.
Cada barra mostra en passar-hi el ratolí el nombre de ressenyes, el percentatge,
la satisfacció i el total del grup, i les taules de cada pestanya conserven els
valors exactes.

## Filtres i evolució temporal (T20)

A sobre de les pestanyes hi ha els filtres, que s'apliquen a totes: període
(de mes a mes), districte, tipus d'establiment, subtipus i tema. Si l'execució
té més d'un idioma, també apareix un filtre d'idioma. Un filtre buit no filtra
res, i el botó «Esborra els filtres» els torna tots a l'estat inicial. Quan hi
ha algun filtre actiu, el quadre indica quantes ressenyes es mostren del total.
La funció `filter_counts` de [dashboard_data.py](../src/sentiturbcn/dashboard_data.py)
aplica els filtres sobre els recomptes, abans de calcular cap indicador.

La pestanya Evolució permet agrupar per mes, trimestre o any (`by_period`).
Com que no es mostra cap valor calculat sobre menys de 5 ressenyes, amb una
mostra petita molts mesos queden buits; el quadre indica quants períodes
s'amaguen, i agrupar per trimestre o any els recupera.
