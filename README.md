# SkillMatch IA 6.3.1

**Recherchez des annonces publiées, puis comparez-les à votre CV.**

SkillMatch IA interroge en ligne un fournisseur d’annonces et analyse le CV sur l’ordinateur du candidat. Les annonces comportent leur source et un lien lorsque le fournisseur en fournit un. Le bilan s’appuie sur les exigences de la description et les extraits du CV.

La version 6.3.1 améliore la comparaison des profils partiels en ressources humaines, support informatique, dessin technique et contrôle de gestion. Quand un minimum est indiqué, un diplôme de niveau supérieur peut satisfaire ce seuil. La spécialité et les équivalences de poste restent à vérifier. Les suggestions de MiniLM aident à relire le CV et ne donnent aucun point.

## Démarrer

Sous Windows, installez Python 3.10 ou supérieur et les dépendances ci-dessous. Pour les lancements suivants, double-cliquez sur `Lancer-SkillMatch.cmd`. Le lanceur privilégie une installation Python avec FastAPI, choisit un port libre et ouvre l’interface. Il active la recherche sémantique si MiniLM et ses dépendances sont déjà installés.

Pour une première installation dans un environnement isolé, exécutez ces commandes depuis PowerShell à la racine du dossier.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe -m skillmatch --backend fastapi --open --semantic-auto
```

Sous Windows, si `python` n’est pas reconnu mais que `py -3 --version` affiche une version valide, utilisez `py -3 -m venv .venv` pour la première commande. Sous macOS et Linux, créez l’environnement avec `python3 -m venv .venv`, puis utilisez `.venv/bin/python` pour les deux dernières commandes. SkillMatch utilise Python 3.10 ou supérieur et `pypdf` ou PyMuPDF. La recherche des offres nécessite une connexion Internet. Le CV est traité en local.

En ligne de commande, le port par défaut est 8765. La console affiche l’adresse exacte, et la documentation interactive est accessible en ajoutant `/api/docs` à cette adresse avec FastAPI. Utilisez `--port 0` pour choisir un port libre et `Ctrl+C` pour arrêter le serveur. `--backend legacy` sélectionne le serveur HTTP standard avec les dépendances de `requirements.txt`.

## Chercher des offres et les comparer

1. Importez votre CV en PDF ou DOCX, ou collez son texte. **Suggérer des recherches à partir de mon CV** propose jusqu’à cinq mots-clés à partir des métiers et compétences repérés localement.
2. Choisissez une suggestion ou saisissez directement votre recherche. Vous pouvez modifier le mot-clé et la localisation avant de cliquer sur **Rechercher les offres**. Vous pouvez aussi rechercher des annonces avant d’importer le CV.
3. Consultez la provenance et le lien de candidature. Sélectionnez une à cinq annonces dotées d’une description, puis lancez l’analyse.
4. Consultez les exigences et les extraits pour chaque annonce. Le bilan est exportable en HTML. **Tout effacer** vide le formulaire et les résultats à l’écran.

Les suggestions utilisent des intitulés de métier prédéfinis et les compétences du catalogue. Une formulation libre peut ne produire aucune suggestion. Dans ce cas, le poste et la ville restent saisissables.

## Sources des annonces

Par défaut, la recherche interroge huit sites carrières sans clé. Nuitée, Artefact, MinIO et Kensington publient via Greenhouse. Theodo, Yassir, Aleph et RWS TrainAI publient via Lever. Le bilan de recherche indique combien de sites ont répondu dans le délai imparti, y compris lorsque la liste est vide. La couverture dépend des postes publiés par ces employeurs. [Greenhouse](https://docs.greenhouse.io/job-board) · [Lever](https://github.com/lever/postings-api)

Pour élargir la recherche au Maroc avec [SerpApi Google Jobs](https://serpapi.com/google-jobs-api), obtenez une clé puis créez `.env` à partir de `.env.example`. Renseignez `SERPAPI_API_KEY` et redémarrez l’application. La clé reste côté serveur. SerpApi reçoit le poste et la localisation. Le CV et les résultats de comparaison restent sur votre ordinateur.

SerpApi est interrogé avec son cache de requêtes désactivé. La fraîcheur dépend de l’index du fournisseur et du site éditeur. L’heure de récupération indique quand SkillMatch a obtenu les résultats. Consultez la fiche publiée avant de candidater.

## Vérifier la lecture du CV

Après avoir choisi un fichier, cliquez sur **Vérifier le texte extrait**. L’aperçu affiche le texte que le moteur peut lire et les éventuelles alertes. Vous pouvez reprendre ce texte dans le champ de saisie pour corriger les passages mal reconnus.

Si le bilan indique qu’aucune exigence n’a été reconnue, consultez la fiche originale. Une description sommaire ou rédigée dans des termes que le moteur ne reconnaît pas peut donner un score indisponible. Les compétences reconnues dans le CV restent consultables dans le bilan.

## Lire le score

Une exigence obligatoire pèse **3**, une exigence de priorité standard **2**, un atout **1**. Les exigences confirmées dans le texte du CV apportent leur poids entier. Les autres exigences conservées apportent zéro point. Le score affiche le rapport, en pourcentage arrondi, entre les points obtenus et la somme des poids retenus. Il est indisponible quand cette somme est nulle. Il mesure la **couverture documentaire** et sert à préparer la candidature.

Une alternative explicite telle que « Python ou R » forme une seule exigence. Une option retrouvée suffit à couvrir le groupe. Les extraits et les niveaux de chaque option restent consultables. Les formulations qui mélangent plusieurs conditions ou qui utilisent une barre oblique méritent une relecture de l’offre.

Les niveaux de diplôme alternatifs, comme « Bac+2 ou Bac+3 », comptent une seule fois. Un intervalle « Bac+3 à Bac+5 » inclut Bac+4. La spécialité du diplôme reste à vérifier dans le CV. Une durée associée à une compétence est contrôlée sur cette compétence. Pour une durée professionnelle isolée, le moteur cherche une activité de l’offre accompagnée de sa durée, sans additionner les périodes. La ville, le salaire et les instructions de candidature sont écartés quand leurs rubriques sont reconnues.

Les formulations « modèles descriptifs et prédictifs » et « analyse et traitement des données » expriment chacune deux exigences. À l’inverse, « traitement des données (Data Processing) » n’en exprime qu’une. Le total des points possibles peut donc changer avec la reconnaissance des exigences. Pour un poste qui demande une expérience confirmée, un simple intitulé ou une première mission courte reste à vérifier.

Pour les annonces en anglais qui utilisent des rubriques explicites, les termes connus sous *Required qualifications* et *Preferred qualifications* reçoivent respectivement les poids 3 et 1. Les rubriques reconnues de présentation de l’entreprise ou d’avantages sont écartées du calcul. Les durées, les alternatives et les formulations libres en anglais peuvent nécessiter une vérification dans l’annonce originale.

Chaque offre garde ses propres poids et exigences. Pour comparer deux scores proches, ouvrez les preuves et les écarts. Le serveur réutilise la lecture du CV pour comparer les offres sélectionnées. Un jeton signé et valable 30 minutes permet d’analyser les descriptions effectivement récupérées.

Le moteur combine un catalogue, des reformulations françaises et des règles qui examinent le contexte, la durée et le niveau déclarés. Une graphie approchante peut être marquée « à confirmer ». Des exigences explicites peuvent aussi être détectées hors catalogue, avec comparaison du terme d’origine dans le CV. Les documents sont traités en mémoire sur la boucle locale. Les champs d’identité et coordonnées détectables sont filtrés par heuristiques. Des informations personnelles non reconnues peuvent subsister dans un extrait ou une copie exportée.

## Activer la recherche sémantique locale

Si une seule annonce est sélectionnée, MiniLM multilingue peut suggérer un passage proche pour une exigence métier non retrouvée. Le score utilise les règles de comparaison et les preuves documentaires. Cette recherche sémantique est facultative et son chargement dure quelques dizaines de secondes selon la machine.

Choisissez un seul moteur. Sous Windows, vous pouvez passer directement à [ONNX Runtime](#utiliser-onnx-runtime-sur-windows). Au démarrage, SkillMatch essaie en priorité les modèles ONNX complets puis les modèles PyTorch disponibles localement.

### Utiliser PyTorch

Avec l’environnement Python du projet activé, installez les dépendances et téléchargez les poids une fois. Cette préparation télécharge des fichiers publics. L’analyse des documents utilise ensuite les fichiers locaux.

```sh
python -m pip install -r requirements-semantic.txt
python -c "from huggingface_hub import snapshot_download; snapshot_download('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', max_workers=1, allow_patterns=['config.json', 'tokenizer.json', 'tokenizer_config.json', 'special_tokens_map.json', 'model.safetensors'])"
python -m skillmatch --open --semantic
```

Si les poids sont stockés ailleurs, utilisez `--model-dir CHEMIN`. Le modèle est documenté par [Sentence Transformers](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2).

### Utiliser ONNX Runtime sur Windows

Si Windows bloque le chargement de PyTorch, installez ONNX Runtime et téléchargez l’export ONNX officiel du même modèle (~470 Mo) dans le cache local.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-semantic-onnx.txt
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', max_workers=1, allow_patterns=['tokenizer.json', 'onnx/model.onnx'])"
```

