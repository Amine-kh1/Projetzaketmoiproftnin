"""Lecture en mémoire des CV et préparation du texte à analyser."""

import base64
import os
import re
import subprocess
import unicodedata
from io import BytesIO
from pathlib import Path, PurePath
from shutil import which
from threading import Lock
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_CV_CHARS = 40_000
MAX_OFFER_CHARS = 30_000
MAX_PDF_PAGES = 30
MAX_DOCX_XML_BYTES = 4 * 1024 * 1024
MAX_OCR_PAGES = 3
OCR_LONG_EDGE = 2400
_PYMUPDF_LOCK = Lock()
_COLUMN_GAP = re.compile(r'(?<=\S) {7,}(?=\S)')
_NEAR_COLUMN_GAP = re.compile(r'(?<=\S) {3,}(?=\S)')
_LAYOUT_WORD = re.compile(r'[^\W\d_]{2,}', re.UNICODE)
_PDF_PAGE_NUMBER = re.compile(r'^(?:page\s+)?\d{1,3}(?:\s*(?:/|sur)\s*\d{1,3})?$', re.I | re.M)
_PDF_GLYPH_PLACEHOLDER = re.compile(r'\(cid:\d+\)|[\ufffd\ue000-\uf8ff]')
_MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
_WORD_IMAGE_TAGS = {
    '{http://schemas.openxmlformats.org/drawingml/2006/main}blip',
    '{http://purl.oclc.org/ooxml/drawingml/main}blip',
    '{urn:schemas-microsoft-com:vml}imagedata',
}

