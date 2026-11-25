# Embeddings de les ressenyes — T12

El mòdul [embeddings.py](../src/sentiturbcn/embeddings.py) calcula un vector per
ressenya amb el model preentrenat
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. Aquests vectors
són l'entrada de l'agrupació temàtica amb BERTopic (T13).

## Entrada i resultat

| | Camps |
| --- | --- |
| Entrada | Taula Delta o fitxer Parquet amb `review_id` i `text_clean` (contracte silver) |
| Resultat | Taula Delta amb `review_id` i `embedding` (384 valors `float32`) |

- El resultat no conté textos: només l'identificador i el vector.
- Els vectors estan normalitzats (norma 1) i conserven l'ordre de l'entrada.
- Els textos buits o nuls i els identificadors repetits aturen el procés.
- Si la taula de sortida ja existeix, no se sobreescriu.
- La taula s'escriu amb la biblioteca `deltalake`, sense Spark, en una única
  versió. Si el procés falla, no queda cap taula a mig escriure.
- Amb `--output-format parquet` el resultat és un únic fitxer Parquet.

## Execució

El càlcul s'executa al servei `nlp` de `docker-compose`, que només s'inicia
sota demanda. La imatge utilitza PyTorch per a CPU.

```bash
docker compose --profile nlp build nlp
docker compose --profile nlp run --rm nlp python -m sentiturbcn.embeddings \
  --input data/silver/sample.parquet --output data/gold/embeddings
```

El directori `data/` es munta dins del contenidor i continua fora de Git. El
model es descarrega en la primera execució i es conserva al volum `nlp-models`.
A Linux, si l'usuari no té l'identificador 1000, cal indicar-lo amb les
variables `NLP_UID` i `NLP_GID`.

## Validació

Les proves de [test_embeddings.py](../tests/test_embeddings.py) utilitzen un
model simulat, sense descàrregues ni textos reals.

He executat el model real al contenidor amb textos artificials (límit de 4 CPU
i 6 GB), amb sentence-transformers 5.7.0 i deltalake 1.6.6: 2.000 vectors de
384 valors amb norma 1 en uns 25 segons, i una taula Delta de 500 files
llegida de nou amb la versió 0. Una segona execució sobre la mateixa sortida
s'atura sense modificar la taula. L'execució sobre la mostra silver real i la
còpia a Databricks continuen pendents.
