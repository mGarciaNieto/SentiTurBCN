# Registre de la primera prova Delta

## Estat de les comprovacions

| Comprovació | Estat |
| --- | --- |
| Accés al workspace de Free Edition | Hi he accedit correctament |
| Compte de GitHub vinculat a Databricks | He comprovat que el meu compte està vinculat |
| Clonació del repositori privat en una Git folder | He clonat el repositori i he comprovat que els fitxers són visibles |
| Recuperació d'un canvi de GitHub amb Pull | He fet Pull de `main` abans d'executar la prova |
| Escriptura i lectura Delta amb dades artificials | He superat la prova: tres registres, format Delta i cinc comprovacions a `true` |
| Lectura posterior de la mateixa taula | He llegit la taula des d'un altre notebook amb Serverless i he obtingut `3` |
| Accés d'Arnau i Kevin amb comptes propis | Confirmat per a l'[exportació Parquet de Silver v1](emmagatzematge.md#accés-al-parquet-de-silver-v1) |

## Incidència de la primera execució

En la primera execució, he obtingut l'error
`[UNSUPPORTED_OPERATION] errorifexists is not supported` en escriure la taula.

He substituït aquesta escriptura per una vista temporal de sessió amb els registres
artificials i `CREATE TABLE ... USING DELTA AS SELECT`.

He tornat a executar la prova i he obtingut `status: "passed"`.

## Fitxa d'execució

- Branca utilitzada: `main`; he fet **Pull** i després **Run all**.
- Commit de referència del codi corregit: `9ea50cb` (`fix: use SQL to create the Delta test table`).
- Còmput utilitzat: **Serverless**.
- Resultat: tres registres recuperats en format Delta i cinc comprovacions superades.
- Persistència: he llegit la mateixa taula des d'un altre notebook amb Serverless
  i he recuperat el recompte de `3` registres.

Aquest és el resum JSON de l'execució:

```json
{
  "python_version": "3.12.3",
  "spark_version": "4.2.0",
  "catalog": "workspace",
  "schema": "default",
  "table_name": "`workspace`.`default`.`sentiturbcn_smoke_delta_22dd2cc2089d`",
  "expected_rows": 3,
  "actual_rows": 3,
  "table_format": "delta",
  "checks": {
    "row_count_matches": true,
    "review_ids_are_unique": true,
    "columns_match": true,
    "rows_match": true,
    "format_is_delta": true
  },
  "status": "passed"
}
```

## Pendent

- Tinc pendent registrar el temps real dedicat.