# Windows PowerShell 5.1 exposes the WinRT OCR API. The raster enters via stdin;
# using a separate process keeps native objects and failures outside the server.
_WINDOWS_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] > $null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] > $null
[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] > $null
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Read-Result($operation, [type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
$language = [Windows.Globalization.Language]::new('fr')
$ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if ($null -eq $ocr) { exit 2 }
$data = [Convert]::FromBase64String([Console]::ReadLine())
$memory = [System.IO.MemoryStream]::new($data, $false)
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
$decoder = Read-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Read-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
try {
    $recognized = Read-Result ($ocr.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    foreach ($line in $recognized.Lines) { [Console]::WriteLine($line.Text) }
} finally {
    $bitmap.Dispose()
    $stream.Dispose()
    $memory.Dispose()
}
"""

WORD_NAMESPACES = (
    'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'http://purl.oclc.org/ooxml/wordprocessingml/main',
)
IDENTITY_LINE = re.compile(
    r"^[\s•\-]*(?:nom(?: complet)?|pr[ée]nom(?:s)?|nom et pr[ée]nom|"
    r"identit[ée]|[âa]ge|(?:date|lieu) de naissance|n[ée]e? le|sexe|genre|"
    r"nationalit[ée]|situation (?:familiale|matrimoniale)|adresse(?: personnelle| postale)?|"
    r"t[ée]l(?:[ée]phone)?\.?|portable|mobile|contact|courriel|e[ -]?mail|photo|linkedin)\s*[:：=–—]",
    re.IGNORECASE,
)
EMAIL = re.compile(r"\b[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b", re.IGNORECASE)
URL = re.compile(r"\b(?:https?://|www\.)[^\s<>]+", re.IGNORECASE)
PHONE = re.compile(r"(?<![\w+])\+?\d(?:[ .()\-\u00a0\u202f]*\d){8,14}(?!\w)")
MASKED = '[coordonnée masquée]'


class DocumentError(ValueError):
    """Texte ou document inutilisable, avec un message destiné à l'interface."""


def prepare_text(value: str) -> str:
    """Préserve les lignes et la graphie en filtrant les coordonnées détectées."""
    value = unicodedata.normalize('NFC', value).replace('\r\n', '\n').replace('\r', '\n')
    value = value.replace('\x0c', '\n').replace('\u00ad', '')
    value = ''.join(char for char in value if char in '\n\t' or not unicodedata.category(char).startswith('C'))
    lines = []
    for line in value.split('\n'):
        if IDENTITY_LINE.match(line):
            continue
        line = EMAIL.sub(MASKED, line)
        line = URL.sub(MASKED, line)
        line = PHONE.sub(MASKED, line)
        lines.append(line.strip())
    return '\n'.join(lines).strip()


def has_text(value: str) -> bool:
    return any(char.isalnum() for char in value.replace(MASKED, ''))


def _column_order(layout: str, original: str) -> str:
    """Découpe uniquement les lignes qui partagent une gouttière persistante."""
    if len(layout) > 2 * MAX_CV_CHARS:
        return original
    lines = [line.rstrip() for line in layout.splitlines() if line.strip()]
    if len(lines) < 4:
        return original
    width = max(map(len, lines))
    if not 40 <= width <= 300:
        return original

    support = [0] * width
    for line in lines:
        for gap in _COLUMN_GAP.finditer(line):
            left, right = line[:gap.start()], line[gap.end():]
            if len(_LAYOUT_WORD.findall(left)) < 2 or len(_LAYOUT_WORD.findall(right)) < 2:
                continue
            for position in range(gap.start() + 2, gap.end() - 1):
                support[position] += 1
    peak = max(support)
    if peak < max(3, len(lines) // 3):
        return original
    runs = re.finditer('1+', ''.join('1' if count == peak else '0' for count in support))
    gutter = max(runs, key=lambda run: run.end() - run.start())
    split = (gutter.start() + gutter.end()) // 2

    chunks, left_column, right_column = [], [], []
    for line in lines:
        column_split = split
        if len(line) > split and line[split - 1:split + 2].strip():
            # Les polices proportionnelles déplacent légèrement la coupure d'une ligne à l'autre.
            adjacent = [gap for gap in _NEAR_COLUMN_GAP.finditer(line) if gap.start() - 6 <= split <= gap.end() + 6]
            if not adjacent:
                chunks.extend('\n'.join(column) for column in (left_column, right_column) if column)
                left_column.clear()
                right_column.clear()
                chunks.append(line.strip())
                continue
            closest = min(adjacent, key=lambda gap: abs(gap.start() + gap.end() - 2 * split))
            column_split = (closest.start() + closest.end()) // 2
        left, right = line[:column_split].strip(), line[column_split:].strip()
        if left:
            left_column.append(left)
        if right:
            right_column.append(right)
    chunks.extend('\n'.join(column) for column in (left_column, right_column) if column)
    return '\n\n'.join(chunks)


def _pypdf_has_image(resources, depth: int = 0) -> bool:
    if not resources or depth >= 4:
        return False
    objects = resources.get_object().get('/XObject')
    if not objects:
        return False
    for reference in objects.get_object().values():
        item = reference.get_object()
        subtype = item.get('/Subtype')
        if subtype == '/Image' or (subtype == '/Form' and _pypdf_has_image(item.get('/Resources'), depth + 1)):
            return True
    return False


def _pypdf_text(page) -> str:
    content = page.extract_text() or ''
    if len(content) <= MAX_CV_CHARS and content.count('\n') >= 3:
        try:
            layout = page.extract_text(extraction_mode='layout', layout_mode_space_vertically=False)
        except Exception:
            return content
        return _column_order(layout or '', content)
    return content


def _pdf_text_quality(text: str) -> tuple[int, bool]:
    remaining, substitutions = _PDF_GLYPH_PLACEHOLDER.subn(' ', text)
    possible_letters = sum(char.isalnum() for char in remaining) + substitutions
    content = _PDF_PAGE_NUMBER.sub('', prepare_text(remaining)).replace(MASKED, '')
    alnum_count = sum(char.isalnum() for char in content)
    has_glyph_errors = substitutions >= 2 and substitutions * 5 >= possible_letters
    return alnum_count, has_glyph_errors


def _pypdf_pages(reader):
    from pypdf.errors import PdfReadError

    for page in reader.pages:
        content = _pypdf_text(page)
        alnum_count, needs_ocr = _pdf_text_quality(content)
        if not needs_ocr and alnum_count < 40:
            try:
                needs_ocr = _pypdf_has_image(page.get('/Resources'))
            except (AttributeError, ValueError, TypeError, KeyError, PdfReadError):
                pass
        yield content, needs_ocr


def _pymupdf_pages(document):
    for page in document:
        original = page.get_text('text')
        content = original
        if len(original) <= MAX_CV_CHARS and original.count('\n') >= 3:
            content = _column_order(page.get_text('text', sort=True), original)
        alnum_count, needs_ocr = _pdf_text_quality(content)
        if not needs_ocr and alnum_count < 40:
            needs_ocr = any(kind == 'fill-image' for kind, _bbox in page.get_bboxlog())
        yield content, needs_ocr


def _check_pdf_limits(encrypted: bool, page_count: int) -> None:
    if encrypted:
        raise DocumentError('Ce PDF est protégé. Utilisez une copie déverrouillée ou collez le texte du CV.')
    if page_count > MAX_PDF_PAGES:
        raise DocumentError(f'Le PDF dépasse la limite de {MAX_PDF_PAGES} pages.')


def _bounded_pages(pages) -> list[tuple[str, bool]]:
    result = []
    char_count = 0
    for text, needs_ocr in pages:
        char_count += len(text)
        if char_count > MAX_CV_CHARS:
            raise DocumentError('Le texte du CV dépasse la limite de 40 000 caractères.')
        result.append((text, needs_ocr))
    return result


def _read_pdf_pages(data: bytes) -> list[tuple[str, bool]]:
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            import pymupdf
        except ImportError:
            raise DocumentError('Le lecteur PDF est indisponible. Installez les dépendances du projet ou collez le texte.') from None
        # PyMuPDF is called only by one request at a time.
        with _PYMUPDF_LOCK, pymupdf.open(stream=data, filetype='pdf') as document:
            encrypted = document.needs_pass or document.is_encrypted or bool(document.metadata.get('encryption'))
            _check_pdf_limits(encrypted, document.page_count)
            return _bounded_pages(_pymupdf_pages(document))

    reader = PdfReader(BytesIO(data), strict=False)
    encrypted = reader.is_encrypted
    _check_pdf_limits(encrypted, 0 if encrypted else len(reader.pages))
    return _bounded_pages(_pypdf_pages(reader))


def _pipe_command(command, data: bytes, timeout: int) -> bytes:
    try:
        completed = subprocess.run(
            command, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=timeout, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except (OSError, subprocess.SubprocessError):
        return b''
    return completed.stdout


def _render_ocr_page(data: bytes, number: int) -> bytes:
    renderer = which('pdftoppm')
    if not renderer:
        bundled = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin/pdftoppm.exe'
        renderer = str(bundled) if bundled.is_file() else None
    if renderer:
        image = _pipe_command([
            renderer, '-q', '-f', str(number), '-l', str(number), '-singlefile',
            '-gray', '-png', '-scale-to', str(OCR_LONG_EDGE), '-',
        ], data, timeout=6)
        if image.startswith(b'\x89PNG\r\n\x1a\n'):
            return image

    try:
        import pymupdf
        with _PYMUPDF_LOCK, pymupdf.open(stream=data, filetype='pdf') as document:
            page = document[number - 1]
            ratio = min(OCR_LONG_EDGE / max(page.rect.width, page.rect.height), 5)
            return page.get_pixmap(matrix=pymupdf.Matrix(ratio, ratio), colorspace=pymupdf.csGRAY).tobytes('png')
    except (ImportError, RuntimeError, ValueError, IndexError, ZeroDivisionError):
        return b''


def _ocr_page(data: bytes, number: int) -> str:
    if os.name != 'nt':
        return ''
    powershell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not powershell.is_file():
        return ''
    image = _render_ocr_page(data, number)
    if not image or len(image) > 6 * 1024 * 1024:
        return ''
    script = base64.b64encode(_WINDOWS_OCR_SCRIPT.encode('utf-16-le')).decode('ascii')
    text = _pipe_command(
        [str(powershell), '-NoLogo', '-NoProfile', '-NonInteractive', '-EncodedCommand', script],
        base64.b64encode(image) + b'\n', timeout=8,
    )
    return text.decode('utf-8', errors='replace').strip()


def _read_pdf(data: bytes) -> tuple[str, list[str]]:
    if b'%PDF-' not in data[:1024]:
        raise DocumentError('Le fichier ne contient pas un document PDF valide.')

    try:
        extracted = _read_pdf_pages(data)
    except DocumentError:
        raise
    except Exception as exc:
        # Les erreurs de décodage PDF varient selon le filtre et la police.
        raise DocumentError('Le PDF est illisible. Vérifiez le fichier ou collez le texte du CV.') from exc

    pages, blank_pages, scanned_pages, incomplete_pages = [], [], [], []
    attempted_ocr = 0
    for number, (content, needs_ocr) in enumerate(extracted, 1):
        quality, has_glyph_errors = _pdf_text_quality(content)
        if needs_ocr:
            recognized = ''
            if attempted_ocr < MAX_OCR_PAGES:
                attempted_ocr += 1
                recognized = _ocr_page(data, number)
            recognized_quality, recognized_has_errors = _pdf_text_quality(recognized)
            threshold = max(16, quality if has_glyph_errors else 2 * quality)
            if not recognized_has_errors and recognized_quality >= threshold:
                content = recognized
                quality = recognized_quality
                scanned_pages.append(str(number))
            elif quality:
                incomplete_pages.append(str(number))
        if quality:
            pages.append(_PDF_GLYPH_PLACEHOLDER.sub(' ', content))
        else:
            blank_pages.append(str(number))
    if not pages:
        raise DocumentError('Aucun texte exploitable dans ce PDF. Si le document est scanné, collez son texte ou utilisez un PDF avec texte sélectionnable.')
    warnings = []
    if scanned_pages:
        warnings.append(f"OCR français utilisé pour les pages {', '.join(scanned_pages)}. Vérifiez les extraits, car certains caractères peuvent être mal reconnus.")
    if blank_pages:
        warnings.append(f"Pages PDF sans texte détecté ({', '.join(blank_pages)}). Vérifiez que le contenu utile a été lu.")
    if incomplete_pages:
        warnings.append(f"Texte potentiellement incomplet sur les pages {', '.join(incomplete_pages)}. Vérifiez les extraits ou collez le texte du CV.")
    return '\n\n'.join(pages), warnings


def _read_docx(data: bytes) -> tuple[str, list[str]]:
    try:
        with ZipFile(BytesIO(data)) as archive:
            document = archive.getinfo('word/document.xml')
            if document.file_size > MAX_DOCX_XML_BYTES:
                raise DocumentError('Le contenu XML du DOCX dépasse la limite de lecture.')
            xml = archive.read(document)
        encoding = 'utf-16' if xml.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
        decoded = xml.decode(encoding)
        if '\x00' in decoded or '<!DOCTYPE' in decoded.upper() or '<!ENTITY' in decoded.upper():
            raise DocumentError('Le DOCX contient une structure XML non prise en charge.')
        root = ElementTree.fromstring(decoded)
    except (BadZipFile, KeyError, RuntimeError, UnicodeError, ElementTree.ParseError, OSError) as exc:
        raise DocumentError('Le fichier ne contient pas un document Word DOCX lisible.') from exc

    for namespace in WORD_NAMESPACES:
        prefix = f'{{{namespace}}}'
        body = root.find(f'{prefix}body')
        if body is not None:
            content = '\n'.join(
                _paragraph_text(paragraph, prefix) for paragraph in _visible_word_nodes(body, prefix)
                if paragraph.tag == f'{prefix}p'
            )
            visible_count = sum(char.isalnum() for char in prepare_text(content).replace(MASKED, ''))
            if visible_count < 40 and any(element.tag in _WORD_IMAGE_TAGS for element in body.iter()):
                if not visible_count:
                    raise DocumentError('Ce DOCX contient des images mais aucun texte exploitable. Collez le texte du CV ou importez un PDF.')
                return content, ['Peu de texte a été lu dans ce DOCX. Si le CV est inséré sous forme d’image, collez son texte ou importez un PDF.']
            return content, []
    raise DocumentError('Le document Word ne contient pas de corps de texte lisible.')


def _paragraph_text(paragraph: ElementTree.Element, prefix: str) -> str:
    parts = []
    for element in _visible_word_nodes(paragraph, prefix, stop_at_paragraph=True):
        if element.tag == f'{prefix}t':
            parts.append(element.text or '')
        elif element.tag == f'{prefix}tab':
            parts.append('\t')
        elif element.tag in (f'{prefix}br', f'{prefix}cr'):
            parts.append('\n')
    return ''.join(parts)


def _visible_word_nodes(parent: ElementTree.Element, prefix: str, stop_at_paragraph: bool = False):
    stack = list(reversed(parent))
    while stack:
        node = stack.pop()
        if node.tag in (f'{prefix}del', f'{prefix}moveFrom'):
            continue
        if node.tag == f'{_MC}AlternateContent':
            # Word may provide the same textbox as both a modern drawing and a VML fallback.
            text_branch = next((branch for branch in node if next(branch.iter(f'{prefix}t'), None) is not None), None)
            if text_branch is not None:
                stack.append(text_branch)
            continue
        yield node
        if not (stop_at_paragraph and node.tag == f'{prefix}p'):
            stack.extend(reversed(node))


def extract_cv_file(name: str, data: bytes) -> tuple[str, list[str]]:
    """Extrait un PDF textuel ou un DOCX et renvoie le texte filtré et les alertes."""
    if not data:
        raise DocumentError('Le fichier est vide.')
    if len(data) > MAX_FILE_BYTES:
        raise DocumentError('Le fichier dépasse la limite de 8 Mio.')

    suffix = PurePath(name).suffix.lower()
    if suffix == '.pdf':
        value, warnings = _read_pdf(data)
    elif suffix == '.docx':
        value, warnings = _read_docx(data)
    else:
        raise DocumentError('Choisissez un fichier PDF ou DOCX, ou collez le texte du CV.')

    if len(value) > MAX_CV_CHARS:
        raise DocumentError('Le texte du CV dépasse la limite de 40 000 caractères.')
    value = prepare_text(value)
    if not has_text(value):
        raise DocumentError('Aucun texte exploitable dans le CV. Vous pouvez coller le texte directement.')
    return value, warnings
