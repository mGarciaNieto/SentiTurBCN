# Mostreig reproduïble — T6

He implementat el mostreig a [sampling.py](../src/sentiturbcn/sampling.py) i
l'he aplicat a les dades reals després de validar-lo amb dades artificials.
He seleccionat 1.000 ressenyes amb llavor 42.

## Entrada i resultat

El selector de ressenyes rep una taula amb `review_id` i `language`.
Els identificadors han de ser cadenes de text no buides, sense espais als
extrems i úniques. Totes les files han d'estar etiquetades amb `language = en`.
Aplico la detecció d'idioma abans d'admetre una ressenya a la mostra.

He separat la selecció dels identificadors de la preparació dels textos.
El resultat conserva tots els camps i valors de les files seleccionades,
inclòs el text original si l'entrada és la base local. També admet una entrada
amb el contracte silver. Això permet integrar la selecció abans o després de
l'anonimització sense canviar el criteri de mostreig.

La funció rebutja una entrada amb menys de 1.000 candidates per a la mida
inicial. Els identificadors repetits i les etiquetes d'idioma absents o
diferents de l'anglès també impedeixen la selecció.

## Criteri de selecció

He fixat la versió del mètode com a `sha256-v1`:

1. Calculo SHA-256 sobre la representació JSON compacta
   `["sha256-v1", llavor, review_id]`, codificada en UTF-8.
2. Selecciono els 1.000 identificadors amb el hash més petit. En cas d'empat
   de hash, utilitzo l'identificador com a segon criteri.
3. Retorno les files ordenades per `review_id` com a text.

La posició de les files al fitxer no intervé en el càlcul. La selecció és la
mateixa mentre es mantinguin el conjunt d'identificadors elegibles, la llavor
i la versió del mètode. Un canvi en el conjunt de candidates pot modificar
la mostra encara que es mantingui la llavor.

## Validació amb dades artificials

| Comprovació | Resultat |
| --- | --- |
| Files candidates | 1.200 |
| Mida seleccionada amb llavor 42 | 1.000 |
| Unicitat dels identificadors seleccionats | Superada |
| Repetició de la selecció | Mateixes files i mateix ordre de sortida |
| Entrada invertida o desplaçada | Mateixes files i mateix ordre de sortida |
| Camps i valors conservats | Coincideixen amb les files originals |
| Canvi de llavor de 42 a 43 | Selecció diferent per al conjunt de prova |
| Entrada insuficient o amb identificadors repetits | Rebutjada |
| Idioma absent, buit o diferent d'anglès | Rebutjat |

Les setze proves de [test_sampling.py](../tests/test_sampling.py) inclouen
un cas de referència per detectar canvis involuntaris en la selecció de
`sha256-v1`.

## Estat de la mostra real

He ordenat els 927.599 identificadors de la base local per prioritat amb
`sha256-v1` i llavor 42. Amb T8 (`langdetect` 1.0.9 i llavor 42), he etiquetat
les primeres 1.792 files i n'he obtingut 1.048 en anglès. He seleccionat les
primeres 1.000 en anglès i les he ordenat per `review_id` al fitxer de sortida.
Les files restants tenen menys prioritat, així que etiquetar tota la base
donaria la mateixa mostra. Només he comptat els idiomes de les files
etiquetades.

He donat per bona la revisió local de 100 textos de la mostra tractada,
seleccionats amb llavor 43. Conservo el Parquet revisat en local a
`data/interim/silver_sample.parquet`. He comprovat la càrrega a Databricks
al [registre de T7](emmagatzematge.md#resultat-de-la-mostra-real).
