# T10: model de sentiments

El mòdul `sentiturbcn.sentiment` aplica el model preentrenat
`cardiffnlp/twitter-xlm-roberta-base-sentiment` als textos preparats a T09.
Responsable: Arnau. La mostra real depèn de T06 (anonimització i revisió de
privacitat), T08 (idioma) i T09 (preparació).

## Entrada i resultat

L'entrada és una taula Delta local o un fitxer Parquet amb `review_id` i
`text_clean`. Accepta altres columnes d'entrada, però només llegeix aquestes
dues. Cal utilitzar textos anonimitzats. Els identificadors han de ser únics,
no buits i sense espais als extrems; els textos han de ser no buits ni nuls.

| Camp de sortida | Contingut |
| --- | --- |
| `review_id` | Identificador de la ressenya per unir els resultats a T16. |
| `sentiment` | `negative`, `neutral` o `positive`. |
| `sentiment_score` | Probabilitat assignada a la classe escollida. |
| `probability_negative` | Probabilitat de la classe negativa. |
| `probability_neutral` | Probabilitat de la classe neutra. |
| `probability_positive` | Probabilitat de la classe positiva. |
| `sentiment_model` | Nom del model utilitzat. |

Les tres probabilitats han de sumar 1. L'etiqueta correspon a la probabilitat
màxima. Es conserven l'ordre i els identificadors, sense copiar els textos
a la sortida. Les probabilitats expressen la predicció del model; la seva
precisió sobre ressenyes d'allotjaments s'avaluarà a T11.

La preparació específica del model segueix la seva fitxa: substitueix les
mencions d'usuari per `@user` i els enllaços per `http` en l'entrada del
tokenitzador. El Parquet d'origen es conserva. S'utilitzen padding per lot
i truncament a 512 tokens, inclosos els especials. Les ressenyes més llargues
es classifiquen a partir del principi del text; aquesta limitació s'ha de
tenir en compte a T11. El lot per defecte és de 8 ressenyes, amb CPU.

## Execució al servei NLP

```bash
docker compose --profile nlp build nlp
docker compose --profile nlp run --rm nlp python -m sentiturbcn.sentiment --input data/silver/silver_nlp.parquet --output data/gold/sentiment
```

Les rutes són arguments obligatoris. El resultat per defecte és Delta,
amb una única versió després de completar totes les prediccions. La lectura
es fa per blocs i la inferència per lots. Els resultats s'escriuen primer en
un Parquet temporal per publicar només una execució completa.

Per generar un Parquet de treball local:

```bash
docker compose --profile nlp run --rm nlp python -m sentiturbcn.sentiment --input data/silver/silver_nlp.parquet --output data/gold/sentiment.parquet --output-format parquet --batch-size 8
```

El model es descarrega en la primera execució i queda a la memòria cau del
volum `nlp-models`. Les prediccions s'executen localment al contenidor. Els
directoris de dades, resultats i models queden fora de Git. El comandament
rebutja les sortides existents i mostra un resum amb recomptes per classe,
model, límit de tokens i versions de les biblioteques.
També registra la revisió resolta del model. Per repetir una execució amb els
mateixos pesos, cal passar aquest hash amb `--revision <hash>`.

## Validació

Les proves artificials utilitzen un predictor simulat per comprovar les tres
classes, el mapatge de les etiquetes, les probabilitats, la preparació del
tokenitzador, els identificadors, els lots, Parquet, Delta i el comandament.
També comproven que un error no publiqui resultats parcials i que les
execucions repetides conservin les sortides existents.

```bash
python -m pytest tests/test_sentiment.py
python -m ruff check .
python -m ruff format --check .
```

La validació quantitativa amb etiquetes manuals correspon a T11.

S'han superat 220 proves en Windows i al contenidor Linux, amb les
comprovacions de Ruff. La prova del model real al servei NLP ha processat
quatre textos artificials (un d'ells superior al límit de tokens) en uns
28 segons, amb lot de 2 i CPU. Ha retornat dos positius, un negatiu i un
neutre, i s'ha recuperat la taula Delta amb quatre files i versió 0.
S'han comprovat els identificadors, les tres classes i la suma de probabilitats.

Versions de la prova: Transformers 4.57.6, PyTorch 2.15.0+cpu i deltalake 1.7.0.
Revisió del model: `f2f1202b1bdeb07342385c3f807f9c07cd8f5cf8`.
El tokenitzador necessita SentencePiece i Protobuf; el rang de Protobuf
declarat al grup NLP cobreix la versió requerida pel vocabulari de SentencePiece.
L'execució sobre la mostra real validada i les mètriques de T11 estan pendents.

Referència: [fitxa oficial del model](https://huggingface.co/cardiffnlp/twitter-xlm-roberta-base-sentiment).
