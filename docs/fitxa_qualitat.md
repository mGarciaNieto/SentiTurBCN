# Fitxa de qualitat de les dades

He descarregat i auditat els dos originals de Barcelona per a la tasca SE1-T5.
He comprovat la integritat gzip, l'estructura CSV, els identificadors, les
absències i la relació entre els fitxers. Els originals es conserven intactes
a `data/raw`, fora de Git. També he preparat la base local de T6 amb els
identificadors conflictius exclosos. Aquest registre només conté resultats agregats.

**Estat: originals auditats i mostra Silver revisada en local.**

## Procedència

| Dada | Valor |
| --- | --- |
| Font | [Inside Airbnb Barcelona](https://insideairbnb.com/get-the-data/) |
| Captura d'origen | 17/09/2026, comuna als dos enllaços de descàrrega |
| Fitxers | `reviews.csv.gz` i `listings.csv.gz` de la mateixa captura |
| Codi | [datasets.py](../src/sentiturbcn/datasets.py) |
| Auditoria | Python 3.14.5, amb la biblioteca estàndard |
| Comprovació independent dels recomptes | pandas 3.1.0 |

Enllaços dels originals:

- [reviews.csv.gz](https://data.insideairbnb.com/spain/catalonia/barcelona/2026-09-17/data/reviews.csv.gz)
- [listings.csv.gz](https://data.insideairbnb.com/spain/catalonia/barcelona/2026-09-17/data/listings.csv.gz)

Empremtes SHA-256 dels fitxers comprimits:

```text
reviews.csv.gz
c5902be3abbff48d10aed36cad30d3781116fd2902054749407c1d8fd2ab9201

listings.csv.gz
226f5e6af36cc82286765cda452cbe9abd6fbd70415aaf2b23a07805f6fbf23e
```

## Auditoria dels originals

| Comprovació | Ressenyes | Allotjaments |
| --- | ---: | ---: |
| Mida comprimida, bytes | 148.445.173 | 8.243.604 |
| Columnes | 6 | 90 |
| Files | 1.127.248 | 15.236 |
| Identificadors diferents | 980.996 | 15.236 |
| Identificadors que apareixen més d'una vegada | 53.397 | 0 |
| Files addicionals per identificadors repetits | 146.252 | 0 |
| Files duplicades segons la signatura de tots els camps | 0 | 0 |
| Files amb identificador buit o invàlid | 0 | 0 |

Les signatures de files són SHA-256 calculats sobre tots els camps originals.
He llegit els valors del CSV com a text i he comprovat que els identificadors
siguin enters positius, sense convertir-los a nombres decimals.

Les columnes de les ressenyes són `listing_id`, `id`, `date`, `reviewer_id`,
`reviewer_name` i `comments`. He trobat zero valors buits en aquests camps,
zero `listing_id` invàlids i zero dates de ressenya invàlides.

En els allotjaments, els camps necessaris per al contracte estan disponibles:

| Camp d'origen | Camp de la mostra silver | Valors buits |
| --- | --- | ---: |
| `neighbourhood_group_cleansed` | `district` | 0 |
| `neighbourhood_cleansed` | `neighbourhood` | 0 |
| `room_type` | `room_type` | 0 |

He observat 10 districtes, 68 barris i 4 tipus d'allotjament. El camp original
`neighbourhood` és buit en les 15.236 files; per al barri utilitzaré
`neighbourhood_cleansed`. Les absències de totes les columnes es comptabilitzen
en el resum de l'auditoria.

## Relació entre ressenyes i allotjaments

- Ressenyes sense allotjament corresponent: **0**.
- Allotjaments sense ressenyes al fitxer: **3.301**.
- Identificadors de ressenya associats a més d'un allotjament: **53.397**.
- Files afectades per aquests identificadors: **199.649**.

He contrastat amb pandas els recomptes de files, identificadors, conflictes i
ressenyes sense allotjament, i coincideixen amb els de l'auditoria.

He exclòs de la base totes les files dels identificadors associats a diversos
allotjaments. Després de relacionar les ressenyes amb les metadades, he obtingut
**927.599 ressenyes** amb identificadors únics. Els originals es mantenen intactes.

## Base intermèdia local

He generat `data/interim/reviews_base.parquet` amb
[preparation.py](../src/sentiturbcn/preparation.py). El fitxer està exclòs de Git
i conserva el text original, pendent d'anonimitzar. He eliminat de la base les
columnes d'identificació i nom dels autors i dels amfitrions.

| Camp | Tipus Parquet | Contingut |
| --- | --- | --- |
| `review_id` | string | Identificador de ressenya, sense conversió a decimal |
| `listing_id` | string | Identificador de l'allotjament |
| `review_date` | date32 | Data original de la ressenya |
| `text` | large_string | Text original, sense canvis de contingut |
| `district` | string | Districte de l'allotjament |
| `neighbourhood` | string | Barri de l'allotjament |
| `room_type` | string | Tipus d'allotjament |

He comprovat la lectura del Parquet, el conjunt exacte d'identificadors esperats,
la unicitat de `review_id`, l'esquema i la coincidència de les metadades amb el
fitxer d'allotjaments. Les empremtes dels dos originals es mantenen iguals.
He trobat zero valors absents en `district`, `neighbourhood` i `room_type`.

La base encara no incorpora `language` ni `text_clean`. He implementat el
[tractament de T6](../src/sentiturbcn/anonymization.py) sobre la sortida etiquetada
de T8. Emmascara correus, telèfons en format espanyol o internacional i noms
detectats pel model anglès de spaCy. He desat la mostra real revisada a
`data/interim/silver_sample.parquet`, fora de Git. La càrrega a Databricks
està documentada al [registre de T7](emmagatzematge.md#resultat-de-la-mostra-real).

## Traçabilitat de la mostra

| Etapa | Files d'entrada | Files excloses | Files de sortida | Motiu de les exclusions |
| --- | --- | --- | --- | --- |
| Validació dels identificadors | 1.127.248 | 0 | 1.127.248 | Cap identificador buit o invàlid |
| Exclusió de ressenyes amb diversos allotjaments | 1.127.248 | 199.649 | 927.599 | Identificadors associats a més d'un allotjament |
| Unió de ressenyes i allotjaments | 927.599 | 0 | 927.599 | Cap ressenya sense allotjament |
| Validació de dates, textos i duplicats sobre els camps conservats | 927.599 | 0 | 927.599 | Cap data invàlida, text buit o duplicat addicional |
| Detecció i selecció de l'anglès en ordre de mostreig | 1.792 | 744 | 1.048 | Etiqueta diferent de `en` |
| Selecció amb ordre estable i llavor 42 | 1.048 | 48 | 1.000 | Prioritat posterior al tall de la mostra |
| Emmascarament i validació Silver | 1.000 | 0 | 1.000 | Cap fila descartada |

He avaluat les primeres 1.792 files segons `sha256-v1` amb `langdetect` 1.0.9
i llavor 42. He conservat les primeres 1.000 etiquetades com a anglès i les he
ordenat per identificador. Els recomptes per idioma corresponen només a les
files avaluades del [mostreig](mostreig.md).

## Validació i lliurament

- He comprovat que els 1.000 `review_id` són únics i que es repeteixen quan
  inverteixo l'ordre dels identificadors d'entrada.
- Correus, telèfons i noms detectats emmascarats en exemples artificials: comprovat.
- He substituït 405 mencions detectades com a persona amb `en_core_web_sm` 3.8.0.
  Les comprovacions automàtiques no han detectat correus ni telèfons residuals.
- He donat per bona la revisió manual de la selecció de 100 textos amb llavor 43.
- He comprovat que les metadades coincideixen amb les de la base i que no hi ha
  valors absents a `district`, `neighbourhood` ni `room_type`.
- He comprovat que T09 pot llegir la mostra local.
- Mostra `v1`, amb el volum, les taules i el Parquet exportat verificats a T7.
- Evidència que l'Arnau i en Kevin poden llegir el Parquet: pendent.

La mostra és a Databricks. Queda pendent comprovar la lectura amb els comptes
de l'Arnau i en Kevin.
