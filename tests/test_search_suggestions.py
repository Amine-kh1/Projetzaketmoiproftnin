import unittest

from skillmatch.search_suggestions import suggest_search_terms


class SearchSuggestionTests(unittest.TestCase):
    def test_prioritizes_the_declared_role_and_caps_unique_searchable_terms(self):
        cv = (
            "Nom : Exemple\n"
            "Data analyst junior chez Société Fictive\n"
            "Compétences : Python 3, requêtes SQL, Power BI et Excel.\n"
            "J’ai utilisé Python et Git pour automatiser le reporting."
        )
        self.assertEqual(suggest_search_terms(cv), ['Analyste de données', 'Python', 'SQL', 'Power BI', 'Excel'])

    def test_learning_third_party_negation_and_contacts_stay_out(self):
        cv = (
            "Prénom : Java\nContact : sql.docker@example.test\nhttps://example.test/Python\n"
            "Nom de l’employeur : Salesforce\nMon tuteur a utilisé Kubernetes.\n"
            "Je ne maîtrise pas AWS.\nJe souhaite apprendre SQL.\n"
            "Objectifs d’apprentissage\nDocker\nExpérience professionnelle\n"
            "J’ai configuré Linux chez Salesforce."
        )
        self.assertEqual(suggest_search_terms(cv), ['Linux'])

    def test_role_specialty_and_no_arbitrary_text(self):
        self.assertEqual(suggest_search_terms("Développeuse Java — Entreprise Exemple"), ['Développeur', 'Java'])
        for cv in ('', 'Camille Exemple\nCasablanca', 'Références : Data analyst',
                   'Aucune expérience en Java', 'R', 'Stage recherché en Python'):
            with self.subTest(cv=cv):
                self.assertEqual(suggest_search_terms(cv), [])

    def test_safe_skills_survive_unknown_list_entries_without_guessing_an_occupation(self):
        self.assertEqual(suggest_search_terms('Compétences : LangChain, Python, SQL'), ['Python', 'SQL'])
        self.assertEqual(suggest_search_terms('Outils\nVS Code, Python, Git'), ['Python', 'Git'])
        self.assertEqual(suggest_search_terms('Outils\nMon service a testé Docker, SQL et Python.'), [])
        self.assertEqual(suggest_search_terms('Outils\nK8s, FictiSoft Pro et Git'),
                         ['Kubernetes', 'Git'])
        self.assertEqual(suggest_search_terms('J’ai réalisé le rapprochement bancaire.'),
                         ['Rapprochement bancaire'])

    def test_lists_in_employer_or_role_target_context_do_not_supply_skills(self):
        cv = (
            'Poste recherché\nDéveloppeur Java\n'
            'Expériences\nMon service a testé Docker, SQL et Python.\n'
            'Compétences : Git | Linux\nJ’ai géré des tickets chez Salesforce.'
        )
        self.assertEqual(suggest_search_terms(cv), ['Git', 'Linux'])
