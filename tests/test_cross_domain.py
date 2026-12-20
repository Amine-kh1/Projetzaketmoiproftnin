"""Scénarios fictifs sans appel réseau et sans texte d'annonce téléchargé."""

import unittest

from skillmatch.engine import analyze, analyze_many


def statuses(cv, offer):
    return {r['id']: r['status'] for r in analyze(cv, offer)['requirements']}


class DomainTests(unittest.TestCase):
    def test_administrative_fields_and_application_instructions(self):
        offer = ('Profil recherché\nPython obligatoire.\nVille : Rabat\nEntreprise : Java Studio\n'
                 'Pays\nMaroc\nContrat : CDI\nSalaire : 9000 DH\nAtouts\nGit.\n'
                 'Informations sur le poste\nDate souhaitée\nNon définie\nLocalisation\nTanger\nExcel.')
        result = analyze('Compétences : Python.', offer)
        self.assertEqual([r['id'] for r in result['requirements']], ['python', 'git'])
        self.assertEqual(result['score'], 75)

    def test_inline_sections_and_new_profile_after_an_informational_section(self):
        offer = ('À PROPOS Notre entreprise développe en Java.\nVOS MISSIONS Gérer les factures clients.\n'
                 'VOTRE PROFIL Logiciels comptables exigés.\nPOUR CANDIDATER Envoyez un fichier Word.')
        result = analyze('Je traite les factures clients. Logiciels comptables.', offer)
        self.assertEqual({r['id']: r['weight'] for r in result['requirements']},
                         {'facturation': 2, 'logiciels_comptables': 3})

    def test_accounting_negations_and_third_parties(self):
        offer = ('Profil\nÉcritures comptables, rapprochements bancaires, clôture comptable, '
                 'logiciels comptables et facturation.')
        cv = ('Je n’ai jamais saisi les écritures comptables. '
              'Les rapprochements bancaires étaient gérés par ma responsable. '
              'J’ai observé la clôture comptable. Je n’ai jamais utilisé de logiciels comptables. '
              'Les factures clients étaient traitées par ma collègue.')
        result = analyze(cv, offer)
        self.assertEqual(len(result['requirements']), 5)
        self.assertEqual([r['status'] for r in result['requirements']], ['uncertain'] * 5)
        self.assertEqual(result['earned_weight'], 0)

    def test_warehouse_operations_and_inventory(self):
        offer = ('Missions\nCoordonner la réception, le stockage et l’expédition.\n'
                 'Gérer les stocks. Organiser le transport. Négocier avec les fournisseurs.')
        cv = ('J’ai supervisé la réception des marchandises, le stockage et l’expédition. '
              'J’ai organisé le transport et négocié avec les transporteurs. Gestion des stocks.')
        result = analyze(cv, offer)
        self.assertEqual({r['id'] for r in result['requirements']},
                         {'operations_entrepot', 'gestion_stocks', 'gestion_transport', 'negociation'})
        self.assertEqual(result['score'], 100)
        self.assertEqual(analyze('Mon responsable assurait la gestion des stocks.', offer)['score'], 0)

    def test_marketing_parenthesis_does_not_reprioritize_campaign(self):
        offer = ('Missions\nCampagnes Google Ads et Meta Ads (suivi du ROAS souhaité).\n'
                 'Profil\nAds Manager et créativité.\nEmploi par mots-clés :\nSociété\nFirme XYZ')
        cv = ('J’ai simplement observé les campagnes Google Ads et Meta Ads. '
              'J’ai consulté un rapport sur le ROAS. Je n’ai jamais utilisé Ads Manager.\n'
              'Objectifs : créativité.')
        result = analyze(cv, offer)
        self.assertEqual({r['id']: r['weight'] for r in result['requirements']}, {
            'google_ads': 2, 'meta_ads': 2, 'publicite_en_ligne': 2, 'roas': 1, 'ads_manager': 3, 'creativite': 3,
        })
        self.assertEqual(result['earned_weight'], 0)

    def test_job_requirements_are_not_evidence_and_reset_at_experience(self):
        cv = ('Java et Docker figurent dans les prérequis du poste que je vise.\n'
              'Objectifs professionnels\nOracle, Maven et Jenkins.\nExpériences\n'
              'J’ai livré une application avec Spring Boot. Mon tuteur effectuait les tests unitaires.')
        result = statuses(cv, 'Profil\nJava, Docker, Oracle, Maven, Jenkins, Spring Boot et tests unitaires.')
        self.assertEqual({k for k, v in result.items() if v == 'matched'}, {'spring_boot'})
        self.assertEqual(len(result), 7)

    def test_frameworks_protocols_and_mixed_test_types(self):
        offer = ('Missions\nTests unitaires et d’intégration. Documentation technique.\n'
                 'Profil\nJava/J2EE, API REST/SOAP, Hibernate, Spring Webflow, EJB3 et WebSphere.')
        cv = ('J’ai automatisé les tests unitaires et les tests d’intégration. '
              'J’ai rédigé la documentation technique. '
              'Compétences : Java, JEE, API REST, SOAP, Hibernate, Spring Web Flow, EJB et WebSphere.')
        result = analyze(cv, offer)
        self.assertEqual({r['id'] for r in result['requirements']}, {
            'java', 'jee', 'api_rest', 'soap', 'hibernate', 'spring_webflow', 'ejb', 'websphere',
            'tests_unitaires', 'tests_integration', 'documentation_technique',
        })
        self.assertEqual(result['score'], 100)


