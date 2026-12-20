"""Génère le rapport final de SkillMatch IA à partir des mesures archivées."""

import json
from xml.sax.saxutils import escape

from generer_pdf import Document, MUTED, OUTPUT, ROOT, decimal


def measurement(name):
    return json.loads((ROOT / 'evaluation' / name).read_text(encoding='utf-8'))


def code(doc, value):
    doc.text(f'<font face="Courier">{escape(value)}</font>', size=9, after=5)


def transition(before, after, key, places=2):
    return f"{decimal(before[key], places)} à {decimal(after[key], places)}"


def architecture(doc):
    doc.start('Rapport technique final', 'SkillMatch IA 5.1 relie les exigences d’une ou plusieurs offres d’emploi aux passages vérifiables d’un même CV.')
    doc.table(('Étape', 'Fonctionnement'), [
        ('Importer le CV', 'Lit les fichiers PDF et DOCX ou le texte collé. Sous Windows, l’OCR français en mémoire traite jusqu’à trois pages scannées lorsque la langue et le moteur de rendu sont disponibles.'),
        ('Analyser les offres', 'Le moteur tient compte des alternatives, des niveaux et des durées. Pour deux à cinq offres, il réutilise les mentions extraites du même CV et conserve des bilans distincts.'),
        ('Rapprocher les preuves', 'En analyse individuelle, MiniLM peut proposer un passage du CV à relire. Le candidat vérifie les extraits et peut corriger un statut ou retirer une exigence.'),
        ('Restituer le bilan', 'L’interface HTML, CSS et JavaScript affiche les preuves et le plan d’action. Le bilan HTML peut être téléchargé et imprimé.'),
        ('Servir en local', 'FastAPI et Pydantic exposent le contrat OpenAPI. Uvicorn sert l’interface et l’API sur 127.0.0.1. Un serveur HTTP Python est disponible pour le mode minimal.'),
    ], (0.24, 0.76))
    doc.heading('Calcul et vérification des scores')
    doc.text('Le taux vaut <b>100 × poids des exigences couvertes ÷ poids total retenu</b>, arrondi à l’entier. Un prérequis pèse <b>3</b>, une exigence standard <b>2</b>, un atout <b>1</b>. Une option couverte suffit pour un groupe d’alternatives. Une confirmation manuelle requiert un extrait exact du CV et le bilan conserve le score automatique à côté du score ajusté.')
    doc.heading('Confidentialité et recalcul')
    doc.text('Les documents sont traités localement. Avec FastAPI, l’onglet garde en mémoire un contexte chiffré valable 30 minutes. Le serveur réutilise ce contexte pour vérifier un extrait et recalculer le bilan. Les données du contexte sont liées à la clé du processus. Les copies HTML téléchargées restent sous le contrôle du candidat.')
    doc.callout('Comparer les offres', 'Le tableau affiche le taux et les écarts pour chaque offre. Chaque offre a ses propres exigences et pondérations. Un bilan peut être exporté ou ouvert en analyse individuelle pour une correction ou une suggestion MiniLM.')
    doc.finish()


