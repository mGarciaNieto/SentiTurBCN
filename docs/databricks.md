# Accés a Databricks i primera prova Delta

## Estat de les comprovacions

| Comprovació | Estat |
| --- | --- |
| Accés de Manuel al workspace de Free Edition | Confirmat per Manuel |
| Compte de GitHub vinculat a Databricks | Confirmat per Manuel  |
| Clonació del repositori privat en una Git folder | Confirmada per Manuel; fitxers visibles al workspace |
| Recuperació d'un canvi de GitHub amb Pull | Pendent |
| Escriptura i lectura Delta amb dades artificials | Primera execució fallida; correcció preparada, pendent de validar a Databricks |
| Accés d'Arnau i Kevin amb comptes propis | Pendent |

Els estats pendents s'actualitzaran amb el resultat real i les incidències.

## 1. Vincular GitHub

Cada integrant ha d'utilitzar els seus propis comptes de GitHub i Databricks.
El repositori és privat i cal disposar d'accés a GitHub abans de clonar-lo.

1. A Databricks, obre el menú del teu perfil i entra a **Settings**.
2. Obre **Linked accounts**. Si GitHub ja està vinculat, comprova que la connexió
   té accés a `SentiTurBCN`.
3. Si encara no està vinculat, utilitza **Add Git credential**, selecciona
   **GitHub** i **Link Git account**, i completa l'autorització amb el teu compte.
4. Si has d'instal·lar l'aplicació de Databricks a GitHub, pots limitar-ne l'accés
   al repositori `SentiTurBCN` amb **Only select repositories**.

Les contrasenyes i els tokens es gestionen a les pantalles del proveïdor,
sense afegir-los a notebooks, fitxers del projecte ni missatges compartits.

## 2. Crear la Git folder

1. A la barra lateral de Databricks, entra a **Workspace** i obre la teva carpeta
   personal.
2. Selecciona **Create → Git folder**.
3. Introdueix la URL `https://github.com/mGarciaNieto/SentiTurBCN.git`, selecciona
   **GitHub** com a proveïdor i posa `SentiTurBCN` com a nom de carpeta.
4. Crea la carpeta i comprova que conté el README i els directoris del projecte.
5. Obre el diàleg Git de la carpeta i comprova la branca seleccionada. `main`
   conté la base del projecte ja integrada.

Vincular GitHub i donar accés a un repositori privat són comprovacions diferents.
Si la clonació falla per permisos, revisa l'accés al repositori i la configuració
de l'aplicació de GitHub.

## 3. Recuperar el notebook des de GitHub

Els canvis que només existeixen a l'ordinador encara no apareixen a Databricks.
Després de revisar el notebook i pujar-lo a GitHub:

1. Al diàleg Git de la carpeta, selecciona la branca `main`.
2. Prem **Pull** per recuperar els canvis de la branca seleccionada.
3. Comprova que apareix [notebooks/00_prova_delta.py](../notebooks/00_prova_delta.py).
4. Anota la branca i l'identificador del commit recuperat a la fitxa d'execució.

Aquesta recuperació servirà per comprovar que la connexió permet actualitzar
el codi, a més de clonar-lo inicialment.

## 4. Executar la prova Delta

1. Obre el notebook `00_prova_delta` dins de la Git folder.
2. Selecciona el còmput **Serverless** disponible al teu workspace i executa
   totes les cel·les amb **Run all**.
3. Comprova que es mostren tres registres artificials i un resum JSON amb
   `status: "passed"` i totes les comprovacions a `true`.
4. Desa el resum a la fitxa d'execució següent i anota qualsevol incidència.
5. Localitza la taula al catàleg amb el nom complet indicat al resum. La taula es
   conserva per tornar-la a llegir en una altra sessió.

El notebook utilitza el catàleg i l'esquema actuals. Cal tenir-hi permís per crear
taules. En Free Edition, la configuració inicial disposa del catàleg del workspace
i l'esquema `default`; comprova els noms disponibles al teu entorn si hi ha errors
de permisos o de resolució.

La prova no necessita descarregar fitxers ni instal·lar PySpark a l'ordinador.
Cada execució completa crea una taula amb un nom diferent, sense sobreescriure
taules existents. Encara no prepara ni carrega cap mostra real.

## Incidència de la primera execució

L'01/11/2026, l'entorn ha retornat
`[UNSUPPORTED_OPERATION] errorifexists is not supported` en executar
`sample.write.format("delta").mode("errorifexists").saveAsTable(table_name)`.

La correcció crea una vista temporal de sessió amb els registres artificials
i utilitza `CREATE TABLE ... USING DELTA AS SELECT` per crear la taula persistent.
La vista temporal s'elimina després de l'intent de creació. Si ja existeix una
taula amb el mateix nom, la creació falla i conserva les seves dades.

Després de pujar la correcció a GitHub, cal fer **Pull** a Databricks i tornar a
executar **Run all**, perquè es generi un nom de taula nou. El resultat d'aquesta
nova execució encara està pendent.

## Fitxa d'execució

- Data i responsable: pendent.
- Branca i commit recuperats amb Pull: pendent.
- Còmput utilitzat: pendent.
- Catàleg, esquema i nom de taula: pendent.
- Versions de Python i Spark: pendent.
- Recompte esperat i recompte llegit: pendent.
- Resultat de les comprovacions i resum JSON: pendent.
- Evidència de lectura posterior de la mateixa taula: pendent.
- Temps real dedicat i incidències: pendent.

## Accés de l'equip

Arnau i Kevin hauran de repetir la vinculació de GitHub i la clonació amb els seus
comptes, i comprovar que poden recuperar els canvis. L'accés a les taules i a la
mostra compartida es validarà separadament; clonar el codi no acredita aquest accés.

## Referències

- [Databricks Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition).
- [Connexió del proveïdor Git](https://docs.databricks.com/aws/en/repos/get-access-tokens-from-git-provider).
- [Creació i gestió de Git folders](https://docs.databricks.com/aws/en/repos/git-operations-with-repos).
- [Càrrega i transformació de dades](https://docs.databricks.com/aws/en/getting-started/dataframes).
- [Detalls de la taula Delta](https://docs.databricks.com/aws/en/tables/operations/table-details).
- [Creació de taules amb SQL](https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-table-using).
