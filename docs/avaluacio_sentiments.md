# T11: avaluació del model de sentiments

Responsable: Arnau. L'entrada són les prediccions de T10 sobre Silver v1
i etiquetes manuals independents. T08 identifica l'idioma i T09 prepara el
text. La integració de T10 està comprovada amb els mateixos 1.000 `review_id`
de Silver v1; això acredita la correspondència de files, però la precisió
requereix comparació amb anotacions humanes.

## Mostra i anotació

El comandament `prepare` selecciona inicialment 200 ressenyes de les 1.000,
amb `sha256-v1` i llavor 42. La mida es pot canviar amb `--sample-size`.
La selecció no utilitza les prediccions. Conserva `review_id`, `language`
i `text_clean`, i afegeix `manual_sentiment` buit. Les etiquetes del model
i les seves probabilitats no es mostren durant l'anotació.

```powershell
python -m sentiturbcn.evaluation prepare --input data/silver/silver_v1_nlp.parquet --output data/evaluation/t11_labels.csv --sample-size 200
```

Cal llegir cada text i omplir únicament `manual_sentiment` amb una etiqueta:

- `positive`: valoració global favorable de l'estada.
- `negative`: valoració global desfavorable o queixa predominant.
- `neutral`: informació descriptiva sense valoració clara o valoració equilibrada.

Els casos ambigus s'han de discutir abans de tancar les etiquetes. Cal evitar
consultar les prediccions mentre s'etiqueta. Es conserven el text, l'idioma
i els identificadors sense modificar-los. Si s'utilitza un full de càlcul,
cal importar `review_id` com a text per conservar els identificadors llargs.
Els fitxers de treball es conserven a `data/`, fora de Git. La còpia revisada
de les etiquetes s'ha versionat a `docs/evaluation/t11_labels_revised.csv`.

### Eina temporal d'anotació

Per a l'anotació s'ha utilitzat una interfície HTML local i temporal a
data/evaluation/, amb una ressenya i tres botons, sense mostrar les prediccions.
La plantilla i les pàgines generades es conserven fora del paquet i de Git.
El resultat exportat de la revisió és
`docs/evaluation/t11_labels_revised.csv`.

Una ressenya breu o poc entusiasta pot ser positiva si expressa aprovació.
En textos mixtos cal valorar el balanç global: una crítica puntual no implica
neutralitat. Es reserva `neutral` per a informació descriptiva o un balanç
realment equilibrat sense conclusió predominant. Aquest criteri s'ha de mantenir
entre anotadors.

## Càlcul

Amb les anotacions completes, s'executa:

```powershell
python -m sentiturbcn.evaluation evaluate --labels data/evaluation/t11_labels_completed.csv --predictions data/gold/sentiment_silver_v1 --output data/evaluation/t11_report.json --model-revision f2f1202b1bdeb07342385c3f807f9c07cd8f5cf8
```

També es pot executar al contenidor, després de reconstruir la imatge:

```powershell
docker compose --profile nlp build nlp
docker compose run --rm nlp python -m sentiturbcn.evaluation prepare --input data/silver/silver_v1_nlp.parquet --output data/evaluation/t11_labels.csv --sample-size 200
```

El subcomandament `evaluate` també funciona amb aquest prefix Docker.
Accepta prediccions Delta o Parquet i exigeix la revisió utilitzada a T10.
Relaciona les files per `review_id`; una mostra anotada pot ser un subconjunt
de les prediccions. Rebutja identificadors duplicats, etiquetes buides o
invàlides, i anotacions sense predicció. No descarta files anotades silenciosament.
Conserva els fitxers de sortida existents.

## Informe i criteris

El JSON inclou exactitud, precisió/recall/F1 i suport per classe, F1 macro,
recall negatiu i matriu de confusió. L'ordre de les classes és `negative`,
`neutral`, `positive`; les files de la matriu són les etiquetes manuals i les
columnes són les prediccions. També mostra les mètriques per idioma i les
prediccions excloses perquè no disposen d'anotació en aquesta mostra.
El resum no inclou textos ni identificadors de ressenya.

Els criteris són F1 macro >= 0,65, recall negatiu >= 0,60 i diferència absoluta
entre el F1 macro de cada idioma i el global <= 0,10. El macro F1 utilitza les
tres classes fixades i `zero_division=0`. Si una classe no té exemples manuals,
l'informe ho indica i el criteri macro queda sense avaluar (`null`). Si no hi
ha negatius manuals, el criteri de recall també queda sense avaluar.

La comparació multilingüe només s'avalua amb més d'un idioma i les tres classes
representades en cada idioma. Amb la mostra anglesa inicial queda pendent.
Els suports s'han de revisar: una mostra amb pocs negatius o neutres proporciona
una estimació poc estable. El mostreig inicial és uniforme; no s'equilibra
segons les prediccions ni s'utilitzen aquestes prediccions com a etiquetes reals.

## Validació

Les proves artificials comproven mètriques calculades a mà, correspondència
per identificador, ordre de la matriu, resultats per idioma, classes absents,
mostreig reproduïble, anotacions incompletes i execució dels dos subcomandaments.

```powershell
python -m pytest tests/test_evaluation.py
python -m ruff check .
python -m ruff format --check .
```

## Resultat de la primera avaluació humana