Redémarrez `Lancer-SkillMatch.cmd`. Le lanceur utilise ONNX Runtime sur le processeur quand l’export est présent et que les dépendances sont installées.

## Limites de lecture

- Fichier de 8 Mio maximum, PDF de 30 pages maximum, texte du CV de 40 000 caractères maximum et offre de 30 000 caractères maximum.
- Sous Windows, l’OCR français local peut lire jusqu’à trois pages scannées d’un PDF si la langue française de reconnaissance et un moteur de rendu PDF sont disponibles. Le rendu utilise Poppler ou PyMuPDF. Relisez les extraits obtenus par OCR et ceux des CV en colonnes. La saisie texte reste disponible pour les documents verrouillés ou difficiles à lire.
- Le DOCX est lu à partir du texte du corps principal, notamment les paragraphes et les cellules des tableaux. Les pièces jointes, images et métadonnées ne sont pas exploitées.
- MiniLM examine jusqu’à 48 passages et 18 exigences éligibles.
- La détection dépend du lexique et du contexte écrit. Une mention absente ou à confirmer peut justifier une vérification du CV avant d’enrichir la candidature.

## Livrables et vérification

- [Bilan des ajouts de la version 6.1](output/pdf/SkillMatch_IA_Bilan_6_1.pdf)
- [Mesure du traitement par lots en version 6.1](evaluation/benchmark_comparison_v61.json)
- [Rapport sur l’analyse CV et les performances jusqu’à la version 5.1](output/pdf/SkillMatch_IA_Rapport_Final.pdf)
- [Cahier des besoins initial](output/pdf/SkillMatch_IA_Cahier_des_besoins.pdf)
- [Rapport d’évaluation de la version 2](output/pdf/SkillMatch_IA_Rapport_v2.pdf) et [évaluation de référence](output/pdf/SkillMatch_IA_Rapport_evaluation.pdf)
- [Mesures et protocole de comparaison v4](evaluation/README_v4.md)
- [Évaluation des alternatives et des corrections v3](evaluation/README_v3.md) et [protocole v2](evaluation/README_v2.md)
- [Code du prototype](skillmatch/) et [tests](tests/)

