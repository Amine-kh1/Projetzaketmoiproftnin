from importlib.util import find_spec
import unittest

from skillmatch.server import _analysis_payload


@unittest.skipUnless(find_spec('cryptography'), 'Les contextes FastAPI nécessitent cryptography.')
class ContextParityTests(unittest.TestCase):
    def test_excluded_alternative_and_skill_keep_identical_order(self):
        from skillmatch.analysis_context import AnalysisContextCodec

        codec = AnalysisContextCodec()
        documents = {
            'cv_text': 'J’ai analysé les mesures avec R, puis versionné les scripts avec Git.',
            'offer_text': 'Prérequis : Python ou R.\nAtout : Git.',
        }
        initial = _analysis_payload({**documents, 'reuse_analysis': True}, context_codec=codec)
        excluded = [item['id'] for item in initial['analysis']['requirements']]
        fresh = _analysis_payload({**documents, 'excluded': excluded})
        reused = _analysis_payload({'context_token': initial['context_token'], 'excluded': excluded}, context_codec=codec)

        self.assertEqual(len(fresh['analysis']['excluded_requirements']), 2)
        self.assertEqual(fresh, reused)