El 30/11/2026 s'ha avaluat la mostra completa de 200 ressenyes de Silver v1,
anotada manualment per Arnau sense mostrar les prediccions a la interfície.
S'ha comprovat que els 200 identificadors són únics, corresponen a la mostra
preparada i conserven els textos i l'idioma originals. Les anotacions contenen
5 negatives, 34 neutres i 161 positives. Les 800 prediccions sense anotació
queden fora d'aquesta avaluació.

| Mètrica | Resultat | Criteri |
| --- | --- | --- |
| Exactitud | 0,8000 (160/200) | Informativa |
| F1 macro | 0,4825 | >= 0,65: no assolit |
| Recall negatiu | 0,8000 (4/5) | >= 0,60: assolit en aquesta mostra |
| Diferència de F1 per idioma | Pendent | Només hi ha anglès |

Matriu de confusió, amb l'etiqueta manual a les files i la predicció a les columnes:

| Manual / predicció | Negative | Neutral | Positive |
| --- | --- | --- | --- |
| Negative | 4 | 0 | 1 |
| Neutral | 3 | 1 | 30 |
| Positive | 4 | 2 | 155 |

La principal discrepància és la classe neutra: el model reconeix 1 de les
34 ressenyes anotades com a neutres i en classifica 30 com a positives. El
recall negatiu es basa només en cinc exemples i té una estabilitat limitada.
La mostra està dominada per positives; el 80% d'exactitud no substitueix el
criteri de F1 macro.

Model: `cardiffnlp/twitter-xlm-roberta-base-sentiment`.
Revisió: `f2f1202b1bdeb07342385c3f807f9c07cd8f5cf8`.
scikit-learn: 1.9.1. L'informe complet és a `data/evaluation/t11_report.json`;
les etiquetes són a `data/evaluation/t11_labels_completed.csv`, fora de Git.
SHA-256 del CSV anotat:
`bb6eb08e2ee7167a01a588a0a7c7a16b6b7182604c3c56d9609970d882691243`.

L'avaluació inicial està executada; el model encara no supera tots els criteris.
Cal revisar amb l'equip les discrepàncies i el criteri d'anotació de les neutres,
documentant qualsevol revisió. La comparació multilingüe continua pendent.

## Revisió del criteri de neutralitat

L'01/12/2026 s'ha registrat una segona versió de les mateixes 200 anotacions,
després d'aclarir el criteri de neutralitat. S'han conservat els identificadors,
els textos i la llengua. Han canviat 26 etiquetes: 25 de neutra a positiva i
una de neutra a negativa. La distribució revisada és de 186 positives,
8 neutres i 6 negatives.

La revisió s'ha fet després de conèixer les mètriques inicials i consultar
exemples d'interpretació de casos ambigus. És una revisió exploratòria de
l'anotació, no una nova prova independent. Es conserven les dues versions
de les etiquetes i els informes; els pesos, la revisió del model i les
prediccions de T10 són els mateixos.

| Mètrica | Primera anotació | Anotació revisada | Criteri sobre la revisada |
| --- | --- | --- | --- |
| Exactitud | 0,8000 | 0,9200 (184/200) | Informativa |
| F1 macro | 0,4825 | 0,5383 | >= 0,65: no assolit |
| Recall negatiu | 0,8000 | 0,6667 (4/6) | >= 0,60: assolit en aquesta mostra |

Matriu de confusió de la revisió, amb les mateixes files i columnes:

| Manual / predicció | Negative | Neutral | Positive |
| --- | --- | --- | --- |
| Negative | 4 | 0 | 2 |
| Neutral | 2 | 1 | 5 |
| Positive | 5 | 2 | 179 |

El F1 per classe és 0,4706 per a negatives, 0,1818 per a neutres i 0,9624 per
a positives. La distribució desequilibrada limita especialment l'estimació
de les dues primeres classes. Predir sempre positiva obtindria una exactitud
de 0,93 en aquesta anotació; el 0,92 d'exactitud del model s'ha d'interpretar
juntament amb el F1 macro i els resultats per classe.

Les anotacions revisades estan versionades a `docs/evaluation/t11_labels_revised.csv`.
L'informe local és a `data/evaluation/t11_report_revised.json`, fora de Git.
SHA-256 del CSV revisat:
`f167b377ab2a10252e5c8e1958dd16bc1daede74d75ef665a747a4c24f5e98a6`.

Per reproduir aquesta segona avaluació, cal conservar la primera sortida
i generar-ne una de nova:

```powershell
python -m sentiturbcn.evaluation evaluate --labels docs/evaluation/t11_labels_revised.csv --predictions data/gold/sentiment_silver_v1 --output data/evaluation/t11_report_revised.json --model-revision f2f1202b1bdeb07342385c3f807f9c07cd8f5cf8
```

## Estat i treball pendent

La implementació de T11 i les dues execucions de l'avaluació estan preparades
per a revisió. El model encara no compleix el F1 macro mínim. El recall
negatiu supera el llindar en aquesta mostra, amb només sis exemples negatius.
La comparació entre idiomes queda sense avaluar perquè només hi ha anglès.

El pas següent és una revisió a cegues dels casos ambigus per un segon
anotador, amb el criteri acordat. Qualsevol canvi d'etiquetes s'ha de
versionar i justificar per la interpretació del text. Una comprovació
independent de millores posteriors requereix una mostra nova sense utilitzar
les prediccions com a referència d'anotació.

Referència: [mètriques de classificació de scikit-learn](https://scikit-learn.org/stable/modules/model_evaluation.html#classification-metrics).
