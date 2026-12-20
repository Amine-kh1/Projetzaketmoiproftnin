# Comparaison des versions de SkillMatch IA

Depuis la racine du projet, dans l’environnement Python de l’application.

```powershell
python -m evaluation.compare_releases --output evaluation/comparison_v2.json
```

Le script charge le moteur v1 et son catalogue figés dans `skillmatch_v1_reference.zip`, puis le moteur installé. Il évalue les deux moteurs sur les mêmes textes et annotations. `--repeats` fixe le nombre de mesures de latence par paire. Le JSON conserve les empreintes SHA-256, les matrices de confusion et les écarts par paire.

La comparaison porte sur le moteur déterministe qui calcule les statuts et le score. La recherche de passages par modèle sémantique et la lecture de fichiers, dont l’OCR, sont en dehors de ce protocole de mesure.

## Corpus

| Corpus | Paires | Exigences annotées | Rôle |
| --- | ---: | ---: | --- |
| `challenge_fr.json` | 30 | 94 | Cas ciblés difficiles. Le texte et les annotations ont été figés avant la première mesure. Les résultats intermédiaires ont guidé le diagnostic de plusieurs limites. |
| `reserve_fr.json` | 10 | 31 | Cas supplémentaires conservés à part pendant les premiers ajustements, puis utilisés pour repérer des confirmations incorrectes. |
| `confirmation_fr.json` | 10 | 33 | Scénarios supplémentaires figés avant leur première mesure. Cette mesure a conduit à renforcer les preuves demandées pour les termes hors catalogue. |
| `corpus.json` | 22 | 76 | Corpus de la version initiale, utilisé pour vérifier les régressions. |

Les cas difficiles couvrent des reformulations de tâches, des coquilles, la portée des négations, les durées en mois, les niveaux de langue, les outils attribués à des collègues et les exigences spécialisées. Les documents sont fictifs et les annotations proviennent d’une seule série de référence. Les mesures décrivent ce corpus. Une validation sur des données de candidats anonymisées et relues indépendamment reste à mener.

## Indicateurs

- Le F1 d’extraction combine précision et rappel sur les compétences présentes dans les CV et les offres. Une mention niée ou attribuée à un collègue compte comme mention extraite.
- L’accord de statut utilise toutes les exigences de référence comme dénominateur. Une exigence omise est une erreur. `comparison.per_status.matched.fp` compte les confirmations incorrectes, y compris les exigences supplémentaires classées comme couvertes.
- L’erreur moyenne absolue du taux de couverture, en points de pourcentage, porte sur les paires avec deux scores calculables. Le nombre de scores absents à tort est publié à part.
- Le contrôle automatique des conseils mesure leur rattachement à une exigence, la traçabilité de leurs extraits et la concordance de leur statut avec l’annotation. Une étude avec des candidats est nécessaire pour mesurer leur utilité.
- La latence est mesurée sur les textes déjà chargés, après préchauffage. Les temps dépendent de la machine et varient entre exécutions.

## Mesures de la version 2

| Corpus | F1 d’extraction v1 → v2 | Statuts corrects v1 → v2 | Confirmations incorrectes v1 → v2 | Erreur du score v1 → v2 |
| --- | ---: | ---: | ---: | ---: |
| Cas difficiles | 89,74 % → 93,50 % | 58 → 73 sur 94 | 9 → 0 | 33,85 → 23,21 points |
| Réserve diagnostique | 92,45 % → 97,30 % | 21 → 27 sur 31 | 4 → 0 | 22,70 → 13,20 points |
| Confirmation | 81,55 % → 96,61 % | 19 → 25 sur 33 | 4 → 4 | 30,00 → 8,90 points |
| Corpus d’origine | 97,12 % → 99,30 % | 71 → 76 sur 76 | 0 → 0 | 4,25 → 0 point |

Sur le corpus de confirmation, le moteur v2 obtient six statuts corrects de plus et l’erreur absolue moyenne baisse de 21,10 points. Une vérification de la pratique personnelle a été ajoutée pour les termes hors catalogue après une première mesure. Quatre confirmations injustifiées de la v1 subsistent, notamment avec certaines formulations de négation ou de formation prévue. Des reformulations de missions et des compétences hors catalogue restent omises.

Le calcul compare les identifiants exacts. Deux formulations ouvertes équivalentes peuvent donc être comptées comme deux écarts d’extraction si leurs identifiants diffèrent. Le détail des erreurs et le temps de calcul par corpus figurent dans `comparison_v2.json`.
