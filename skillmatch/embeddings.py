"""Recherche locale de passages à relire avec Sentence-BERT MiniLM."""

import logging
import os
import re
import threading
from importlib.util import find_spec
from pathlib import Path


MODEL_ID = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
ONNX_MODEL = 'onnx/model.onnx'
MAX_PASSAGES = 48
MAX_QUERIES = 18
MIN_SIMILARITY = 0.55
_PASSAGE_BREAK = re.compile(r'\n+|(?<=[.!?;])\s+')
_CATEGORIES = {'Technique', 'Métier', 'Transversale', 'Méthode'}


def _model_directories(directory):
    if directory:
        return [Path(directory).expanduser()]

    hub_cache = os.environ.get('HF_HUB_CACHE')
    hf_home = Path(os.environ.get('HF_HOME', Path.home() / '.cache' / 'huggingface'))
    hub = Path(hub_cache) if hub_cache else hf_home / 'hub'
    cache = hub / f"models--{MODEL_ID.replace('/', '--')}"
    try:
        snapshots = sorted((cache / 'snapshots').iterdir())
    except OSError:
        return []
    try:
        current = (cache / 'refs' / 'main').read_text(encoding='utf-8').strip()
    except (OSError, UnicodeError):
        return snapshots
    # Les identifiants de révision ne donnent pas leur ordre chronologique.
    return sorted(snapshots, key=lambda path: path.name != current)


def _model_candidates(directory):
    snapshots = _model_directories(directory)
    engines = (
        ('ONNX', ('onnxruntime', 'tokenizers', 'numpy'), ('tokenizer.json', ONNX_MODEL)),
        ('PyTorch', ('torch', 'transformers'), ('tokenizer.json', 'config.json', 'model.safetensors')),
    )
    for engine, packages, files in engines:
        if not all(find_spec(package) is not None for package in packages):
            continue
        for snapshot in snapshots:
            if all((snapshot / name).is_file() for name in files):
                yield engine, snapshot


def _passages(cv):
    result = []
    seen = set()
    for raw in _PASSAGE_BREAK.split(cv):
        passage = ' '.join(raw.split()).lstrip('•*-–— ')
        if len(passage) < 25 or len(passage.split()) < 4:
            continue
        if len(passage) > 360:
            passage = passage[:360].rsplit(' ', 1)[0] or passage[:360]
        if passage not in seen:
            result.append(passage)
            seen.add(passage)
        if len(result) == MAX_PASSAGES:
            break
    return result


class SemanticSearch:
    """Charge les poids locaux en arrière-plan. Les preuves et le score restent indépendants."""

    def __init__(self, directory=None):
        self._candidates = list(_model_candidates(directory))
        self.directory = self._candidates[0][1] if self._candidates else None
        self.state = 'loading' if self._candidates else 'unavailable'
        self._lock = threading.Lock()

    def start(self):
        if self.state == 'loading':
            threading.Thread(target=self.load, daemon=True, name='skillmatch-minilm').start()

    def load(self):
        with self._lock:
            if self.state != 'loading':
                return
            for engine, directory in self._candidates:
                self.directory = directory
                try:
                    if engine == 'ONNX':
                        self._load_onnx(directory / ONNX_MODEL)
                    else:
                        self._load_torch()
                except Exception as exc:
                    logging.getLogger(__name__).warning('Impossible de charger MiniLM avec %s : %s', engine, exc)
                    continue
                self.state = 'ready'
                return
            self.state = 'unavailable'

    def _load_torch(self):
        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(min(2, os.cpu_count() or 1))
        options = {'local_files_only': True, 'trust_remote_code': False}
        self._tokenizer = AutoTokenizer.from_pretrained(self.directory, **options)
        self._model = AutoModel.from_pretrained(self.directory, use_safetensors=True, **options).eval()
        self._torch = torch
        self._vectors = self._torch_vectors

    def _load_onnx(self, path):
        import numpy
        import onnxruntime
        from tokenizers import Tokenizer

        self._tokenizer = Tokenizer.from_file(str(self.directory / 'tokenizer.json'))
        self._tokenizer.enable_truncation(max_length=128)
        self._tokenizer.enable_padding(pad_token='<pad>', pad_id=self._tokenizer.token_to_id('<pad>'))
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = min(2, os.cpu_count() or 1)
        session = onnxruntime.InferenceSession(str(path), options, providers=['CPUExecutionProvider'])
        inputs = {entry.name for entry in session.get_inputs()}
        if not {'input_ids', 'attention_mask'} <= inputs <= {'input_ids', 'attention_mask', 'token_type_ids'}:
            raise ValueError('Entrées du modèle ONNX incompatibles avec MiniLM.')
        if 'last_hidden_state' not in {entry.name for entry in session.get_outputs()}:
            raise ValueError('Sortie du modèle ONNX incompatible avec MiniLM.')
        self._session = session
        self._input_names = inputs
        self._numpy = numpy
        self._vectors = self._onnx_vectors

    def _torch_vectors(self, texts):
        tensors = []
        with self._torch.inference_mode():
            for start in range(0, len(texts), 12):
                inputs = self._tokenizer(
                    texts[start:start + 12], padding=True, truncation=True, max_length=128, return_tensors='pt',
                )
                words = self._model(**inputs).last_hidden_state
                weights = inputs['attention_mask'].unsqueeze(-1)
                vectors = (words * weights).sum(dim=1) / weights.sum(dim=1).clamp(min=1)
                tensors.append(self._torch.nn.functional.normalize(vectors, dim=1))
        return self._torch.cat(tensors).numpy()

    def _onnx_vectors(self, texts):
        numpy = self._numpy
        batches = []
        for start in range(0, len(texts), 12):
            encodings = self._tokenizer.encode_batch(texts[start:start + 12])
            inputs = {
                'input_ids': numpy.array([entry.ids for entry in encodings], dtype=numpy.int64),
                'attention_mask': numpy.array([entry.attention_mask for entry in encodings], dtype=numpy.int64),
                'token_type_ids': numpy.array([entry.type_ids for entry in encodings], dtype=numpy.int64),
            }
            words, = self._session.run(['last_hidden_state'], {name: inputs[name] for name in self._input_names})
            weights = inputs['attention_mask'][..., None].astype(words.dtype)
            vectors = (words * weights).sum(axis=1) / weights.sum(axis=1).clip(1, None)
            batches.append(vectors / numpy.linalg.norm(vectors, axis=1, keepdims=True).clip(1e-12, None))
        return numpy.concatenate(batches)

    def enrich(self, cv, analysis):
        """Associe au plus un passage exact du CV à chaque exigence métier non retrouvée."""
        status = {'state': self.state, 'hints': 0}
        analysis['semantic'] = status
        if status['state'] != 'ready':
            return

        queries = [item for item in analysis['requirements'] if item['status'] == 'missing' and 'review' not in item
                   and item['category'] in _CATEGORIES][:MAX_QUERIES]
        passages = _passages(cv)
        if not queries or not passages:
            return
        try:
            with self._lock:
                vectors = self._vectors([item['name'] for item in queries] + passages)
                similarities = vectors[:len(queries)] @ vectors[len(queries):].T
                scores = similarities.max(axis=1)
                indexes = similarities.argmax(axis=1)
        except Exception:
            status['state'] = 'unavailable'
            return
        for item, similarity, index in zip(queries, scores.tolist(), indexes.tolist()):
            if similarity >= MIN_SIMILARITY:
                item['semantic_hint'] = {'excerpt': passages[index], 'method': 'minilm'}
                status['hints'] += 1
