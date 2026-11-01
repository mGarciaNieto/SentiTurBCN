# Proves

He incorporat vuit proves de pytest per a la descàrrega i l'auditoria de T5.
Comprovo els recomptes, els identificadors llargs, els conflictes entre ressenyes
i allotjaments, els camps obligatoris, els CSV malformats i els gzip incomplets.
També comprovo que els originals existents es conserven, que una descàrrega
incorrecta no deixa fitxers parcials i que el resum no inclou textos ni
identificadors de ressenyes.

Les proves utilitzen exemples artificials i fitxers temporals, sense dependre
dels originals d'Inside Airbnb ni d'una connexió a Databricks.

Els comportaments pendents de validar són la unió de ressenyes i
allotjaments, l'exclusió d'identificadors associats a diversos allotjaments,
la reproduïbilitat de la selecció i el contracte de la mostra silver.
Les proves d'anonimització inclouran correus i telèfons artificials.
