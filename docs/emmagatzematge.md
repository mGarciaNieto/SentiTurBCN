# Emmagatzematge de la mostra — T7

He superat la prova d'emmagatzematge a Databricks amb tres registres artificials:
entrada Parquet al volum, taules Delta bronze i silver, i exportació Parquet.
Les sis comprovacions han retornat `true` i el resultat és `passed`.
També he validat la càrrega i l'exportació de la mostra real revisada.

## Contracte i comprovacions locals

He definit les vuit columnes a
[storage.py](../src/sentiturbcn/storage.py). Els identificadors, el text net i
l'idioma són cadenes de text; `review_date` és `date32` a Parquet. Els camps
`district`, `neighbourhood` i `room_type` admeten valors nuls.

He comprovat la coincidència de columnes i tipus, els camps obligatoris,
la unicitat de `review_id`, el recompte esperat i el valor `en` del camp `language`.
La lectura i escriptura local conserven els registres artificials i els seus
tipus. La validació comprova l'estructura i els valors del contracte. He recollit
la revisió dels textos a la [fitxa de qualitat](fitxa_qualitat.md#validació-i-lliurament).

Les tretze proves de T7 utilitzen dades artificials i fitxers temporals.
Comprovo també el rebuig de la base de T6 sense `text_clean` i `language`,
les columnes addicionals, els identificadors numèrics i la conservació de
qualsevol fitxer de destí existent.

## Prova validada a Databricks

El notebook [01_prova_emmagatzematge.py](../notebooks/01_prova_emmagatzematge.py)
conté el recorregut següent:

| Etapa | Contingut provat | Estat |
| --- | --- | --- |
| Entrada Parquet | Tres registres artificials amb el contracte silver | Escriptura i lectura al volum superades; registres coincidents |
| Volum | Volum gestionat de Unity Catalog per a entrada i exportació | Accés, escriptura i lectura comprovats |
| Bronze | Còpia persistent de l'entrada en una taula Delta gestionada | Tres registres coincidents i format Delta confirmat |
| Silver | Taula Delta amb les vuit columnes validades | Tres registres coincidents i format Delta confirmat |
| Exportació Parquet | Exportació de silver al volum i lectura posterior | Tres registres coincidents amb l'entrada |

He separat els fitxers del volum de les taules gestionades del catàleg.
El volum utilitzat és `workspace.default.sentiturbcn_t7_synthetic`.
Cada prova completa utilitza un identificador propi i crea:

- Una carpeta `/Volumes/<catàleg>/<esquema>/sentiturbcn_t7_synthetic/<id>/`.
- Un fitxer `input.parquet` i una carpeta d'exportació `export/`.
- Una taula `sentiturbcn_bronze_test_<id>`.
- Una taula `sentiturbcn_silver_test_<id>`.

## Resultat de la prova

He executat el notebook a la branca `feature/T7-emmagatzematge` amb Serverless.
El commit de referència del codi és `297dbcf`
(`feat(T7): add silver validation and synthetic storage test`).

He obtingut tres registres a bronze, silver i el Parquet exportat. Les sis
comprovacions confirmen la coincidència dels registres entre etapes i el format
Delta de les dues taules. Aquest és el resum de la prova:

```json
{
  "data_kind": "synthetic",
  "python_version": "3.12.3",
  "spark_version": "4.2.0",
  "pyarrow_version": "21.0.0",
  "catalog": "workspace",
  "schema": "default",
  "volume": "`workspace`.`default`.`sentiturbcn_t7_synthetic`",
  "input_parquet": "/Volumes/workspace/default/sentiturbcn_t7_synthetic/b5e6ac6010bf/input.parquet",
  "bronze_table": "`workspace`.`default`.`sentiturbcn_bronze_test_b5e6ac6010bf`",
  "silver_table": "`workspace`.`default`.`sentiturbcn_silver_test_b5e6ac6010bf`",
  "export_parquet": "/Volumes/workspace/default/sentiturbcn_t7_synthetic/b5e6ac6010bf/export",
  "expected_rows": 3,
  "bronze_rows": 3,
  "silver_rows": 3,
  "parquet_rows": 3,
  "checks": {
    "input_rows_match": true,
    "bronze_rows_match": true,
    "silver_rows_match": true,
    "parquet_rows_match": true,
    "bronze_format_is_delta": true,
    "silver_format_is_delta": true
  },
  "status": "passed"
}
```

## Resultat de la mostra real

He carregat el Parquet de la mostra revisada al volum gestionat
`workspace.default.sentiturbcn_t7_real`. El notebook `02_carrega_mostra_silver`
ha comprovat l'empremta SHA-256 del fitxer d'entrada i el contracte Silver. He
comprovat que les dues taules són Delta gestionades i que el contingut de les
taules i del Parquet exportat coincideix amb el de la mostra revisada.

| Recurs | Ubicació |
| --- | --- |
| Parquet d'entrada | `/Volumes/workspace/default/sentiturbcn_t7_real/silver_sample.parquet` |
| Taula Bronze | `workspace.default.sentiturbcn_bronze_sample_v1` |
| Taula Silver | `workspace.default.sentiturbcn_silver_sample_v1` |
| Parquet exportat | `/Volumes/workspace/default/sentiturbcn_t7_real/export_v1` |

El resum ha retornat `status: passed`, amb 1.000 files, 1.000 identificadors
de ressenya únics i 1.000 files etiquetades en anglès.

## Accés al Parquet de Silver v1

El 3 de desembre de 2026, l'Arnau i en Kevin han confirmat que poden accedir
al Parquet exportat amb els seus comptes de Databricks.

Per obrir l'exportació, ves a **Catalog → workspace → default → Volumes →
sentiturbcn_t7_real → export_v1**. Des de **SQL Editor**, pots comprovar el
recompte de l'exportació amb aquesta consulta. El resultat esperat és de
1.000 files.

```sql
SELECT COUNT(*) AS total_files
FROM read_files(
  '/Volumes/workspace/default/sentiturbcn_t7_real/export_v1',
  format => 'parquet'
);
```
