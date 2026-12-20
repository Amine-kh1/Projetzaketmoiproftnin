# Vérification des alternatives et de la revue manuelle

Depuis la racine du projet, avec le même environnement Python que l’application.

```powershell
python -m evaluation.compare_v3 --output evaluation/comparison_v3.json
python -m unittest discover -s tests -v
```

Le comparateur charge le moteur de l’archive v2 figé dans `skillmatch_v2_reference.zip`. Il compare les deux versions sur les mêmes annotations et enregistre les résultats détaillés ainsi que les empreintes SHA-256. La mesure porte sur le moteur automatique. Les tests HTTP vérifient séparément l’ajout d’un extrait exact, le recalcul, l’annulation, le retrait et la réintégration d’un critère corrigé. Ils couvrent le texte collé et un CV DOCX.

## Alternatives

Le corpus `alternatives_fr.json` contient 12 paires fictives et 11 groupes annotés. Il couvre les options suffisantes, manquantes ou à confirmer, les niveaux et durées propres à chaque option, les outils hors catalogue, les exigences répétées séparément et les connecteurs ambigus. Les annotations ont été figées avant les premières mesures. Deux cas ont ensuite aidé à repérer des formulations de durée et d’usage direct à mieux prendre en charge.

| Indicateur | v2 | v3 |
| --- | ---: | ---: |
| Groupes attendus correctement reconnus | 0 / 11 | 11 / 11 |
| Poids total exact | 3 / 12 | 12 / 12 |
| Score exact | 3 / 12 | 12 / 12 |
| Erreur absolue moyenne | 25,18 points sur 11 scores | 0 point sur 12 scores |

La v3 retrouve les 22 statuts d’option annotés. Les tests vérifient qu’une alternative retirée laisse en place une exigence distincte qui répète l’une de ses options. Les formulations mêlant « et » et « ou » dont la portée reste ambiguë sont conservées comme mentions individuelles. Ce corpus ciblé mesure la fonctionnalité sur des exemples fictifs.

## Régression sur les corpus précédents

| Corpus | Statuts exacts v2 → v3 | Erreur moyenne du score v2 → v3 |
| --- | ---: | ---: |
| Cas difficiles | 73 → 73 / 94 | 23,21 → 23,21 points |
| Réserve diagnostique | 27 → 27 / 31 | 13,20 → 13,20 points |
| Confirmation | 25 → 24 / 33 | 8,90 → 13,20 points |
| Corpus d’origine | 76 → 76 / 76 | 0 → 0 point |

Le cas CF07 explique la baisse sur le corpus de confirmation. La v3 reconnaît le seuil d’un an dans l’offre et conserve le statut « À confirmer ». Le moteur ne relie pas encore « pendant quinze mois » à AutoCAD dans la formulation du CV. Le bilan montre cette incertitude et permet une correction documentée.
