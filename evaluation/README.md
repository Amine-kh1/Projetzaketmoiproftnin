# Évaluation de SkillMatch IA

## Reproduire les mesures

Depuis la racine du projet, dans l’environnement Python du prototype.

```powershell
python -m evaluation.run --output evaluation/results.json
python -m unittest discover -s tests -v
```

Le calcul s’effectue localement sur [le corpus fictif](corpus.json). Le fichier `results.json` contient les résultats agrégés et les écarts par couple pour le moteur et pour la référence lexicale. Les mesures de temps peuvent varier d’une exécution à l’autre. L’option `--corpus` accepte un autre corpus au même format et `--repeats` fixe le nombre de mesures de temps par couple.

## Corpus et règle d’annotation

Les 22 couples fictifs couvrent 10 domaines. L’assistant de développement a rédigé les textes et leurs annotations en français avant l’exécution des mesures. Aucun CV réel ni aucune donnée d’un candidat n’a été utilisé. Les domaines couverts par le catalogue étaient connus lors de la rédaction, et trois compétences spécialisées en dehors du catalogue ont été ajoutées pour rendre visibles les omissions. Le corpus a également servi à examiner des erreurs de développement. Les chiffres décrivent le comportement sur ce corpus.

- `cv_skills` recense les compétences explicitement mentionnées dans le CV. Une mention niée ou déclarée en cours d’acquisition est comptée pour l’extraction. Les coordonnées et les intitulés généraux sont écartés.
- `requirements` recense les exigences et compétences d’une mission décrites dans l’offre. Une dispense explicite ne constitue pas une exigence. Une compétence répétée est comptée une fois, avec la priorité la plus forte.
- `required` correspond à un prérequis ou à une formulation impérative. `standard` correspond à une compétence citée dans les missions ou sans priorité explicite. `preferred` correspond à un atout, un souhait ou un plus.
- `matched` signifie que le CV contient une mention affirmative compatible avec l’exigence. `missing` signifie que la compétence n’apparaît pas avec une formulation équivalente. `uncertain` signale une mention de portée incertaine, une négation, une pratique débutante ou un niveau ou une durée insuffisants ou indéterminés.

Les scénarios incluent des synonymes, des listes, des niveaux, une répétition, des données de contact fictives, une offre sans compétence explicite et des termes spécialisés. Les textes courts et les situations construites servent à éprouver le comportement du prototype. Pour mesurer la généralisation, il faudrait un autre corpus issu d’offres réelles et de CV anonymisés, avec une annotation indépendante et un arbitrage des désaccords.

## Méthode

- L’extraction est mesurée sur des paires document–identifiant de compétence. Les vrais positifs, faux positifs et faux négatifs sont additionnés sur le corpus avant de calculer précision, rappel et F1. Les résultats sont fournis séparément pour les CV et les offres, puis regroupés.
- L’accord de statut et de priorité divise le nombre de décisions correctes par le nombre d’exigences annotées. Toute exigence omise compte comme une erreur. Les faux positifs sont visibles dans les scores par statut et dans la ligne `extra_requirement` de la matrice de confusion.
- La couverture de référence donne 3 points à une exigence obligatoire, 2 à une exigence standard et 1 à un atout. Seul `matched` rapporte des points. Le rapport inclut l’erreur absolue moyenne en points de pourcentage sur les couples ayant deux scores calculables, ainsi que le nombre de scores indûment absents ou présents.
- La référence lexicale cherche le libellé canonique de chaque compétence du catalogue aux limites des mots, sans distinction de casse ni d’accents. Elle applique un poids uniforme et un statut binaire. Elle fournit un point de comparaison pour l’ensemble des règles du prototype, avec le même catalogue. Le protocole ne mesure pas l’effet isolé d’une règle.
- La latence est mesurée sur le texte déjà chargé en mémoire, après un appel de préchauffage par couple. Elle couvre l’analyse textuelle seulement. Le 95e centile utilise le rang supérieur entier.
- Le contrôle automatique des conseils vérifie que le conseil est relié à une exigence de même priorité et statut, avec un titre, un texte et des extraits traçables. Il indique aussi l’accord avec le statut annoté et la part des écarts de référence accompagnés d’un conseil correspondant. Ces contrôles mesurent la traçabilité, pas l’utilité ressentie.

## Évaluation utilisateur à mener

Faire essayer l’application à des étudiants, jeunes diplômés et conseillers. Les participants utilisent des CV et offres fictifs. Présenter les tâches successivement et laisser chacun les réaliser sans aide au premier essai.

| Tâche | Observation |
| --- | --- |
| Importer un CV puis coller une offre | Réussite, durée, erreurs et besoin d’aide |
| Expliquer le taux avec ses propres mots et justifier une correspondance | Interprétation correcte de la pondération et repérage d’une preuve |
| Repérer une exigence à confirmer et proposer une action | Compréhension de l’incertitude et action cohérente |
| Retirer un résultat inadapté, puis le restaurer | Repérage du réglage et compréhension du changement de score |
| Exporter un bilan et effacer la session | Réussite et compréhension de la portée de l’effacement |

Faire relire un échantillon de conseils sans révéler leur provenance. Pour chaque conseil, demander si l’action est pertinente pour l’exigence, justifiée par les textes, réalisable et formulée sans inventer d’expérience. Relever les réponses « oui », « partiellement » et « non », avec un commentaire facultatif. Consigner les effectifs et les commentaires avec les taux de réussite et les durées médianes. Ce protocole reste à administrer auprès de participants.