def validation(doc, v2, v3, engine, http):
    challenge = v2['evaluations']['challenge']
    base = challenge['baseline_v1']['comparison']
    upgraded = challenge['current']['comparison']
    alternatives = v3['alternatives']
    quality = http['quality']
    doc.start('Validation de la qualité', 'Les comparaisons s’appuient sur des CV et des offres fictifs en français, annotés avant les mesures correspondantes.')
    doc.table(('Comparaison', 'Indicateur', 'Résultat'), [
        ('v1 et v2', f"Statuts corrects sur {challenge['pairs']} paires difficiles", f"{base['status_correct']} à {upgraded['status_correct']} / {upgraded['requirements_in_reference']}"),
        ('v2 et v3', f"Scores exacts sur {alternatives['pairs']} paires ciblant les alternatives", f"{alternatives['baseline_v2']['exact_scores']} à {alternatives['current']['exact_scores']} / {alternatives['pairs']}"),
        ('v3 et v4', 'Bilans complets identiques lors de la comparaison du moteur', f"{engine['pairs'] - len(engine['changed_results'])} / {engine['pairs']}"),
        ('v3 et v4 via HTTP', 'Scores identiques et listes de statuts identiques', f"{quality['equal_scores']} / {quality['comparable_scores']} et {quality['equal_status_lists']} / {quality['comparable_status_lists']}"),
    ], (0.21, 0.51, 0.28))
    doc.heading('Deux différences identifiées en v4')
    doc.text('Le cas CH01 explique désormais que 18 mois de pratique sont insuffisants, avec un taux inchangé. Dans le cas CF07, le moteur rattache 15 mois d’expérience à AutoCAD. Le taux passe de 0 à 43 %, conformément à l’annotation.')
    doc.heading('Vérification d’un bilan ajusté')
    doc.text('Dans l’exemple de vérification, le bilan automatique vaut <b>43 %</b>. La confirmation documentée de la gestion budgétaire porte le bilan ajusté à <b>86 %</b>. MiniLM peut proposer le passage sur les prévisions de coûts. La confirmation reste une action explicite du candidat.')
    doc.heading('Contrôles de la version 5.1')
    doc.text('Les <b>54 tests automatisés</b> couvrent notamment la lecture du CV une seule fois pour deux à cinq offres et la validation des entrées. Les <b>420 bilans issus de comparaisons</b> sur 84 CV fictifs correspondent exactement aux analyses individuelles du moteur. Les 412 recalculs par contexte avaient été vérifiés en v5.')
    doc.callout('Périmètre des résultats', 'Les mesures décrivent les jeux d’essai du projet. Plusieurs cas ont servi au diagnostic. La généralisation sur des documents réels anonymisés et l’utilité auprès de candidats restent à mesurer.')
    doc.finish()


def performance(doc, engine, http, review, serialization, comparison):
    old, current = engine['baseline_v3'], engine['current']
    doc.start('Mesures de performance', 'Les mesures proviennent du poste Windows de développement, sous Python 3.13.5. Chaque protocole chronomètre une opération distincte.')
    doc.heading('Moteur seul en v4')
    doc.text(f"Sur {engine['pairs']} paires fictives et {current['requests']} analyses par version, la médiane passe de <b>{decimal(old['p50_ms'], 3)} à {decimal(current['p50_ms'], 3)} ms</b> et le 95e centile de <b>{decimal(old['p95_ms'], 3)} à {decimal(current['p95_ms'], 3)} ms</b>. Cette mesure porte sur du texte, hors réseau, OCR et MiniLM.")
    doc.heading('Charge HTTP en v4 avec textes distincts')
    rows = []
    for scenario in http['performance']:
        if scenario['mode'] != 'unique':
            continue
        baseline, candidate = scenario['baseline'], scenario['candidate']
        rows.append((
            scenario['concurrency'], transition(baseline, candidate, 'p50_ms'),
            transition(baseline, candidate, 'p95_ms'),
            transition(baseline, candidate, 'successful_requests_per_second', 0),
        ))
    doc.table(('Clients', 'Médiane (ms)', '95e centile (ms)', 'Débit (req/s)'), rows, (0.15, 0.27, 0.30, 0.28), after=7)
    doc.text('De v3 à v4, 216 requêtes par configuration et version. À huit clients, le débit et le 95e centile augmentent. Mesure HTTP hors import, OCR et MiniLM.', size=9, color=MUTED, after=7)
    doc.heading('Recalcul en v4 avec MiniLM préchauffé')
    rows = []
    scenarios = review['scenarios']
    for key, label in (
        ('exclusion_avec_recherche_semantique', 'Exclure une exigence'),
        ('confirmation_avec_extrait', 'Confirmer avec un extrait'),
    ):
        example = scenarios[key]
        documents, context = example['documents'], example['contexte']
        rows.append((label, transition(documents, context, 'p50_ms', 3), transition(documents, context, 'p95_ms', 3)))
    doc.table(('Action', 'Médiane (ms)', '95e centile (ms)'), rows, (0.45, 0.275, 0.275), after=7)
    doc.text('Envoi des documents puis réutilisation du contexte. Les réponses sont identiques sur 32 mesures par méthode et action. Modèle préchauffé.', size=9, color=MUTED, after=7)

    doc.heading('Sérialisation FastAPI en v5')
    labels = {'documents': 'Nouvelle analyse', 'context_replay': 'Contexte réutilisé'}
    rows = []
    for scenario in serialization['scenarios']:
        if scenario['concurrency'] == 8:
            baseline, candidate = scenario['baseline'], scenario['candidate']
            rows.append((labels[scenario['profile']], transition(baseline, candidate, 'p50_ms'),
                         transition(baseline, candidate, 'p95_ms'),
                         transition(baseline, candidate, 'successful_requests_per_second')))
    doc.table(('Profil à 8 clients', 'Médiane (ms)', '95e centile (ms)', 'Débit (req/s)'), rows,
              (0.27, 0.24, 0.25, 0.24), after=7)
    doc.text('Test A/B sur la même instance Uvicorn, MiniLM désactivé. Le 95e centile augmente en réutilisation. Les mesures sur des processus séparés sont mixtes.', size=9, color=MUTED, after=8)
    doc.heading('Comparaison en lot en v5.1')
    sequence = comparison['timing_scenario']
    individual, batch = comparison['timings']['individual'], comparison['timings']['batch']
    doc.text(f"Pour {sequence['offers']} offres et {sequence['repetitions_per_method']} répétitions par méthode, la médiane du moteur passe de <b>{transition(individual, batch, 'p50_ms', 3)} ms</b>. Mesure hors HTTP, import et MiniLM.", size=9.5, after=5)
    doc.finish()