class QualificationTests(unittest.TestCase):
    def test_degree_ranges_preserve_one_weight(self):
        for levels, cv in [('Bac+2 ou Bac+3', 'Bac+2'), ('Bac+2/Bac+3', 'Bac+3'),
                           ('Bac+4/5', 'Bac+5'), ('Bac+3 à Bac+5', 'Bac+4')]:
            with self.subTest(levels=levels):
                offer = f'Profil\nFormation {levels} en gestion, comptabilité ou finance.\nExcel.'
                result = analyze(cv + ' en gestion.', offer)
                self.assertEqual((result['earned_weight'], result['total_weight']), (3, 6))
                group, = [r for r in result['requirements'] if 'alternatives' in r]
                self.assertEqual(group['offer_evidence']['term'], levels)
                self.assertEqual(analyze('Je vise un ' + cv, offer)['score'], 0)

    def test_incomplete_diplomas_cannot_validate_a_claim(self):
        for cv in ('Je vise un Bac+3 en comptabilité.', 'Je prépare un Bac+3 en comptabilité.',
                   'Je n’ai pas obtenu mon Bac+3 en comptabilité.', 'Bac+3 non obtenu.'):
            with self.subTest(cv=cv):
                self.assertEqual(analyze(cv, 'Profil\nBac+3 et comptabilité.')['score'], 0)

    def test_general_duration_is_not_a_free_term_or_unrelated_experience(self):
        offer = 'Missions\nGestion des stocks.\nProfil\nExpérience confirmée de 5 ans.'
        for cv, score in [('Sept ans en gestion des stocks.', 100),
                          ('Un an en gestion des stocks.', 40),
                          ('Dix ans en Java. Gestion des stocks.', 40)]:
            with self.subTest(cv=cv):
                result = analyze(cv, offer)
                self.assertEqual({r['id'] for r in result['requirements']},
                                 {'experience_professionnelle', 'gestion_stocks'})
                self.assertEqual(result['score'], score)

    def test_specific_duration_wins_over_repeated_tool_mention(self):
        offer = 'Expérience : minimum 3 ans dans le développement Java.\nProfil\nMaîtrise de Java.'
        self.assertEqual(analyze('Un an de pratique de Java.', offer)['score'], 0)
        self.assertEqual(analyze('Cinq ans de développement Java.', offer)['score'], 100)

    def test_separate_durations_and_professional_language_levels(self):
        offers = ['Profil\n7 ans en logistique, dont 3 ans en encadrement opérationnel.',
                  'Profil\nFrançais et anglais professionnels.']
        cv = 'Huit ans en logistique et un an en encadrement opérationnel. Français. Anglais professionnel.'
        results = analyze_many(cv, offers)
        self.assertEqual([r['score'] for r in results], [50, 50])
        self.assertEqual(results, [analyze(cv, offer) for offer in offers])
