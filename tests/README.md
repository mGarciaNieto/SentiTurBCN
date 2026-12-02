# Proves

He incorporat vuit proves de pytest per a la descàrrega i l'auditoria de T5.
Comprovo els recomptes, els identificadors llargs, els conflictes entre ressenyes
i allotjaments, els camps obligatoris, els CSV malformats i els gzip incomplets.
També comprovo que els originals existents es conserven, que una descàrrega
incorrecta no deixa fitxers parcials i que el resum no inclou textos ni
identificadors de ressenyes.

Les proves utilitzen exemples artificials i fitxers temporals, sense dependre
dels originals d'Inside Airbnb ni d'una connexió a Databricks.

He afegit nou proves per a la base local de T6. Comprovo la unió amb metadades,
l'exclusió de tots els registres d'identificadors conflictius entre blocs,
els duplicats sobre els camps conservats i els recomptes de les exclusions.
També comprovo els valors absents, la retirada de columnes personals, la
conservació del text i dels identificadors llargs, la protecció dels fitxers
existents i la igualtat del resultat amb diferents mides de bloc.

He incorporat tretze proves de T7 per al contracte silver i la lectura i
escriptura Parquet. Comprovo el rebuig de columnes o tipus incorrectes,
identificadors repetits, camps obligatoris buits o nuls i idiomes diferents
de l'anglès. També comprovo els recomptes, els valors nuls de les metadades,
la conservació de fitxers existents i la normalització de l'ordre de columnes.

He superat també la prova d'integració del notebook T7 a Databricks: tres
registres artificials a bronze, silver i el Parquet exportat, amb les sis
comprovacions a `true`.

He afegit setze proves per al mostreig reproduïble de T6. Comprovo la selecció
de 1.000 files sobre 1.200 candidates artificials, la repetició del resultat
i la independència de l'ordre d'entrada. També comprovo la conservació dels
camps i textos, els identificadors llargs, el rebuig d'entrades insuficients
o no elegibles i un cas de referència del mètode `sha256-v1`.

Per a l'anonimització de T6, comprovo el tractament de correus, telèfons i noms
amb exemples artificials, el contracte silver, el mostreig reproduïble i la
protecció dels fitxers de sortida. La revisió de la mostra real queda pendent.

Per als embeddings i els temes (T12, T13 i T14), les proves fan servir models
simulats i vectors artificials, sense descarregar cap model. Comprovo que els
resultats es relacionen per `review_id` i no depenen de l'ordre d'entrada, que
les sortides Delta existents no se sobreescriuen, que els exemples del full
d'etiquetatge són els més propers al centre de cada tema i que no s'accepten
temes sense etiqueta, etiquetes repetides ni temes inexistents.

Per als indicadors (T15), comprovo l'agregació per mes, districte, tipus
d'establiment, idioma i tema, el rebuig de resultats incomplets i la càrrega a
PostgreSQL en una sola transacció amb una connexió simulada. El comandament de
càrrega es prova amb fitxers Parquet i Delta artificials, també amb
`--dry-run`. Per al quadre de comandament (T18, T19 i T20), comprovo els
càlculs, el mínim de 5 ressenyes, els filtres i els gràfics sense Streamlit ni
PostgreSQL.
