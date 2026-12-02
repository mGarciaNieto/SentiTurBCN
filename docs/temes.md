# Agrupació temàtica de les ressenyes — T13

El mòdul [topics.py](../src/sentiturbcn/topics.py) agrupa les ressenyes per
temes amb BERTopic a partir dels vectors calculats a T12
([embeddings](embeddings.md)). No es torna a executar el model d'embeddings:
BERTopic rep els vectors ja calculats i hi aplica UMAP, HDBSCAN i c-TF-IDF.

## Entrada i resultat

| | Camps |
| --- | --- |
| Ressenyes | Taula Delta o fitxer Parquet amb `review_id` i `text_clean` (contracte silver) |
| Embeddings | Taula Delta de T12 amb `review_id` i `embedding` |
| Resultat per ressenya | Taula Delta amb `review_id` i `topic_id` |
| Resultat per tema | Taula Delta amb `topic_id`, `review_count` i `keywords` |

- Les ressenyes i els vectors s'aparellen per `review_id`, no per posició. Si
  els dos conjunts d'identificadors no coincideixen, el procés s'atura.
- `topic_id = -1` indica una ressenya sense tema. La resta de temes es numeren
  des de 0, de més a menys ressenyes.
- `keywords` conté els termes més representatius de cada tema. Són la base per
  posar-hi nom a T14 (vegeu [Etiquetatge dels temes](#etiquetatge-dels-temes--t14)).
- Cap de les dues taules conté textos de ressenyes.
- Si alguna de les sortides ja existeix, no se sobreescriu, i no s'escriu res
  fins que el resultat complet està calculat.

## Reproductibilitat

La llavor (42 per defecte) fixa UMAP, que és l'única part aleatòria. Les
ressenyes s'ordenen per `review_id` abans de l'ajust, de manera que l'ordre de
les taules d'entrada no canvia el resultat. Amb les mateixes dades, llavor i
versions de les biblioteques, dues execucions donen els mateixos temes.

## Execució

L'agrupació s'executa al servei `nlp` de `docker-compose`, com els embeddings.
El directori `data/` ha d'existir abans de la primera execució (`mkdir -p
data`); si no, Docker el crea amb l'usuari root.

```bash
docker compose --profile nlp build nlp
docker compose --profile nlp run --rm nlp python -m sentiturbcn.topics \
  --reviews data/silver/sample.parquet --embeddings data/gold/embeddings \
  --review-topics-output data/gold/review_topics \
  --topics-output data/gold/topics
```

| Opció | Valor per defecte | Efecte |
| --- | --- | --- |
| `--seed` | 42 | Llavor d'UMAP |
| `--min-topic-size` | 10 | Mínim de ressenyes perquè HDBSCAN formi un tema |
| `--max-topics` | sense límit | Fusiona els temes més semblants fins a quedar-ne com a màxim aquest nombre, comptant el grup sense tema |
| `--outlier-threshold` | desactivat | Assigna cada ressenya sense tema al tema més proper si la similitud supera el llindar |

Les paraules buides que es descarten dels termes són les de l'anglès, l'idioma
de la primera mostra.

El procés mostra un resum amb el nombre de temes, la proporció de ressenyes
sense tema i la comparació amb els criteris d'acceptació (almenys 6 temes i
menys del 30 % de ressenyes sense tema).

## Validació

Les proves de [test_topics.py](../tests/test_topics.py) utilitzen un model
simulat, sense BERTopic ni textos reals.

He executat BERTopic 0.17.4 al contenidor (límit de 4 CPU i 6 GB) amb textos
artificials generats a partir de vuit temes coneguts:

| Ressenyes | Opcions | Temes | Sense tema | Temps |
| --- | --- | --- | --- | --- |
| 2.000 | per defecte | 87 | 8,75 % | uns 25 s |
| 2.000 | `--max-topics 8` | 7 | 8,75 % | uns 25 s |
| 2.000 | `--max-topics 8 --outlier-threshold 0.3` | 7 | 0,2 % | uns 25 s |
| 10.000 | `--max-topics 12` | 11 | 2,83 % | 1 min 11 s |

Dues execucions amb les mateixes opcions han donat exactament la mateixa
assignació. Els 10.000 embeddings previs han trigat 59 segons.

Aquests textos són plantilles repetitives, de manera que el nombre de temes i
la proporció sense tema no són representatius. Els valors de
`--min-topic-size`, `--max-topics` i `--outlier-threshold` s'han de decidir
amb la mostra silver real.

## Etiquetatge dels temes — T14

BERTopic només dona números i paraules clau. El mòdul
[topic_labels.py](../src/sentiturbcn/topic_labels.py) permet posar a cada tema
una etiqueta llegible (Neteja, Soroll, Ubicació...) en dos passos. Les
etiquetes les decideix una persona; el codi no n'inventa cap.

1. **Full d'etiquetatge.** Genera un CSV amb una fila per tema: `topic_id`,
   `review_count`, `keywords`, una columna `label` buida i fins a tres
   ressenyes d'exemple. Els exemples són els textos anonimitzats més propers
   al centre del tema (similitud del cosinus amb la mitjana dels seus
   embeddings), sense repeticions i retallats a 300 caràcters. La fila del
   tema `-1` ja porta l'etiqueta «Sense tema».

   ```bash
   docker compose --profile nlp run --rm nlp python -m sentiturbcn.topic_labels sheet \
     --topics data/gold/topics --review-topics data/gold/review_topics \
     --reviews data/silver/sample.parquet --embeddings data/gold/embeddings \
     --output data/gold/topic_labels.csv
   ```

   El full conté textos de ressenyes: es queda a `data/` i no es versiona ni
   es comparteix (`*.csv` és a `.gitignore`).

2. **Aplicació de les etiquetes.** Després d'omplir la columna `label` (amb
   qualsevol editor o amb Excel; s'accepten comes i punts i coma), es desa la
   taula Delta de temes etiquetats, que és la que carrega
   [indicators_db.py](../src/sentiturbcn/indicators_db.py):

   ```bash
   docker compose --profile nlp run --rm nlp python -m sentiturbcn.topic_labels apply \
     --topics data/gold/topics --labels data/gold/topic_labels.csv \
     --output data/gold/topic_labels
   ```

La taula resultant té `topic_id`, `label`, `keywords` i `review_count`, sense
textos. El procés s'atura si algun tema queda sense etiqueta, si una etiqueta
fa referència a un tema que no existeix, si passa de 40 caràcters o si dos
temes comparteixen etiqueta (en aquest cas, cal fusionar-los amb
`--max-topics` o canviar-ne una). El resum compara el resultat amb el criteri
d'acceptació d'almenys 6 temes etiquetats i menys del 30 % de ressenyes sense
tema.

Els identificadors dels temes canvien si es torna a executar T13 amb altres
dades o opcions, de manera que cada execució necessita un full nou.

### Validació de T14

Les proves de [test_topic_labels.py](../tests/test_topic_labels.py) utilitzen
vectors i textos artificials. He fet una prova completa amb 3.000 ressenyes
artificials: embeddings, BERTopic (`--max-topics 10 --outlier-threshold 0.3`,
9 temes), full d'etiquetatge desat amb punt i coma, aplicació de les
etiquetes, càrrega a PostgreSQL 16 i quadre de comandament, que mostra les
etiquetes sense errors. L'etiquetatge real queda pendent de la mostra silver
real i de les opcions de BERTopic que s'hi ajustin.
