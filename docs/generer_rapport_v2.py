"""Génère la synthèse de comparaison entre SkillMatch IA 1 et 2."""

import json

from generer_pdf import Document, MUTED, OUTPUT, ROOT, decimal, pct


def status(data):
    comparison = data['comparison']
    return f"{comparison['status_correct']} / {comparison['requirements_in_reference']}"


def false_matches(data):
    return data['comparison']['per_status']['matched']['fp']


def main():
    results = json.loads((ROOT / 'evaluation/comparison_v2.json').read_text(encoding='utf-8'))
    corpora = results['evaluations']
    challenge = corpora['challenge']
    baseline, current = challenge['baseline_v1'], challenge['current']
    OUTPUT.mkdir(parents=True, exist_ok=True)
    doc = Document('SkillMatch_IA_Rapport_v2.pdf', 'Rapport d’évolution v2', 4)

    doc.cover('RAPPORT D’ÉVOLUTION', 'SkillMatch IA<br/>Version 2',
              'Comparaison mesurée du moteur d’analyse et validation du parcours avec OCR français et recherche sémantique locale.', [
        (status(current), f'Statuts corrects sur les cas difficiles, contre {status(baseline)} en v1.'),
        (pct(current['extraction']['combined']['f1']), 'F1 d’extraction sur le corpus de diagnostic.'),
        (str(false_matches(current)), f'Confirmations incorrectes sur ce corpus, contre {false_matches(baseline)} en v1.'),
    ], 'Périmètre des mesures', 'Les corpus utilisent des CV et des offres fictifs en français. Les résultats décrivent les cas étudiés. Une validation auprès de candidats et sur des documents réels reste à mener.', release='2.0')

    doc.start('Ce qui change dans l’analyse', 'Le moteur associe les exigences de l’offre à des passages du CV et conserve le contexte nécessaire pour interpréter les mentions.')
    doc.table(('Module', 'Amélioration mise en œuvre'), [
        ('Lecture des CV', 'Ordre de lecture amélioré pour les PDF à colonnes. Gestion des zones de texte et des révisions dans les DOCX. OCR français Windows pour les pages scannées.'),
        ('Analyse du contexte', 'Règles pour reformulations de tâches, négation, apprentissage, usage par un tiers, durée en mois et justificatifs. Une graphie proche reste à confirmer.'),
        ('Exigences spécialisées', 'Certains termes explicites hors catalogue reçoivent un statut et un poids. Le terme original sert à vérifier la mention dans le CV.'),
        ('Recherche sémantique', 'MiniLM multilingue classe les passages du CV par proximité avec des exigences métier non retrouvées. Un passage proposé apparaît dans le détail et dans l’export HTML.'),
        ('Calcul de couverture', 'Les confirmations documentaires rapportent 3, 2 ou 1 point selon la priorité. Une similarité de formulation issue du modèle indique une piste à vérifier.'),
    ], (0.26, 0.74))
    doc.heading('Exécution locale')
    doc.text('Le serveur Python traite les textes sur la boucle locale. MiniLM fonctionne sur processeur avec des poids installés localement. L’OCR français dépend de Windows et d’un moteur de rendu PDF, Poppler ou PyMuPDF. Les pages analysées par OCR sont signalées dans le bilan.')
    doc.text('Références techniques : <link href="https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2" color="#08796d">fiche MiniLM multilingue</link> et <link href="https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr.ocrengine" color="#08796d">documentation Windows.Media.Ocr</link>.', 9, color=MUTED)
    doc.finish()

    doc.start('Comparaison avec la version 1', 'Le moteur v1 est figé dans le dossier d’évaluation. Les deux versions sont exécutées sur les mêmes paires et annotations.')
    labels = {'challenge': 'Cas difficiles', 'reserve': 'Réserve de diagnostic', 'original': 'Jeu initial', 'confirmation': 'Confirmation finale'}
    rows = []
    for key in ('original', 'challenge', 'reserve', 'confirmation'):
        if key not in corpora:
            continue
        sample = corpora[key]
        old, new = sample['baseline_v1'], sample['current']
        rows.append((
            f"{labels[key]}<br/>{sample['pairs']} paires",
            f'{status(old)}<br/>{status(new)}',
            f"{pct(old['extraction']['combined']['f1'])}<br/>{pct(new['extraction']['combined']['f1'])}",
            f"{decimal(old['coverage']['mae_points'])}<br/>{decimal(new['coverage']['mae_points'])}",
            f'{false_matches(old)}<br/>{false_matches(new)}',
        ))
    doc.table(('Corpus', 'Statuts corrects', 'F1 extraction', 'Erreur score (pts)', 'Faux couverts'), rows, (0.24, 0.19, 0.18, 0.21, 0.18))
    doc.text('Chaque cellule présente la v1 sur la première ligne et la v2 sur la seconde. L’erreur de score est l’écart absolu moyen sur les paires dont les deux taux sont calculables.', size=10, color=MUTED)
    doc.heading('Protocole')
    doc.text('Le jeu initial vérifie les régressions. Les cas difficiles et la réserve ont servi à diagnostiquer des erreurs lors de l’amélioration. Les annotations ont été préparées par l’assistant de développement. Le JSON fournit les erreurs par paire, la confusion entre statuts et les cas où un score manque.')
    if 'confirmation' in corpora:
        doc.text('Le jeu de confirmation a été figé avant sa première exécution. Cette mesure a conduit à renforcer la vérification de la pratique personnelle pour les termes hors catalogue. Les résultats de la version finale restent des mesures de développement.')
    doc.callout('Reproduire la comparaison', 'Exécuter <b>python -m evaluation.compare_releases --output evaluation/comparison_v2.json</b>. Les mesures de statut et de score portent sur le moteur de règles et les preuves documentaires. MiniLM ajoute des passages consultables.')
    doc.finish()

    doc.start('Vérifications et limites', 'L’interface a été vérifiée avec un modèle chargé en local et un PDF de démonstration composé uniquement d’images.')
    doc.table(('Scénario', 'Résultat vérifié'), [
        ('PDF scanné', 'Le texte français est extrait en mémoire. Une alerte invite à relire les caractères reconnus et les extraits.'),
        ('Exigence hors catalogue', 'Le bilan montre le terme de l’offre, son statut et son poids. Le candidat peut retirer ou rétablir l’exigence.'),
        ('Similarité MiniLM', 'Un extrait de gestion budgétaire est proposé avec un libellé de vérification. Le score et le statut restent liés aux preuves du moteur.'),
        ('Bilan HTML', 'Les extraits source et le passage sémantique proposé restent consultables dans le bilan exporté.'),
    ], (0.30, 0.70))
    doc.heading('Limites du prototype')
    doc.text('Les reformulations libres et les offres peu structurées peuvent produire des omissions. Une mention de compétence reste une preuve textuelle à interpréter, notamment pour les listes d’outils, les qualifications et les usages collectifs. Les formulations avec plusieurs options reliées par « ou » peuvent nécessiter une correction du calcul.')
    doc.text('La lecture OCR dépend de la qualité du scan et est limitée à trois pages d’images par document. Le rapprochement MiniLM couvre une sélection de passages et sa pertinence doit être vérifiée dans le CV.')
    doc.text('Annexes : evaluation/README_v2.md et evaluation/comparison_v2.json.', 9, color=MUTED)
    doc.finish()
    doc.save()


if __name__ == '__main__':
    main()
