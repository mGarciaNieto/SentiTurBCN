# Mostreig reproduïble — T6

He implementat el mostreig a [sampling.py](../src/sentiturbcn/sampling.py) i
l'he validat amb dades artificials. La mida inicial és de 1.000 ressenyes i
la llavor és 42. La selecció sobre les dades reals continua pendent.

## Entrada i resultat

El selector de ressenyes rep una taula amb `review_id` i `language`.
Els identificadors han de ser cadenes de text no buides, sense espais als
extrems i úniques. Totes les files han d'estar etiquetades amb `language = en`.
La detecció d'idioma es farà abans de la selecció.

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
`sha256-v1`. Les 46 proves del projecte estan superades en local.

## Estat de la mostra real

Encara no he seleccionat ni desat cap mostra real amb aquest mètode.
La base local continua pendent de la detecció d'idioma d'Arnau. Després de
seleccionar les 1.000 ressenyes elegibles, quedaran l'anonimització i la
revisió manual abans de carregar-les a Databricks.
