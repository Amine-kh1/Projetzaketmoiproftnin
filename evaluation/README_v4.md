# Mesures de performance de SkillMatch IA v4

## Architecture testée

FastAPI et Pydantic définissent les entrées, les sorties et le contrat OpenAPI. Uvicorn sert l’interface et l’API sur la boucle locale. Le moteur associe les exigences aux preuves du CV. MiniLM recherche des passages proches dans le CV en mémoire, avec une vérification explicite pour intégrer un passage au score ajusté.

Le client peut demander un contexte de calcul chiffré. Le navigateur garde ce contexte en mémoire dans l’onglet. Le serveur le déchiffre pour appliquer les corrections et exclusions, avec une clé propre au processus et une durée de validité de 30 minutes. Le texte initial et le score automatique sont conservés dans ce contexte. Le serveur peut ainsi vérifier les extraits et recalculer le bilan sans répéter l’extraction ni l’inférence. Le frontend relance l’analyse si le contexte expire.

## Recalcul interactif avec MiniLM actif

Même serveur FastAPI, même exemple, modèle préchauffé, 32 mesures par méthode et par action, ordre alterné. Le temps comprend l’aller-retour HTTP et la lecture du JSON. Le premier chargement du modèle et l’émission initiale du contexte sont en dehors de cette mesure. Les deux méthodes ont produit des réponses identiques pour chaque action.

| Action | Documents renvoyés, médiane | Contexte réutilisé, médiane | p95 documents → contexte |
| --- | ---: | ---: | ---: |
| Exclure Power BI en conservant une recherche sémantique sur une autre exigence | 155,38 ms | 2,92 ms | 211,44 → 4,96 ms |
| Confirmer la gestion budgétaire avec un extrait | 4,67 ms | 2,96 ms | 5,25 → 3,80 ms |

Le gain le plus élevé concerne les recalculs qui auraient relancé MiniLM. La confirmation de l’extrait fait passer le score de 43 % à 86 %. [Mesures brutes](benchmark_review_v4.json)

```powershell
python -m skillmatch --backend fastapi --port 8768 --semantic
# Dans une deuxième console, une fois le modèle chargé.
python -m evaluation.benchmark_review --repeats 32 --output evaluation/benchmark_review_v4.json
```

## Moteur seul

Sur 84 paires fictives, 24 répétitions par moteur et par paire, hors réseau, OCR et MiniLM. Mesures effectuées sous Windows, avec Python 3.13.5, sur le poste de développement.

| Mesure | v3 | v4 |
| --- | ---: | ---: |
| Médiane | 1,684 ms | 1,353 ms |
| 95e percentile | 2,784 ms | 2,218 ms |

82 bilans complets sont identiques. Le cas CH01 indique maintenant que les 18 mois déclarés sont insuffisants. Dans CF07, les 15 mois de pratique d’AutoCAD sont reconnus et le taux passe de 0 % à 43 %, conformément à l’annotation. [Mesures brutes](benchmark_engine_v4.json)

```powershell
python -m evaluation.benchmark_engine --repeats 24 --output evaluation/benchmark_engine_v4.json
```

## Charge HTTP

Sur des textes distincts, avec 216 requêtes par combinaison de version et de nombre de clients. Les deux versions ont traité toutes les requêtes. Les valeurs ci-dessous incluent le transfert JSON.

| Clients simultanés | Médiane v3 → v4 | p95 v3 → v4 | Débit v3 → v4 |
| ---: | ---: | ---: | ---: |
| 1 | 6,23 → 5,40 ms | 25,12 → 7,26 ms | 111 → 177 req/s |
| 4 | 14,68 → 18,64 ms | 33,19 → 24,11 ms | 215 → 208 req/s |
| 8 | 22,48 → 28,83 ms | 35,37 → 45,91 ms | 117 → 254 req/s |

À huit clients simultanés, le débit augmente et le p95 monte aussi. La phase de comparaison des résultats retrouve le même score et les mêmes statuts dans 51 paires sur 52. CF07 correspond à la correction AutoCAD. [Mesures brutes, dont le trafic répété](benchmark_v4.json)

Démarrer deux instances de test locales sur des ports distincts. Extraire `SkillMatch_IA_v3.zip` dans un autre dossier pour la référence, puis y lancer `python -m skillmatch --port 8873`. Depuis la racine de la version à mesurer, lancer `python -m skillmatch --backend fastapi --port 8874`. Utiliser le même ordinateur et le même profil d’analyse sur les deux versions. Relever les versions de Python, des dépendances et les options de déploiement. Pour mesurer le transport, laisser la recherche sémantique désactivée sur les deux instances.

```powershell
python -m evaluation.benchmark_http --baseline http://127.0.0.1:8873/api/analyze --candidate http://127.0.0.1:8874/api/analyze --requests 72 --concurrency 1 4 8 --rounds 3 --warmup 8 --output evaluation/benchmark_v4.json
```

Le programme charge 52 paires fictives des trois corpus fournis. La première phase compare les scores et, lorsqu’ils sont disponibles des deux côtés, les statuts et les poids. Cette parité indique si le transport préserve le résultat. La précision métier se mesure séparément face aux annotations.

La seconde phase mesure chaque scénario isolément. Chaque version reçoit les mêmes requêtes, avec le même nombre de clients et le même échauffement. L’ordre des versions s’inverse à chaque tour. Chaque client réutilise sa connexion si le serveur la garde ouverte. Le mode `unique` ajoute une référence neutre distincte à chaque CV. Le mode `repeat` rejoue les textes d’origine. Les p50 et p95 incluent la connexion éventuelle, l’échange et la lecture du JSON pour les requêtes réussies. Le débit rapporte les succès au temps écoulé. Les erreurs HTTP, les délais et les réponses invalides apparaissent séparément. Les mesures ne comprennent ni OCR, ni chargement de fichier, ni affichage dans le navigateur.

Pour un test comparatif, répéter la mesure après redémarrage des deux instances. Les résultats sur l’ordinateur du développeur caractérisent cette configuration et cette charge.

## Comparer un autre moteur

1. Démarrer un adaptateur de test sur un port de boucle locale. Il reçoit un POST JSON avec `cv_text` et `offer_text`, appelle le moteur à évaluer avec les mêmes textes fictifs et renvoie `{"analysis":{"score":75}}`. Le score est un entier de 0 à 100 ou `null` lorsqu’il est indisponible. Les statuts peuvent être transmis sous `analysis.requirements` avec `id`, `status` et, le cas échéant, `alternatives`. Documenter toute conversion des unités, des identifiants ou des statuts.
2. Mesurer la couche d’adaptation de la même manière pour les deux moteurs si sa transformation est significative. Utiliser la même machine, la même configuration de modèle et le même budget de ressources. Publier les variantes séparément si les modes d’exécution diffèrent, par exemple local et distant.
3. Pour juger la qualité, figer un corpus et ses annotations avant de comparer. Présenter les statuts corrects, les confirmations incorrectes et l’erreur de score face à ces annotations. Les divergences entre deux scores ne suffisent pas à établir lequel est correct.

Le script se limite à la boucle locale. Le protocole fournit une méthode de comparaison avec une autre équipe après mesure de son moteur sur les mêmes cas.