def reproduce(doc):
    doc.start('Lancement et reproduction', 'Les scripts, les corpus annotés et les mesures brutes accompagnent l’archive SkillMatch_IA_Final.zip.')
    doc.heading('Lancer l’application')
    doc.text('Sur Windows, ouvrir <b>Lancer-SkillMatch.cmd</b> depuis le dossier extrait. L’URL est indiquée dans la console. Depuis un environnement Python actif, installer les dépendances puis lancer le serveur avec les commandes ci-dessous.', size=10.5)
    code(doc, 'python -m pip install -r requirements-api.txt')
    code(doc, 'python -m skillmatch --backend fastapi --open')
    doc.text('L’option <b>--semantic</b> active MiniLM lorsque ses dépendances et ses poids sont installés. Les instructions de préparation figurent dans le README. La documentation de l’API se trouve sur <b>/api/docs</b>.', size=10.5, after=13)

    doc.heading('Rejouer les vérifications')
    doc.table(('Contrôle', 'Commande'), [
        ('Tests automatisés', 'python -m unittest discover -s tests -v'),
        ('Qualité et alternatives', 'python -m evaluation.compare_v3'),
        ('Moteur seul', 'python -m evaluation.benchmark_engine --repeats 24'),
        ('Charge HTTP', 'python -m evaluation.benchmark_http --help'),
        ('Recalcul avec contexte', 'python -m evaluation.benchmark_review --repeats 32'),
        ('Comparaison en lot', 'python -m evaluation.benchmark_comparison'),
    ], (0.31, 0.69), after=11)
    doc.text('Le protocole complet est dans <b>evaluation/README_v4.md</b>. Pour la charge HTTP, lancer la version de référence et la candidate sur deux ports distincts, avec le même profil. Pour le recalcul avec contexte, lancer FastAPI avec MiniLM et attendre son chargement.', size=10, after=15)

    doc.heading('Limites connues')
    doc.text('Une formulation peu explicite, une alternative complexe ou un OCR imparfait peuvent affecter la détection. Le score décrit la couverture des exigences dans le CV fourni. Les coordonnées détectables sont filtrées par heuristique et certaines données personnelles peuvent subsister dans les extraits ou l’export.', size=10.5)
    doc.text('Les mesures brutes figurent dans evaluation/. Les fichiers benchmark_asgi_final.json et benchmark_comparison_v51.json décrivent les mesures propres aux versions 5.0 et 5.1.', size=9, color=MUTED)
    doc.finish()


def main():
    v2 = measurement('comparison_v2.json')
    v3 = measurement('comparison_v3.json')
    engine = measurement('benchmark_engine_v4.json')
    http = measurement('benchmark_v4.json')
    review = measurement('benchmark_review_v4.json')
    serialization = measurement('benchmark_asgi_final.json')
    OUTPUT.mkdir(parents=True, exist_ok=True)
    comparison = measurement('benchmark_comparison_v51.json')
    doc = Document('SkillMatch_IA_Rapport_Final.pdf', 'Rapport technique final · v5.1', 4)
    doc.pdf.setAuthor('SkillMatch IA')
    architecture(doc)
    validation(doc, v2, v3, engine, http)
    performance(doc, engine, http, review, serialization, comparison)
    reproduce(doc)
    doc.save()


if __name__ == '__main__':
    main()
