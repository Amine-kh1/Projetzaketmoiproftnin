import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from skillmatch.embeddings import MODEL_ID, ONNX_MODEL, SemanticSearch


class LocalModelTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.cache = Path(temporary.name) / f"models--{MODEL_ID.replace('/', '--')}"
        environment = patch.dict(os.environ, {'HF_HUB_CACHE': temporary.name})
        environment.start()
        self.addCleanup(environment.stop)

    def snapshot(self, revision, *files):
        root = self.cache / 'snapshots' / revision
        for name in ('tokenizer.json', *files):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        return root

    @patch('skillmatch.embeddings.find_spec')
    def test_current_onnx_snapshot_precedes_other_revisions_and_torch(self, find_spec):
        self.snapshot('aaa', ONNX_MODEL)
        current = self.snapshot('bbb', ONNX_MODEL)
        self.snapshot('ccc', 'config.json', 'model.safetensors')
        (self.cache / 'refs').mkdir()
        (self.cache / 'refs' / 'main').write_text('bbb\n', encoding='utf-8')
        with patch.object(SemanticSearch, '_load_onnx') as load:
            search = SemanticSearch()
            search.load()
        load.assert_called_once_with(current / ONNX_MODEL)
        self.assertEqual(search.state, 'ready')

    @patch('skillmatch.embeddings.find_spec')
    def test_damaged_export_falls_back_to_another_complete_snapshot(self, find_spec):
        self.snapshot('onnx', ONNX_MODEL)
        pytorch = self.snapshot('torch', 'config.json', 'model.safetensors')
        with (
            patch.object(SemanticSearch, '_load_onnx', side_effect=RuntimeError('export illisible')),
            patch.object(SemanticSearch, '_load_torch') as load,
            self.assertLogs('skillmatch.embeddings', level='WARNING'),
        ):
            search = SemanticSearch()
            search.load()
        load.assert_called_once_with()
        self.assertEqual(search.directory, pytorch)
        self.assertEqual(search.state, 'ready')

    def test_explicit_directory_never_uses_other_cached_weights(self):
        incomplete = self.snapshot('partial', 'model.safetensors')
        self.snapshot('complete', ONNX_MODEL)
        with patch('skillmatch.embeddings.find_spec'):
            self.assertEqual(SemanticSearch(incomplete).state, 'unavailable')

    def test_missing_runtime_does_not_hide_compatible_model(self):
        self.snapshot('onnx', ONNX_MODEL)
        pytorch = self.snapshot('torch', 'config.json', 'model.safetensors')
        packages = {'torch': True, 'transformers': True}
        with patch('skillmatch.embeddings.find_spec', side_effect=packages.get):
            self.assertEqual(SemanticSearch().directory, pytorch)
        with patch('skillmatch.embeddings.find_spec', return_value=None):
            self.assertEqual(SemanticSearch().state, 'unavailable')
