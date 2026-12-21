"""Profils synthétiques incomplets. Le barème est indépendant de l’extraction."""

import unittest

from skillmatch.engine import analyze, analyze_many


def points(result):
    return result['earned_weight'], result['total_weight'], result['score']


class PartialProfiles(unittest.TestCase):
    def test_range_is_one_requirement_and_study_options_are_not_extra_skills(self):
        offer = ('Profil\nBac+3/5 en finance ou contrôle de gestion.\n'
                 '3 à 5 ans d’expérience dans une fonction similaire.\nExcel.\nPower BI est un atout.')
        cv = 'Bac+3 en finance. Deux ans en contrôle de gestion. Excel.'
        first = analyze(cv, offer)
        self.assertEqual(len(first['requirements']), 4)
        self.assertEqual(points(first), (6, 10, 60))
        self.assertEqual(points(analyze(cv.replace('Deux ans', 'Quatre ans'), offer)), (9, 10, 90))

    def test_personal_administration_and_similar_post_are_separate(self):
        offer = ('Assistant RH\nProfil recherché\nAdministration du personnel et discrétion.\n'
                 'Une expérience dans un poste similaire serait souhaitable.\nMissions\n'
                 'Suivi des contrats de travail et des dossiers du personnel.')
        cv = ('J’ai travaillé comme assistant RH. J’ai assuré la gestion administrative du personnel '
              'et le suivi des contrats de travail. Mon responsable gérait les dossiers du personnel.')
        result = analyze(cv, offer)
        self.assertEqual(points(result), (6, 11, 55))
        role = next(r for r in result['requirements'] if r['id'] == 'experience_similaire')
        self.assertEqual((role['weight'], role['cv_evidence']['term']), (1, 'assistant RH'))
        for title in ('assistant', 'développeur', 'technicien réseau'):
            with self.subTest(title=title):
                self.assertEqual(points(analyze(cv.replace('assistant RH', title), offer)), (5, 11, 45))

    def test_participating_as_a_recipient_does_not_validate_hr_administration(self):
        offer = 'Profil\nMédecine du travail, accidents du travail et gestion des formations.'
        cv = ('J’ai bénéficié de la médecine du travail. J’ai été victime de deux accidents du travail.\n'
              'J’ai suivi des formations de secourisme.')
        result = analyze(cv, offer)
        self.assertEqual(points(result), (0, 9, 0))
        self.assertTrue(all(r['status'] == 'uncertain' for r in result['requirements']))
        self.assertEqual(analyze('J’ai organisé les formations des salariés.', offer)['earned_weight'], 3)

    def test_level_two_support_still_requires_experience(self):
        offer = ('Missions\nTraiter les incidents. Documenter les interventions. Mise en production.\n'
                 'Profil\nFormation supérieure. Expérience confirmée sur un périmètre similaire.\n'
                 'Sens du service et anglais technique.')
        cv = ('Bac+2. J’ai traité les incidents et documenté les interventions. '
              'Mon tuteur assurait les mises en production. Anglais débutant.')
        self.assertEqual(points(analyze(cv, offer)), (7, 18, 39))
        self.assertEqual(points(analyze(cv.replace('débutant', 'technique'), offer)), (10, 18, 56))

    def test_incident_resolution_and_tickets_are_distinct(self):
        offer = ('Support informatique. Tickets d’assistance. Résoudre les problèmes.\n'
                 'Compétences : méthodes agiles et Linux.\nExpérience : un an minimum')
        cv = 'Huit mois en support informatique. Gestion des tickets sous Linux.'
        original = analyze(cv, offer)
        one_year = analyze(cv.replace('Huit', 'Douze'), offer)
        self.assertEqual(points(original), (6, 13, 46))
        self.assertEqual(points(one_year), (9, 13, 69))
        self.assertEqual(original['requirements'][0]['status'], 'uncertain')
        self.assertIn('8 mois', original['requirements'][0]['reason'])
        self.assertEqual(analyze_many(cv, [offer, 'Linux.'])[0], original)

    def test_drawing_aliases_do_not_multiply_points(self):
        offer = ('Missions\nCréer les dessins techniques et les plans techniques. '
                 'Contrôler la conformité des plans. Modélisation de structures avec AutoCAD.')
        cv = ('J’ai élaboré des plans techniques. J’ai vérifié la conformité des plans. '
              'J’ai observé la modélisation de structures. Je n’ai jamais utilisé AutoCAD.')
        self.assertEqual(points(analyze(cv, offer)), (4, 8, 50))
        self.assertEqual(points(analyze(cv + ' J’ai utilisé AutoCAD.', offer)), (6, 8, 75))
        self.assertEqual(analyze('Je n’ai jamais dessiné de plans techniques.', offer)['earned_weight'], 0)

    def test_financial_reporting_does_not_prove_erp_configuration(self):
        offer = ('Reporting financier. Clôtures mensuelles. Analyser les écarts. '
                 'Suivi des CAPEX. SAP. Paramétrage des articles sur un ERP.')
        cv = ('J’ai réalisé le reporting dans SAP et analysé les écarts. '
              'Je n’ai jamais participé aux clôtures mensuelles. '
              'J’ai assisté à une démonstration du paramétrage ERP.')
        self.assertEqual(points(analyze(cv, offer)), (6, 12, 50))
        self.assertEqual(points(analyze(cv + ' Suivi des dépenses d’investissement.', offer)), (8, 12, 67))

    def test_dashboard_and_tool_in_one_task_are_not_counted_twice(self):
        result = analyze('Excel.', 'Missions\nProduire des tableaux de bord avec Excel.')
        self.assertEqual([r['id'] for r in result['requirements']], ['excel'])
        separate = analyze('Excel.', 'Missions\nTableaux de bord de performance.\nUtiliser Excel.')
        self.assertEqual(points(separate), (2, 4, 50))
