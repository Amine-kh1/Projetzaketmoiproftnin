import unittest

from skillmatch.engine import analyze


class EnglishSectionTests(unittest.TestCase):
    def test_profile_heading_ends_company_introduction(self):
        for heading in ("What we’re looking for", "What we are looking for", "Your skills"):
            with self.subTest(heading=heading):
                offer = f"About us\nExcel\n{heading}\nPython\nBenefits\nSQL"
                result = analyze("Compétences : Python", offer)
                self.assertEqual([(r["id"], r["weight"]) for r in result["requirements"]], [("python", 2)])

    def test_role_requirements_and_employer_information(self):
        offer = (
            "About us\nOur finance team uses Excel.\n"
            "Required qualifications\n• Build reports with SQL.\n"
            "Preferred qualifications\nPython\nBenefits\nFree German classes."
        )
        result = analyze("Compétences : SQL.", offer)
        requirements = {r["id"]: r for r in result["requirements"]}
        self.assertEqual({key: item["weight"] for key, item in requirements.items()}, {"sql": 3, "python": 1})
        self.assertEqual(result["score"], 75)
        self.assertIn(requirements["sql"]["offer_evidence"]["excerpt"], offer)
        self.assertEqual(result["sections"][-1]["text"], "Free German classes.")

    def test_inline_headings_and_neutral_skills(self):
        result = analyze("Compétences : Python, Git et SQL.", (
            "Minimum Qualifications: SQL\nResponsibilities: Manage Linux servers.\n"
            "Nice-to-Have: Python\nTechnical skills: Git\n"
            "Compensation & Benefits: Free German classes."
        ))
        self.assertEqual({r["id"]: r["priority"] for r in result["requirements"]}, {
            "sql": "required", "linux": "standard", "python": "preferred", "git": "standard",
        })

    def test_waivers_do_not_leak_into_required_items(self):
        result = analyze("Projets : Python et SQL.", (
            "Requirements\nNo previous Docker or Git experience is required.\n"
            "Java is not needed, but build reports using SQL.\n"
            "We don’t require prior Python experience.\n"
            "Outstanding Customer Focus\nWork in the APAC timezone\n"
            "Preferred qualifications\nExcel"
        ))
        self.assertEqual({r["id"] for r in result["requirements"]}, {"sql", "excel"})