Exécutez les tests et l’évaluation depuis la racine du projet, avec le même Python que pour l’application. Sous Windows, activez d’abord l’environnement avec `.\.venv\Scripts\Activate.ps1`. Les tests sur les scans fictifs utilisent Pillow. Le test OCR réel s’active avec `$env:SKILLMATCH_TEST_WINDOWS_OCR = '1'` si le moteur de rendu et l’OCR français sont disponibles.

```sh
python -m unittest discover -s tests -v
python -m evaluation.compare_v3
python -m evaluation.benchmark_comparison
```

Les paires CV–offre du jeu d’essai sont fictives et annotées. Le rapport distingue les mesures automatiques des résultats qui nécessiteraient un test avec des utilisateurs.

L’interface utilise `POST /api/jobs/suggestions` pour proposer des mots-clés localement, `POST /api/jobs/search` pour obtenir les annonces, et `POST /api/jobs/match` pour les comparer au CV. La recherche sur les sites carrières fournit le nombre de sources ayant répondu dans `source_coverage.responded` et le nombre interrogé dans `source_coverage.total`. Les anciennes routes d’analyse par texte restent disponibles pour les évaluations historiques et la compatibilité technique.

Pour régénérer le rapport final, installez `reportlab` dans l’environnement Python puis exécutez `python docs/generer_rapport_final.py`.
