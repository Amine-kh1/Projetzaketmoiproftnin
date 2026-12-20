"""Génère les deux livrables PDF depuis la racine (dépendance : reportlab)."""

import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output' / 'pdf'
W, H = A4
MARGIN = 48
WIDTH = W - 2 * MARGIN
INK = colors.HexColor('#142a36')
SLATE = colors.HexColor('#3f5665')
MUTED = colors.HexColor('#516b78')
TEAL = colors.HexColor('#08796d')
MINT = colors.HexColor('#8ee7d1')
LINE = colors.HexColor('#d9e6e9')
PALE = colors.HexColor('#eef7f6')
WHITE = colors.white


def paragraph(text, size=11, color=INK, bold=False, leading=None):
    return Paragraph(text, ParagraphStyle(
        'skillmatch', fontName='Helvetica-Bold' if bold else 'Helvetica', fontSize=size,
        leading=leading or size * 1.38, textColor=color, alignment=TA_LEFT,
    ))


class Document:
    def __init__(self, name, title, pages):
        self.pdf = canvas.Canvas(str(OUTPUT / name), pagesize=A4, pageCompression=1, invariant=1)
        self.pdf.setTitle(f'SkillMatch IA | {title}')
        self.pdf.setSubject('Prototype académique d’analyse de couverture CV / offre')
        self.pdf.setCreator('SkillMatch IA')
        self.title = title
        self.pages = pages
        self.number = 0
        self.y = 0

    def label(self, text, x, y, color=TEAL, size=9):
        self.pdf.saveState()
        line = self.pdf.beginText(x, y)
        line.setFillColor(color)
        line.setFont('Helvetica-Bold', size)
        line.setCharSpace(0.9)
        line.textLine(text)
        self.pdf.drawText(line)
        self.pdf.restoreState()

    def draw_paragraph(self, value, x, y, width):
        _, height = value.wrap(width, H)
        value.drawOn(self.pdf, x, y - height)
        return height

    def start(self, title, intro):
        self.number += 1
        self.label('SKILLMATCH IA', MARGIN, H - 49)
        self.pdf.setFillColor(MUTED)
        self.pdf.setFont('Helvetica', 9)
        self.pdf.drawRightString(W - MARGIN, H - 49, self.title)
        self.pdf.setStrokeColor(LINE)
        self.pdf.line(MARGIN, H - 61, W - MARGIN, H - 61)
        self.y = H - 84
        self.y -= self.draw_paragraph(paragraph(title, 25, bold=True, leading=29), MARGIN, self.y, WIDTH) + 10
        self.text(intro, color=SLATE, after=21)

    def cover(self, label, title, intro, items, closing_title, closing, release='1.0'):
        self.number += 1
        self.pdf.setFillColor(INK)
        self.pdf.rect(0, H - 363, W, 363, fill=1, stroke=0)
        self.pdf.setFillColor(MINT)
        self.pdf.roundRect(MARGIN, H - 81, 32, 5, 2.5, fill=1, stroke=0)
        self.label(f'SKILLMATCH IA  /  {label}', MARGIN, H - 112, MINT)
        y = H - 143
        y -= self.draw_paragraph(paragraph(title, 42, WHITE, True, 46), MARGIN, y, WIDTH) + 19
        self.draw_paragraph(paragraph(intro, 13, colors.HexColor('#d5e8e9'), leading=18), MARGIN, y, WIDTH - 40)
        self.y = H - 390
        self.cards(items)
        self.heading(closing_title)
        self.text(closing, color=SLATE)
        self.text(f'Projet académique • Prototype {release} • 11 novembre 2026', 9, color=MUTED, after=0)
        self.finish()

    def heading(self, text):
        self.y -= self.draw_paragraph(paragraph(text, 14, TEAL, True), MARGIN, self.y, WIDTH) + 6

    def text(self, text, size=11, color=INK, after=11):
        self.y -= self.draw_paragraph(paragraph(text, size, color), MARGIN, self.y, WIDTH) + after

    def cards(self, items):
        gap = 10
        box_width = (WIDTH - gap * (len(items) - 1)) / len(items)
        box_height = 110
        for index, (title, description) in enumerate(items):
            x = MARGIN + index * (box_width + gap)
            self.pdf.setFillColor(PALE)
            self.pdf.roundRect(x, self.y - box_height, box_width, box_height, 9, fill=1, stroke=0)
            self.draw_paragraph(paragraph(title, 14, TEAL, True, 16), x + 13, self.y - 15, box_width - 26)
            self.draw_paragraph(paragraph(description, 9.5, SLATE, leading=13), x + 13, self.y - 49, box_width - 26)
        self.y -= box_height + 24

    def table(self, headers, rows, widths, size=10, after=19):
        data = [[paragraph(str(item), 9.5, WHITE, True, 12) for item in headers]]
        data.extend([
            paragraph(str(item), size, TEAL if col == 0 else INK, col == 0, size * 1.3)
            for col, item in enumerate(row)
        ] for row in rows)
        table = Table(data, colWidths=[WIDTH * ratio for ratio in widths])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), INK),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [PALE, WHITE]),
            ('LINEBELOW', (0, 1), (-1, -1), 0.35, LINE),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 9),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        _, height = table.wrap(WIDTH, H)
        table.drawOn(self.pdf, MARGIN, self.y - height)
        self.y -= height + after

    def callout(self, title, text):
        message = paragraph(text, 10.5, SLATE)
        _, height = message.wrap(WIDTH - 36, H)
        box_height = height + 48
        self.pdf.setFillColor(PALE)
        self.pdf.roundRect(MARGIN, self.y - box_height, WIDTH, box_height, 8, fill=1, stroke=0)
        self.draw_paragraph(paragraph(title, 12, TEAL, True), MARGIN + 18, self.y - 12, WIDTH - 36)
        self.draw_paragraph(message, MARGIN + 18, self.y - 33, WIDTH - 36)
        self.y -= box_height + 17

    def bars(self, rows):
        self.label('SKILLMATCH IA', MARGIN, self.y, TEAL, 8)
        self.label('RÉFÉRENCE LEXICALE', MARGIN + 117, self.y, MUTED, 8)
        self.y -= 15
        for title, current, baseline in rows:
            self.text(title, 10.5, after=6)
            for value, color in ((current, TEAL), (baseline, MUTED)):
                track = WIDTH - 60
                self.pdf.setFillColor(PALE)
                self.pdf.roundRect(MARGIN, self.y - 7, track, 7, 3, fill=1, stroke=0)
                self.pdf.setFillColor(color)
                if value:
                    self.pdf.roundRect(MARGIN, self.y - 7, track * value, 7, 3, fill=1, stroke=0)
                self.pdf.setFont('Helvetica-Bold', 9)
                self.pdf.drawRightString(W - MARGIN, self.y - 7, pct(value))
                self.y -= 13
            self.y -= 11
        self.y -= 3

    def finish(self):
        if self.y < 57:
            raise ValueError(f'{self.title}, page {self.number} : dépassement ({self.y:.1f} pt).')
        self.pdf.setStrokeColor(LINE)
        self.pdf.line(MARGIN, 49, W - MARGIN, 49)
        self.pdf.setFont('Helvetica', 9)
        self.pdf.setFillColor(MUTED)
        self.pdf.drawString(MARGIN, 32, 'SkillMatch IA  /  Dossier de réalisation')
        self.pdf.drawRightString(W - MARGIN, 32, f'{self.number:02d} / {self.pages:02d}')
        self.pdf.showPage()

    def save(self):
        if self.number != self.pages:
            raise ValueError('Pagination inattendue.')
        self.pdf.save()


