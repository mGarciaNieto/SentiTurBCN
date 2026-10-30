# Proves

Aquest directori està preparat per a pytest. Encara no hi ha proves automatitzades:
s'afegiran amb les primeres funcions del paquet.

Les proves utilitzaran exemples artificials i fitxers temporals, sense dependre
dels originals d'Inside Airbnb ni d'una connexió a Databricks.

Els primers comportaments que caldrà validar són la unió de ressenyes i
allotjaments, l'exclusió d'identificadors associats a diversos allotjaments,
la reproduïbilitat de la selecció i el contracte de la mostra silver.
Les proves d'anonimització inclouran correus i telèfons artificials.

Quan s'hagin afegit les proves, es podran executar des de l'arrel del projecte
amb `python -m pytest`. Sense proves, pytest retorna el codi de sortida 5.
