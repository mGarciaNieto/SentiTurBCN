# SentiTurBCN - TEA3

Projecte MO6 - IOC - IAB - MAK Analytics

Anàlisi de sentiments de ressenyes d'allotjaments de Barcelona. El projecte
prepararà una base de dades comuna per avaluar models de sentiments, construir
indicadors i desenvolupar un quadre de comandament.

**Estat: estructura inicial preparada.** El repositori disposa d'un paquet Python
instal·lable, dependències declarades, exclusions de Git i directoris per a
documentació, notebooks i proves. La prova Delta amb dades artificials està
preparada, pendent de validació a Databricks. La preparació de dades reals i la suite
de proves de pytest encara estan pendents.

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

1. Registrar la procedència, les dates de captura i descàrrega, les columnes,
   el volum, el període cobert, els duplicats, els valors absents i la relació
   entre ressenyes i allotjaments en una fitxa de qualitat.
2. Relacionar les ressenyes amb els allotjaments i conservar els camps necessaris
   per al contracte comú.
3. Excloure d'aquesta primera mostra els identificadors de ressenya associats a
   diversos allotjaments i comptabilitzar les exclusions. No s'assignarà una
   ubicació arbitrària a aquestes ressenyes.
4. Integrar la detecció d'idioma i l'anonimització de l'Arnau abans de pujar
   textos reals a Databricks.
5. Seleccionar 1.000 ressenyes en anglès sobre dades ordenades de manera estable,
   utilitzant la llavor 42. Repetir el procés haurà de produir els mateixos
   identificadors.
6. Comprovar l'eliminació de correus i telèfons amb exemples artificials i
   revisar manualment 100 textos per detectar altres dades personals.
7. Carregar la mostra anonimitzada en un volum de Databricks, generar les taules
   i exportar el Parquet. Documentar-ne la ubicació, la versió i la manera de llegir-lo.

Els fitxers originals i els textos reals es mantindran fora del repositori.
Tampoc no es versionaran mostres reals, models, credencials ni resultats
generats. `.gitignore` exclou els directoris locals de dades, models i resultats,
els formats de dades previstos i la configuració privada. La
[fitxa de qualitat](docs/fitxa_qualitat.md) servirà per documentar l'auditoria.

## Contracte mínim de la mostra silver

Aquest és el contracte acordat per a la primera mostra; la seva generació encara
està pendent.

| Camp | Contingut |
| --- | --- |
| `review_id` | Identificador estable i únic de la ressenya dins de la mostra. |
| `listing_id` | Identificador de l'allotjament associat. |
| `review_date` | Data de la ressenya. |
| `text_clean` | Text preparat i anonimitzat. |
| `language` | Idioma detectat; anglès en aquesta primera mostra. |
| `district` | Districte, quan estigui disponible. |
| `neighbourhood` | Barri, quan estigui disponible. |
| `room_type` | Tipus d'allotjament, quan estigui disponible. |

Les metadades absents romandran buides i es comptabilitzaran a la fitxa de
qualitat. Els resultats posteriors es relacionaran mitjançant `review_id`.
Els tipus de dades i el format dels valors absents es concretaran en
implementar i validar la mostra.

## Com començar

Per obtenir una còpia local cal tenir Git i accés al repositori:

```bash
git clone https://github.com/mGarciaNieto/SentiTurBCN.git
cd SentiTurBCN
```

Si ja tens el projecte obert a VSCode, pots treballar des d'aquesta còpia.

### Entorn local

Cal Python **3.11 o superior**. Des de l'arrel del projecte, crea i activa un
entorn virtual i instal·la el paquet amb les eines de desenvolupament:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

L'ordre d'activació anterior és per a macOS i Linux. A PowerShell, utilitza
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

Les proves s'afegiran amb les primeres funcions, segons els criteris de
[tests/README.md](tests/README.md). Encara no hi ha cap procés de preparació
de dades executable.

### Entorn de Databricks

Per a la part de Databricks es preveu utilitzar Free Edition i connectar aquest
repositori mitjançant una Git folder. Cada integrant utilitzarà els seus propis
comptes i credencials, sense compartir contrasenyes ni tokens. Queda pendent
verificar l'accés dels tres integrants i documentar els passos comprovats.
La [guia de Databricks](docs/databricks.md) recull els passos de connexió i els
estats de les comprovacions. El notebook
[00_prova_delta.py](notebooks/00_prova_delta.py) prepara la prova amb tres
registres artificials i genera un resum de versions, recomptes i resultats.
Les referències oficials de partida són la
[configuració de Git folders](https://docs.databricks.com/aws/en/repos/repos-setup)
i el [tutorial de càrrega i transformació de dades](https://docs.databricks.com/aws/en/getting-started/dataframes).

La primera prova utilitzarà registres artificials i registrarà les versions
de Python i Spark, els recomptes i una evidència d'escriptura i lectura Delta.
Per a aquesta fita s'utilitzarà l'entorn gestionat disponible a Databricks.

## Organització del repositori

L'estructura inicial és la següent:

```text
SentiTurBCN/
├── docs/              # Fitxa de qualitat, decisions i evidències sense dades personals
├── notebooks/         # Prova Delta artificial, pendent d'execució a Databricks
├── src/
│   └── sentiturbcn/   # Paquet Python per a preparació i validació
├── tests/             # Criteris per a les futures proves amb exemples artificials
├── .gitignore
├── LICENSE
├── pyproject.toml     # Metadades, dependències i eines de desenvolupament
└── README.md
```

El paquet encara és un esquelet. Les instruccions per llegir el Parquet
s'afegiran quan s'hagi generat la primera mostra.

## Equip i responsabilitats

| Integrant | Responsabilitat inicial |
| --- | --- |
| Manuel | Estructura del repositori, accés a Databricks, lectura de fonts, unió de dades, emmagatzematge i exportació. |
| Arnau | Detecció de l'anglès, anonimització i avaluació del model de sentiments. |
| Kevin | Indicadors i disseny del quadre de comandament sobre el contracte comú; després, embeddings i temes amb la mostra real. |

## Criteris de finalització de la primera fita

- [x] El repositori disposa d'estructura, dependències declarades i exclusions
  per a dades, models, credencials i resultats.
- [ ] La Git folder permet recuperar els canvis del repositori a Databricks.
- [ ] Databricks permet escriure i recuperar una taula Delta amb dades artificials.
- [ ] Repetir la preparació produeix els mateixos identificadors de mostra.
- [ ] Els identificadors de la mostra són únics i els recomptes i les exclusions
  entre etapes quadren.
- [ ] Les proves eliminen els correus i telèfons dels exemples artificials,
  i s'han revisat manualment 100 textos.
- [ ] La mostra real carregada a Databricks està anonimitzada i compleix el contracte
  `silver`.
- [ ] La ubicació i la versió de la mostra estan documentades, i l'Arnau i en Kevin
  poden llegir el Parquet seguint les instruccions del repositori.
- [ ] Queden registrades les hores reals, les incidències i una evidència del
  primer funcionament.

## Llicència

El codi i la documentació d'aquest repositori es distribueixen sota la
[llicència MIT](LICENSE). Copyright (c) 2026 MAK Analytics.
Les dades d'origen conserven la seva pròpia llicència, indicada per Inside Airbnb.
