# Emmagatzematge de la mostra — T7

He preparat el contracte silver, la lectura i escriptura Parquet i una prova
d'emmagatzematge amb tres registres artificials. La prova completa de Databricks
i l'emmagatzematge de la mostra real continuen pendents.

## Contracte i comprovacions locals

He definit les vuit columnes a
[storage.py](../src/sentiturbcn/storage.py). Els identificadors, el text net i
l'idioma són cadenes de text; `review_date` és `date32` a Parquet. Els camps
`district`, `neighbourhood` i `room_type` admeten valors nuls.

He comprovat la coincidència de columnes i tipus, els camps obligatoris,
la unicitat de `review_id`, el recompte esperat i el valor `en` del camp `language`.
La lectura i escriptura local conserven els registres artificials i els seus
tipus. La validació comprova l'estructura i els valors del contracte;
l'anonimització dels textos reals es validarà durant T6.

Les tretze proves de T7 utilitzen dades artificials i fitxers temporals.
Comprovo també el rebuig de la base de T6 sense `text_clean` i `language`,
les columnes addicionals, els identificadors numèrics i la conservació de
qualsevol fitxer de destí existent.

## Prova preparada a Databricks

El notebook [01_prova_emmagatzematge.py](../notebooks/01_prova_emmagatzematge.py)
conté el recorregut següent:

| Etapa | Contingut preparat | Estat |
| --- | --- | --- |
| Entrada Parquet | Tres registres artificials amb el contracte silver | Validació local superada; lectura al volum pendent |
| Volum | Volum gestionat de Unity Catalog per a entrada i exportació | Creació pendent de provar a Databricks |
| Bronze | Còpia persistent de l'entrada en una taula Delta gestionada | Pendent de provar a Databricks |
| Silver | Taula Delta amb les vuit columnes validades | Pendent de provar a Databricks |
| Exportació Parquet | Exportació de silver al volum i lectura posterior | Pendent de provar a Databricks |

He separat els fitxers del volum de les taules gestionades del catàleg.
El volum previst és `<catàleg>.<esquema>.sentiturbcn_t7_synthetic`.
Cada prova completa utilitza un identificador propi i crea:

- Una carpeta `/Volumes/<catàleg>/<esquema>/sentiturbcn_t7_synthetic/<id>/`.
- Un fitxer `input.parquet` i una carpeta d'exportació `export/`.
- Una taula `sentiturbcn_bronze_test_<id>`.
- Una taula `sentiturbcn_silver_test_<id>`.

El resum previst inclou ubicacions, versions, recomptes, format de les taules
i coincidència dels registres entre etapes. El resultat de la prova completa
encara no està registrat.

## Estat de la mostra real

La base `data/interim/reviews_base.parquet` continua en local i conté el text
original. La detecció d'idioma, l'anonimització, la selecció de les 1.000 ressenyes
i la revisió manual estan pendents. T7 continuarà oberta fins a validar
l'emmagatzematge i la lectura de la mostra anonimitzada amb l'equip.
