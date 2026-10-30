# Fitxa de qualitat de les dades

Plantilla pendent d'emplenar durant l'auditoria local. Els recomptes s'han
d'obtenir dels fitxers examinats. Cal documentar resultats agregats, sense
incloure textos reals ni dades personals.

## Procedència

| Dada | Valor |
| --- | --- |
| Font | Inside Airbnb Barcelona |
| Captura prevista | 17/09/2026; pendent de confirmar als fitxers |
| Data de descàrrega | Pendent |
| URL de cada fitxer | Pendent |
| Fitxers | `reviews.csv.gz` i `listings.csv.gz` de la mateixa captura |
| Empremta SHA-256 de cada fitxer | Pendent |
| Versió del codi utilitzada | Pendent |
| Versions de Python, pandas i PyArrow | Pendent |

## Auditoria dels originals

- Columnes i tipus de dades de cada fitxer: pendent.
- Nombre de files i identificadors únics de cada fitxer: pendent.
- Període de les ressenyes: pendent.
- Duplicats exactes i identificadors repetits: pendent.
- Ressenyes associades a més d'un allotjament: pendent.
- Valors absents per camp: pendent.
- Ressenyes sense allotjament corresponent: pendent.
- Correspondència dels camps de districte i barri amb el contracte: pendent.

## Traçabilitat de la mostra

| Etapa | Files d'entrada | Files excloses | Files de sortida | Motiu de les exclusions |
| --- | --- | --- | --- | --- |
| Unió de ressenyes i allotjaments | Pendent | Pendent | Pendent | Pendent |
| Resolució de duplicats i exclusió de ressenyes amb diversos allotjaments | Pendent | Pendent | Pendent | Pendent |
| Detecció i selecció de l'anglès | Pendent | Pendent | Pendent | Pendent |
| Selecció amb ordre estable i llavor 42 | Pendent | Pendent | Pendent | Pendent |
| Anonimització i validació final | Pendent | Pendent | Pendent | Pendent |

Cal concretar l'ordre definitiu de les etapes durant la implementació i
comprovar que els recomptes quadren. Documentar la versió i la configuració del
detector d'idioma, el criteri d'ordenació i la selecció de les 1.000 ressenyes.

## Validació i lliurament

- Unicitat de `review_id` i coincidència dels identificadors en repetir la mostra: pendent.
- Correus i telèfons eliminats en exemples artificials: pendent.
- Revisió manual de 100 textos i incidències detectades: pendent.
- Metadades absents de la mostra final, per camp: pendent.
- Versió de la mostra i ubicació del volum, les taules i el Parquet: pendent.
- Evidència que l'Arnau i en Kevin poden llegir el Parquet: pendent.

Les rutes documentades han de permetre localitzar la mostra compartida sense
incloure credencials ni rutes personals innecessàries.
