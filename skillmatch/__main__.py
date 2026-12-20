"""Lancement avec python -m skillmatch."""

import argparse
import os
from pathlib import Path
import socket
import threading
import webbrowser

from .server import SkillMatchServer, silence_pdf_diagnostics
from . import __version__


def _load_job_key() -> None:
    if os.environ.get('SERPAPI_API_KEY'):
        return
    config = Path('.env')
    if not config.is_file():
        return
    for line in config.read_text(encoding='utf-8-sig').splitlines():
        key, separator, value = line.partition('=')
        if separator and key.strip() == 'SERPAPI_API_KEY':
            value = value.strip().strip('"').strip("'")
            if value:
                os.environ['SERPAPI_API_KEY'] = value
            return


def _announce(port: int, backend: str, open_browser: bool) -> None:
    url = f'http://127.0.0.1:{port}/'
    print(f'SkillMatch IA est disponible à cette adresse : {url} ({backend})', flush=True)
    print('Appuyez sur Ctrl+C pour arrêter le serveur.', flush=True)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()


def main() -> None:
    parser = argparse.ArgumentParser(description='Ouvre le prototype local SkillMatch IA.')
    parser.add_argument('--version', action='version', version=f'SkillMatch IA {__version__}')
    parser.add_argument('--port', type=int, default=8765, help='Port local, 8765 par défaut')
    parser.add_argument('--open', action='store_true', help='Ouvrir l’interface dans le navigateur')
    parser.add_argument('--semantic', action='store_true', help='Chercher des passages proches avec MiniLM installé localement')
    parser.add_argument('--semantic-auto', action='store_true',
                        help='Activer MiniLM si le modèle et ses dépendances sont déjà installés')
    parser.add_argument('--model-dir', help='Dossier local des poids MiniLM, si différent du cache Hugging Face')
    parser.add_argument('--backend', choices=('auto', 'fastapi', 'legacy'), default='auto',
                        help='Serveur HTTP. Le mode auto sélectionne FastAPI si ses dépendances sont disponibles.')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('Le port doit être compris entre 0 et 65535.')

    silence_pdf_diagnostics()
    _load_job_key()
    semantic_search = None
    if args.semantic or args.model_dir or args.semantic_auto:
        from .embeddings import SemanticSearch

        semantic_search = SemanticSearch(args.model_dir)
        if not (args.semantic or args.model_dir) and semantic_search.state == 'unavailable':
            semantic_search = None

    if args.backend != 'legacy':
        try:
            import uvicorn
            from .asgi import create_app

            app = create_app(semantic_search)
        except ImportError:
            if args.backend == 'fastapi':
                parser.exit(1, 'Installez les dépendances FastAPI avec pip install -r requirements-api.txt.\n')
        else:
            if semantic_search is not None and semantic_search.state == 'loading':
                print('Chargement du modèle sémantique local…', flush=True)
                semantic_search.load()
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
                try:
                    listener.bind(('127.0.0.1', args.port))
                    listener.listen()
                except OSError:
                    parser.exit(1, 'Impossible de démarrer le serveur local. Essayez un autre port avec --port.\n')
                config = uvicorn.Config(app, host='127.0.0.1', port=listener.getsockname()[1],
                                        access_log=False, proxy_headers=False, server_header=False, log_level='warning')
                _announce(config.port, 'FastAPI', args.open)
                try:
                    uvicorn.Server(config).run(sockets=[listener])
                except KeyboardInterrupt:
                    pass
            return

    try:
        server = SkillMatchServer(args.port, semantic_search=semantic_search)
    except OSError:
        parser.exit(1, 'Impossible de démarrer le serveur local. Essayez un autre port avec --port.\n')
    with server:
        if semantic_search is not None:
            semantic_search.start()
        _announce(server.server_port, 'HTTP standard', args.open)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