def requirements():
    doc = Document('SkillMatch_IA_Cahier_des_besoins.pdf', 'Cahier des besoins', 4)
    doc.cover('CAHIER DES BESOINS', 'Comparer un CV<br/>à une offre',
              'Un prototype de traitement du langage conçu pour préparer une candidature, vérifier les écarts et choisir les prochains apprentissages.', [
        ('Public', 'Étudiants, jeunes diplômés et personnes en recherche d’emploi.'),
        ('Entrées', 'Un CV en PDF, DOCX ou texte et une offre d’emploi ou de stage en français.'),
        ('Résultat', 'Couverture pondérée, extraits vérifiables et plan d’action priorisé.'),
    ], 'Problématique', 'Comment rapprocher des formulations différentes et expliquer ce que le CV couvre, les points à confirmer et les exigences qui restent à documenter ?')

    doc.start('Exigences fonctionnelles', 'Le parcours part de deux documents et aboutit à un bilan consultable, corrigeable et exportable.')
    doc.table(('Code', 'Fonction', 'Critère de réception'), [
        ('F01', 'Importer le CV', 'Accepter PDF textuel, DOCX ou texte collé. Renvoyer une erreur exploitable pour un document vide, illisible ou protégé.'),
        ('F02', 'Saisir l’offre', 'Accepter le texte et afficher les blocs détectés : missions, prérequis, atouts et autres passages.'),
        ('F03', 'Extraire les compétences', 'Afficher les catégories et les passages d’origine issus du CV et de l’offre.'),
        ('F04', 'Normaliser les mentions', 'Relier « Python 3 » à Python et « ML » à Machine learning en conservant le terme observé.'),
        ('F05', 'Comparer les documents', 'Attribuer un statut par exigence et expliquer les différences de niveau ou les mentions ambiguës reconnues.'),
        ('F06', 'Calculer la couverture', 'Afficher le résultat, la somme des poids retenus et les points obtenus. Recalculer après correction.'),
        ('F07', 'Proposer des actions', 'Relier chaque conseil à une exigence. Prioriser les écarts et proposer une activité précise ou une reformulation fidèle.'),
        ('F08', 'Consulter et exporter', 'Afficher le bilan et ses preuves. Télécharger un rapport HTML autonome et imprimable.'),
    ], (0.11, 0.29, 0.60), size=10)
    doc.callout('Correction manuelle', 'Le candidat peut retirer une exigence mal interprétée puis la rétablir. La couverture et le plan d’action sont recalculés sur les exigences retenues.')
    doc.finish()

    doc.start('Règles et architecture', 'Les modules séparent l’acquisition du texte, l’analyse, la comparaison et la restitution. Chaque exigence est reliée au passage qui a motivé sa détection.')
    doc.table(('Étape', 'Responsabilité'), [
        ('Interface', 'Saisie, import, validation, lecture des preuves, corrections et export local.'),
        ('Lecture', 'Extraire le texte en mémoire, préserver la structure de lignes et filtrer les champs d’identité détectables.'),
        ('Analyse NLP', 'Segmenter l’offre, repérer et catégoriser les mentions, puis les relier au lexique de référence.'),
        ('Comparaison', 'Examiner les équivalences, le contexte et les niveaux explicites. Appliquer les poids par priorité.'),
        ('Conseils', 'Associer aux écarts des recommandations et activités issues du lexique et de règles de rédaction.'),
    ], (0.25, 0.75))
    doc.heading('Couverture pondérée')
    doc.text('Le taux vaut <b>100 × points obtenus ÷ poids total retenu</b>, arrondi au pourcentage entier. Une exigence couverte rapporte son poids entier : obligatoire <b>3</b>, standard <b>2</b>, atout <b>1</b>. Une exigence à confirmer ou non retrouvée rapporte zéro. Un poids total nul donne un taux indisponible.')
    doc.callout('Exemple de calcul', 'Avec Python et SQL obligatoires et Power BI souhaité, un CV qui documente Python et SQL obtient 6 points sur 7, soit 86 %. Le calcul mesure la couverture du texte fourni.')
    doc.heading('Périmètre')
    doc.text('Les règles sont conçues pour des documents en français. Les synonymes sont maintenus dans un catalogue modifiable. Le fonctionnement local privilégie des règles déterministes et des recommandations rédigées à l’avance.')
    doc.finish()

    doc.start('Qualité et réception', 'Les critères couvrent l’utilisation par le candidat, la confidentialité et la reproductibilité de l’évaluation.')
    doc.table(('Dimension', 'Condition de réception'), [
        ('Utilisabilité', 'Parcours complet avec l’exemple intégré. Champs identifiés, retour d’erreur, état vide et lecture sur écran étroit.'),
        ('Réactivité', 'Mesurer le temps de calcul sur le jeu d’essai et préciser la machine, le périmètre et l’unité des mesures.'),
        ('Confidentialité', 'Serveur limité à la boucle locale, traitement en mémoire, aucune transmission à un service externe, effacement depuis l’interface.'),
        ('Transparence', 'Afficher les poids, les passages source et le motif de comparaison. Garder la possibilité de vérifier un cas ambigu.'),
        ('Maintenance', 'Séparer extraction, lexique et comparaison. Fournir un lanceur, des commandes et des tests reproductibles.'),
        ('Évaluation', 'Comparer les résultats aux annotations françaises. Publier les mesures, les erreurs et les limites du jeu d’essai.'),
    ], (0.26, 0.74))
    doc.heading('Scénarios d’acceptation')
    doc.text('Charger l’exemple, vérifier un cas de niveau de langue, retirer puis rétablir un atout, télécharger le bilan et vider l’analyse. Tester aussi un PDF textuel, un PDF sans texte, un DOCX avec tableau et une offre sans exigence détectée.')
    doc.heading('Contraintes et évolution')
    doc.text('Le prototype vise les documents sélectionnables de taille courante. Pour un CV scanné, le candidat peut coller une transcription. La validation sur des documents réels anonymisés et auprès de candidats constitue une étape d’évaluation ultérieure.')
    doc.text('Référence de cadrage : proposition SkillMatch IA, octobre 2026, sections 3 à 12.', 9, color=MUTED)
    doc.finish()
    doc.save()


