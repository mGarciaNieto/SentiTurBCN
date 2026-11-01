# Notebooks

Aquest directori conté els notebooks del flux de Databricks.

| Notebook | Objectiu | Estat |
| --- | --- | --- |
| [00_prova_delta.py](00_prova_delta.py) | Escriure i recuperar una taula Delta amb tres registres artificials, i registrar versions i comprovacions. | Superat amb Python 3.12.3 i Spark 4.2.0; [registre d'execució](../docs/databricks.md#fitxa-dexecució). |

El [registre de Databricks](../docs/databricks.md) recull els resultats i les
incidències de la primera prova.

Es desaran preferentment com a fitxers Python exportats en format de notebook
de Databricks (`.py`), amb un prefix numèric que indiqui l'ordre d'execució.
La lògica reutilitzable s'implementarà al paquet `src/sentiturbcn/`.

Les dades reals i les sortides amb textos de ressenyes es mantindran fora del
repositori. Les versions de Python i Spark, els recomptes i les evidències
d'execució es registraran sense dades personals.
