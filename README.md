# SentiTurBCN - TEA3

Projecte MO6 - IOC - IAB - MAK Analytics

Anàlisi de sentiments de ressenyes d'allotjaments de Barcelona. El projecte
prepararà una base de dades comuna per avaluar models de sentiments, construir
indicadors i desenvolupar un quadre de comandament.

**Estat: originals auditats (T5) i mostra Silver revisada en local (T6).** He superat
la prova Delta amb tres registres artificials i he auditat els dos fitxers
d'Inside Airbnb. He exclòs 199.649 files amb identificadors de ressenya associats
a diversos allotjaments i he preparat una base local de 927.599 ressenyes amb
les metadades dels allotjaments. El paquet inclou la descàrrega, l'auditoria i
la preparació de la base, amb proves automatitzades sobre dades artificials.
He aplicat la [detecció d'idioma de T08](docs/deteccio_idioma.md) en l'ordre
del mostreig i he seleccionat 1.000 ressenyes en anglès amb llavor 42. He
emmascarat les dades personals detectades i he donat per bona la revisió
manual de 100 textos. El Parquet local compleix el contracte Silver.

La [preparació de textos de T09](docs/preparacio_textos.md) i el
[model de sentiments de T10](docs/sentiments.md) ja s'han executat sobre
la mostra Silver v1. L'Arnau ha verificat que totes dues sortides conserven
els mateixos 1.000 `review_id` de la mostra. T10 admet sortides Delta o
Parquet. L'avaluació del model amb etiquetes manuals correspon a T11.

T11 disposa de preparació d'una mostra per a anotació humana i càlcul de
mètriques contra les prediccions de T10. La primera avaluació de 200 ressenyes
obté F1 macro 0,4825; una revisió exploratòria del criteri d'anotació obté
0,5383 i recall negatiu 0,6667. El criteri de F1 encara no s'assoleix i es
conserven les dues avaluacions. Vegeu [els resultats de T11](docs/avaluacio_sentiments.md).

He superat la prova d'emmagatzematge de T7 a Databricks amb dades artificials:
volum, taules Delta bronze i silver, i exportació Parquet. He recuperat tres
registres per etapa i les sis comprovacions han retornat `true`.
També he carregat la mostra real revisada i he comprovat que les taules Delta
i el Parquet exportat contenen les mateixes 1.000 files. Queda pendent l'accés
de l'equip. Vegeu el [resultat de T7](docs/emmagatzematge.md#resultat-de-la-mostra-real).

## Abast de la primera fita

El primer objectiu és obtenir una mostra reproduïble i anonimitzada que permeti
a l'equip treballar sobre el mateix contracte de dades.

- Ressenyes d'allotjaments de Barcelona procedents d'Inside Airbnb.
- Mostra inicial de **1.000 ressenyes en anglès**, seleccionades amb **llavor 42**.
- Preparació i revisió de les dades originals en local.
- Prova de lectura i escriptura Delta a Databricks Free Edition, amb el seu entorn
  gestionat i registres artificials.
- Càrrega de la mostra anonimitzada, creació de les primeres taules `bronze` i
  `silver`, i exportació d'un Parquet per al treball local.

El castellà es planteja com a primera ampliació i el català com a prova pilot
posterior, subjectes a una decisió de l'equip. L'avaluació de sentiments, els
embeddings, els temes i el quadre de comandament es desenvoluparan sobre la base
comuna un cop estigui disponible.

El lliurament previst del TEA3 és el **3 de desembre de 2026** a les 23:55h.

## Font i preparació de les dades

S'utilitzaran els fitxers detallats `reviews.csv.gz` i `listings.csv.gz` de la
**mateixa captura d'Inside Airbnb Barcelona**, inicialment la del **17/09/2026**.
La font es pot consultar a [Inside Airbnb: Get the Data](https://insideairbnb.com/get-the-data/).

La preparació prevista seguirà aquests passos:

1. Registrar la procedència, la captura d'origen, les columnes,
   el volum, el període cobert, els duplicats, els valors absents i la relació
   entre ressenyes i allotjaments en una fitxa de qualitat.
2. Relacionar les ressenyes amb els allotjaments i conservar els camps necessaris
   per al contracte comú.
3. Excloure d'aquesta primera mostra els identificadors de ressenya associats a
   diversos allotjaments i comptabilitzar les exclusions. No s'assignarà una
   ubicació arbitrària a aquestes ressenyes.
4. Integrar la detecció d'idioma d'Arnau i conservar les ressenyes etiquetades
   com a anglès.
5. Seleccionar 1.000 ressenyes en anglès amb el mètode `sha256-v1` i llavor 42,
   retornant-les ordenades per identificador. Repetir el procés amb les mateixes
   candidates haurà de produir els mateixos identificadors encara que canviï
   l'ordre d'entrada.
6. Executar [el tractament de T6](src/sentiturbcn/anonymization.py) sobre la
   mostra per emmascarar correus, telèfons i noms detectats, i revisar manualment
   100 textos abans de pujar la mostra real a Databricks. Els identificadors
   del contracte silver es conserven i permeten relacionar la mostra amb l'origen.
7. Carregar la mostra anonimitzada en un volum de Databricks, generar les taules
   i exportar el Parquet. Documentar-ne la ubicació, la versió i la manera de llegir-lo.

Els fitxers originals i els textos reals es mantindran fora del repositori.
Tampoc no es versionaran mostres reals, models, credencials ni resultats
generats. `.gitignore` exclou els directoris locals de dades, models i resultats,
els formats de dades previstos i la configuració privada. La
[fitxa de qualitat](docs/fitxa_qualitat.md) servirà per documentar l'auditoria.

## Contracte mínim de la mostra silver

Aquest és el contracte de la primera mostra local, desada a
`data/interim/silver_sample.parquet`.

| Camp | Tipus Parquet | Contingut |
| --- | --- | --- |
| `review_id` | string | Identificador estable i únic de la ressenya dins de la mostra. |
| `listing_id` | string | Identificador de l'allotjament associat. |
| `review_date` | date32 | Data de la ressenya. |
| `text_clean` | string | Text preparat i anonimitzat. |
| `language` | string | Idioma detectat; anglès en aquesta primera mostra. |
| `district` | string, admet nuls | Districte, quan estigui disponible. |
| `neighbourhood` | string, admet nuls | Barri, quan estigui disponible. |
| `room_type` | string, admet nuls | Tipus d'allotjament, quan estigui disponible. |

Les metadades absents romandran buides i es comptabilitzaran a la fitxa de
qualitat. Els resultats posteriors es relacionaran mitjançant `review_id`.
He definit l'esquema i les comprovacions a
[storage.py](src/sentiturbcn/storage.py), amb registres artificials. La validació
de l'estructura encara no acredita l'anonimització dels textos reals.

## Com començar

Per obtenir una còpia local cal tenir Git i accés al repositori:

```bash
git clone https://github.com/mGarciaNieto/SentiTurBCN.git
cd SentiTurBCN
```

Si ja tinc el projecte obert a VSCode, continuo treballant des d'aquesta còpia.

### Entorn local

Cal Python **3.11 o superior**. Des de l'arrel del projecte, creo i activo un
entorn virtual i instal·lo el paquet amb les eines de desenvolupament:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

L'ordre d'activació anterior és per a macOS i Linux. A PowerShell, utilitzo
`.venv\Scripts\Activate.ps1`.

Les dependències es declaren a [pyproject.toml](pyproject.toml): pandas per a les
dades tabulars, PyArrow per a Parquet, pytest per a les proves i Ruff per a les
comprovacions de codi. Les versions s'expressen com a intervals; encara no hi ha
cap fitxer de bloqueig de dependències.

Per comprovar la instal·lació i el codi, amb l'entorn activat:

```bash
python -c "import sentiturbcn; print(sentiturbcn.__file__)"
python -m pip check
python -m ruff check .
python -m ruff format --check .
```

El mòdul [datasets.py](src/sentiturbcn/datasets.py) descarrega i audita els
originals en local. El mòdul [preparation.py](src/sentiturbcn/preparation.py)
prepara la base intermèdia, exclou identificadors conflictius i relaciona
les ressenyes amb els allotjaments. Les proves de [tests](tests/README.md)
utilitzen dades artificials i comproven la integritat, els recomptes i la unió.
La base conserva el text original. El tractament de T6 s'aplica a la mostra.
El mòdul [sampling.py](src/sentiturbcn/sampling.py) selecciona les ressenyes
etiquetades com a anglès i conserva tots els camps de les files triades.
El [registre de mostreig](docs/mostreig.md) recull el mètode i la validació
amb dades artificials.
El mòdul [storage.py](src/sentiturbcn/storage.py) valida el contracte silver
i permet escriure i llegir mostres Parquet locals. El
[registre de T7](docs/emmagatzematge.md) recull les comprovacions de la prova
artificial i de la mostra real.

### Entorn de Databricks

Utilitzo Databricks Free Edition amb una Git folder vinculada al repositori.
He comprovat la recuperació de canvis de `main` amb Pull. L'Arnau i en Kevin han
confirmat que poden accedir al [Parquet de Silver v1](docs/emmagatzematge.md#accés-al-parquet-de-silver-v1)
amb els seus comptes. El notebook
[00_prova_delta.py](notebooks/00_prova_delta.py) prepara la prova amb tres
registres artificials i genera un resum de versions, recomptes i resultats.

La primera prova ha escrit i recuperat tres registres artificials en format Delta,
amb Python 3.12.3 i Spark 4.2.0. També he llegit la mateixa taula des d'un altre
notebook amb Serverless i he obtingut un recompte de tres registres. El
[registre d'execució](docs/databricks.md#fitxa-dexecució) conté els recomptes,
les comprovacions i el resum JSON de la prova.

També he superat [01_prova_emmagatzematge.py](notebooks/01_prova_emmagatzematge.py)
amb Python 3.12.3, Spark 4.2.0 i PyArrow 21.0.0. El
[registre de T7](docs/emmagatzematge.md#resultat-de-la-prova) conté les ubicacions,
els recomptes i les sis comprovacions superades.

## Organització del repositori

L'estructura inicial és la següent:

```text
SentiTurBCN/
├── docs/              # Fitxa de qualitat, decisions i evidències sense dades personals
├── notebooks/         # Proves Delta i d'emmagatzematge amb dades artificials
├── src/
│   └── sentiturbcn/   # Paquet Python per a preparació i validació
├── tests/             # Proves amb dades artificials
├── .gitignore
├── LICENSE
├── pyproject.toml     # Metadades, dependències i eines de desenvolupament
└── README.md
```

La base intermèdia es conserva a `data/interim/reviews_base.parquet`, fora de Git.
Conté `review_id`, `listing_id`, `review_date`, `text`, `district`, `neighbourhood`
i `room_type`. El camp `text` encara conté el text original. He desat la mostra
silver revisada en un Parquet separat, fora de Git, i l'he carregat a Databricks.

## Equip i responsabilitats

| Integrant | Responsabilitat inicial |
| --- | --- |
| Manuel | Estructura del repositori, accés a Databricks, lectura de fonts, unió de dades, anonimització (T6), emmagatzematge i exportació. |
| Arnau | Detecció de l'anglès, preparació dels textos per a NLP i avaluació del model de sentiments. |
| Kevin | Indicadors i disseny del quadre de comandament sobre el contracte comú; després, embeddings i temes amb la mostra real. |

## Criteris de finalització de la primera fita

- [x] El repositori disposa d'estructura, dependències declarades i exclusions
  per a dades, models, credencials i resultats.
- [x] La Git folder permet recuperar els canvis del repositori a Databricks.
- [x] Databricks permet escriure i recuperar una taula Delta amb dades artificials.
- [x] El contracte silver i la lectura i escriptura Parquet estan validats en local
  amb dades artificials.
- [x] La prova de volum, bronze, silver i exportació Parquet està superada a Databricks
  amb dades artificials.
- [x] El mostreig de 1.000 ressenyes amb llavor 42 és reproduïble amb dades
  artificials, també quan canvia l'ordre d'entrada.
- [x] Repetir la selecció produeix els mateixos identificadors de mostra.
- [x] Els identificadors de la mostra són únics i els recomptes i les exclusions
  entre etapes quadren.
- [x] Les proves eliminen els correus i telèfons dels exemples artificials,
  i s'han revisat manualment 100 textos.
- [x] La mostra real revisada s'ha carregat a Databricks i compleix el contracte
  `silver`.
- [x] La ubicació i la versió de la mostra estan documentades, i l'Arnau i en Kevin
  poden llegir el Parquet seguint les instruccions del repositori.
- [x] Queden registrades les hores reals, les incidències i una evidència del
  primer funcionament.

  La incidència i l'evidència consten al
  [registre de la primera prova Delta](docs/databricks.md#incidència-de-la-primera-execució).
  Les hores dedicades es registren a l'apartat D de la TEA3.

## Llicència

El codi i la documentació d'aquest repositori es distribueixen sota la
[llicència MIT](LICENSE). Copyright (c) 2026 MAK Analytics.
Les dades d'origen conserven la seva pròpia llicència, indicada per Inside Airbnb.