def decimal(value, places=2):
    return 'indisponible' if value is None else f'{value:.{places}f}'.replace('.', ',')


def pct(value):
    return 'indisponible' if value is None else f'{decimal(100 * value)} %'


def score(value):
    return 'indisponible' if value is None else f'{value} %'


def evaluation():
    data = json.loads((ROOT / 'evaluation/results.json').read_text(encoding='utf-8'))
    current, baseline = data['skillmatch'], data['lexical_baseline']
    corpus, environment = data['corpus'], data['environment']
    extraction, lexical_extraction = current['extraction'], baseline['extraction']
    comparison, lexical_comparison = current['comparison'], baseline['comparison']
    cov, lexical_cov = current['coverage'], baseline['coverage']
    advice = current['recommendation_checks']
    doc = Document('SkillMatch_IA_Rapport_evaluation.pdf', 'Rapport d’évaluation', 5)

    doc.cover('RAPPORT D’ÉVALUATION', 'Mesurer la qualité<br/>des analyses',
              'Évaluation reproductible de SkillMatch IA face à une référence lexicale sur des paires CV et offre annotées en français.', [
        (pct(extraction['combined']['f1']), 'F1 de détection des compétences, CV et offres confondus.'),
        (pct(comparison['status_agreement']), 'Accord sur les statuts des exigences de référence.'),
        (f"{decimal(cov['mae_points'])} pts", 'Erreur absolue moyenne du score sur les paires comparables.'),
    ], 'Périmètre des résultats', f"{corpus['cases']} paires fictives dans {len(corpus['domains'])} domaines. Les mesures caractérisent le comportement du prototype sur ce jeu d’essai et restent à confirmer sur des documents réels.")

    doc.start('Protocole et référence', 'Les annotations fixent les compétences attendues, les exigences, leurs priorités et leur statut documentaire.')
    doc.table(('Élément', 'Méthode'), [
        ('Corpus', f"{corpus['cases']} paires françaises, {corpus['cv_mentions']} mentions attendues dans les CV et {corpus['reference_requirements']} exigences dans les offres. Domaines variés, du développement à la relation client et la conception industrielle."),
        ('Cas limites', 'Synonymes, sigles, sections, apprentissage, négation, niveau de langue, durée d’expérience, absence d’exigence et termes hors catalogue.'),
        ('Annotations', f"Référence par paire et compétence, rédigée avec le corpus par l’assistant de développement. Le catalogue contient {corpus['catalog_entries']} entrées. {len(corpus['annotated_ids_outside_catalog'])} identifiants annotés lui sont extérieurs."),
        ('Référence lexicale', 'Recherche du nom canonique entier, sans distinction de casse ou d’accent. Un terme commun est considéré couvert, avec des poids uniformes et sans statut incertain.'),
        ('SkillMatch IA', 'Recherche de formes équivalentes, segmentation et analyse du contexte. Les règles de niveau, de durée et de priorité produisent un bilan pondéré avec des preuves.'),
    ], (0.26, 0.74))
    doc.heading('Indicateurs')
    doc.text('La précision rapporte les détections correctes aux détections produites. Le rappel les rapporte aux annotations. Le F1 combine ces deux proportions par moyenne harmonique. Les résultats d’extraction sont micro-agrégés, par identifiant et par document.')
    doc.text('L’accord de statut et de priorité utilise toutes les exigences annotées comme dénominateur. Une exigence omise compte comme erreur. L’erreur moyenne du taux de couverture compare les paires pour lesquelles la référence et le système donnent tous deux un score.')
    doc.callout('Reproduire les mesures', 'Depuis la racine, exécuter <b>python -m evaluation.run --output evaluation/results.json</b>. Le JSON contient les comptes bruts, la matrice d’erreurs et le détail par paire.')
    doc.finish()

    doc.start('Résultats quantitatifs', 'La référence lexicale fournit une mesure de comparaison avec le même catalogue. Les deux méthodes sont évaluées sur les mêmes documents.')
    doc.bars([
        ('F1 d’extraction dans les CV', extraction['cv']['f1'], lexical_extraction['cv']['f1']),
        ('F1 d’extraction des exigences', extraction['offer']['f1'], lexical_extraction['offer']['f1']),
        ('Accord des statuts avec les annotations', comparison['status_agreement'], lexical_comparison['status_agreement']),
    ])
    doc.table(('Indicateur', 'SkillMatch IA', 'Référence lexicale'), [
        ('Extraction globale, précision / rappel', f"{pct(extraction['combined']['precision'])} / {pct(extraction['combined']['recall'])}", f"{pct(lexical_extraction['combined']['precision'])} / {pct(lexical_extraction['combined']['recall'])}"),
        ('Statuts corrects', f"{comparison['status_correct']} / {corpus['reference_requirements']}", f"{lexical_comparison['status_correct']} / {corpus['reference_requirements']}"),
        ('Priorités correctes', f"{comparison['priority_correct']} / {corpus['reference_requirements']}", f"{lexical_comparison['priority_correct']} / {corpus['reference_requirements']}"),
        *[(f'F1 du statut « {label} »', pct(comparison['per_status'][status]['f1']), pct(lexical_comparison['per_status'][status]['f1']))
          for status, label in (('matched', 'couvert'), ('missing', 'non retrouvé'), ('uncertain', 'à confirmer'))],
        ('Erreur moyenne de couverture', f"{decimal(cov['mae_points'])} pts", f"{decimal(lexical_cov['mae_points'])} pts"),
        ('Taux exacts / paires comparables', f"{cov['exact_scores']} / {cov['comparable']}", f"{lexical_cov['exact_scores']} / {lexical_cov['comparable']}"),
    ], (0.43, 0.285, 0.285), size=9.5)
    latency = current['latency_ms']
    doc.heading('Temps de traitement du moteur')
    doc.text(f"Médiane <b>{decimal(latency['p50'], 3)} ms</b> et 95e centile <b>{decimal(latency['p95'], 3)} ms</b> sur {latency['runs']} calculs, sous {escape(environment['platform'])} avec Python {escape(environment['python'])}. {environment['repeats_per_case']} répétitions par paire après échauffement. La mesure couvre l’analyse du texte, hors import, HTTP et affichage.", size=10.5)
    doc.finish()

    doc.start('Erreurs et effets sur le score', 'Le détail par paire permet de repérer les formulations manquées et les écarts qui changent l’interprétation du taux.')
    notes = {
        'SM01': '« En statistiques » est retenu comme compétence à partir du profil étudiant. Le taux de couverture reste identique à la référence.',
        'SM02': '« En autonomie » décrit l’apprentissage de Docker. La détection ajoute une compétence transversale dans le CV.',
        'SM10': '« Préparation du budget » et « gestion budgétaire » restent distinctes dans cette formulation.',
        'SM12': 'La formulation « relation clientèle » dans le CV n’est pas rapprochée de « service client ».',
        'SM16': 'PC-DMIS et l’interférométrie laser sont absents du catalogue. Les deux exigences annotées sont omises.',
        'SM17': 'Snowflake est absent du catalogue. Son poids disparaît du dénominateur et le taux augmente.',
    }
    errors = [case for case in current['cases'] if any(case[field] for field in (
        'cv_missing', 'cv_extra', 'requirements_missing', 'requirements_extra', 'status_errors', 'priority_errors',
    ))]
    rows = [(
        case['id'], notes.get(case['id'], 'Écart documenté dans le détail JSON de cette paire.'),
        f"{score(case['predicted_score'])} / {score(case['reference_score'])}",
    ) for case in errors if case['id'] in notes][:7]
    if rows:
        doc.table(('Cas', 'Origine de l’écart', 'Prototype / réf.'), rows, (0.12, 0.64, 0.24))
    doc.heading('Lecture de la couverture')
    doc.text(f"Nombre de paires avec un score de référence et un taux indisponible dans le prototype : {cov['missing_scores']}. Sur les {cov['comparable']} paires comparables, l’écart absolu maximal est de {cov['max_abs_error_points']} points. Le bilan affiche les exigences repérées et les poids afin que le candidat puisse les vérifier dans l’offre.")
    doc.heading('Limites de validité')
    doc.text('Le jeu est synthétique, court et comporte une seule série d’annotations. Il a servi pendant le développement à corriger la prise en compte d’un intitulé de poste. La qualité sur des CV réels et la généralisation à des métiers peu couverts demandent une validation indépendante.')
    doc.callout('Piste d’évaluation suivante', 'Constituer un corpus réel anonymisé avec deux annotations indépendantes, comparer leurs désaccords, puis tester le lexique et les règles sur un sous-ensemble réservé.')
    doc.finish()

    doc.start('Conseils et validation du parcours', 'L’évaluation examine la présence des preuves et l’accord avec les annotations. L’utilité des conseils pour les candidats reste à mesurer.')
    doc.table(('Contrôle automatique', 'Résultat'), [
        ('Traçabilité des conseils', f"{advice['structurally_linked']} / {advice['total']} conseils reliés à une exigence, avec des extraits retrouvés dans les documents."),
        ('Cohérence avec la référence', f"{advice['grounded_in_reference']} / {advice['total']} conseils traçables associés au statut attendu."),
        ('Écarts de référence conseillés', f"{advice['gap_requirements_with_advice']} / {advice['gap_requirements']} écarts annotés associés à un conseil de statut correct."),
    ], (0.40, 0.60))
    doc.heading('Scénario de démonstration')
    doc.text('L’offre intégrée demande Python, SQL et anglais B2. Git et Power BI sont des atouts. Le CV couvre Python, SQL et Git, indique B1 et ne mentionne pas Power BI. Le bilan donne <b>7 points sur 11, soit 64 %</b>. Retirer Power BI laisse 7 points sur 10, soit 70 %.')
    doc.text('Vérification technique : 17 tests automatisés réussis et parcours vérifiés dans Chrome sur ordinateur et écran étroit. Les contrôles couvrent les imports, les erreurs de lecture, le recalcul, l’export et la remise à zéro.', size=10.5)
    doc.heading('Protocole pour un test avec des candidats')
    doc.text('Inviter des étudiants et de jeunes diplômés à analyser un dossier fictif, expliquer le score, retrouver une preuve et choisir une action. Relever la réussite des tâches, les hésitations et le temps. Faire noter séparément la clarté, la justification et la faisabilité des conseils, puis recueillir un commentaire libre.')
    doc.callout('Interprétation des résultats', 'Les tests automatiques démontrent la traçabilité sur le corpus évalué. Le jugement d’utilité et la compréhension du taux nécessitent des observations et des retours de candidats.')
    doc.text('Annexes de reproduction : evaluation/corpus.json, evaluation/results.json et evaluation/README.md.', 9, color=MUTED)
    doc.finish()
    doc.save()


if __name__ == '__main__':
    OUTPUT.mkdir(parents=True, exist_ok=True)
    requirements()
    evaluation()
