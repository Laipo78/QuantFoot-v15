# QuantFoot

Application Streamlit de prévision statistique des résultats de football.
Les probabilités restent des estimations et leur qualité doit être évaluée sur des données historiques.

## Démarrage

Depuis le dossier du projet, installer les dépendances puis lancer l’interface.

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Pour charger les matchs du jour, renseigner `API_FOOTBALL_KEY` dans les secrets Streamlit.
Le test historique utilise les fichiers publics de Football Data et peut fonctionner sans clé API.
Les deux parcours nécessitent une connexion pour charger de nouvelles données.

## Utilisation

1. Choisir une date et cliquer sur « Voir les matchs ».
2. Filtrer la liste puis lancer l’analyse.
3. Consulter les détails, les probabilités et les données disponibles.
4. Utiliser l’onglet historique pour évaluer une saison passée.

Les réglages avancés sont accessibles dans la barre latérale. Après modification,
relancer l’analyse pour actualiser les résultats. Les données de marché disponibles
au chargement représentent un instantané et ne suffisent pas à mesurer un mouvement.

## Vérifications locales

```powershell
python -m unittest discover -s tests -v
python -m py_compile app.py quantfoot.py
```

Les tests utilisent des données synthétiques et ne nécessitent aucune requête externe.
L’évaluation historique sépare les journées chronologiquement et compare les méthodes
sur les matchs pour lesquels les données correspondantes existent.

## Limites

Les résultats dépendent de la disponibilité et de la qualité des données. Les
corrections liées aux confrontations et au contexte sont des hypothèses à valider.
Les mesures historiques restent sensibles aux changements de compétition et de saison.
