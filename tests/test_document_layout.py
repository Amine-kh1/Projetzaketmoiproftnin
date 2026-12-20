from importlib.util import find_spec
from io import BytesIO
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from skillmatch.documents import DocumentError, extract_cv_file


HAS_PYPDF = find_spec('pypdf') is not None
HAS_PYMUPDF = find_spec('pymupdf') is not None
HAS_PIL = find_spec('PIL') is not None


def column_pdf():
    lines = [(50, 780, 'Curriculum vitae')]
    left = ['Competences techniques', 'Python et requetes SQL', 'Git et documentation technique', 'Tableaux de bord Power BI']
    right = ['Experience professionnelle', 'Application de suivi en Java', 'Revue de code en equipe', 'Deploiement avec Docker']
    for index, (first, second) in enumerate(zip(left, right)):
        y = 700 - index * 22
        lines.extend([(50, y, first), (248, y, second)])
    if not HAS_PYPDF:
        import pymupdf

        with pymupdf.open() as document:
            page = document.new_page(width=595, height=842)
            for x, y, text in lines:
                page.insert_text((x, 842 - y), text, fontsize=12)
            return document.tobytes()

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    font = DictionaryObject({
        NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
    })
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    commands = ' '.join(f'BT /F1 12 Tf {x} {y} Td ({text}) Tj ET' for x, y, text in lines)
    stream = DecodedStreamObject()
    stream.set_data(commands.encode('ascii'))
    page.replace_contents(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def raster_pdf(selectable_text=None):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new('RGB', (1240, 1754), 'white')
    draw = ImageDraw.Draw(image)
    path = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'Fonts/arial.ttf'
    font = ImageFont.truetype(str(path), 42) if path.is_file() else ImageFont.load_default()
    for row, line in enumerate([
        'Compétences techniques', 'Développement Python et requêtes SQL.',
        'Tableaux de bord sous Power BI.', 'Français C2 et anglais B2.', 'Courriel : exemple@example.test',
    ]):
        draw.text((120, 120 + row * 72), line, fill='black', font=font)
    buffer = BytesIO()
    image.save(buffer, 'PDF', resolution=150)
    if selectable_text and HAS_PYMUPDF:
        import pymupdf

        with pymupdf.open(stream=buffer.getvalue(), filetype='pdf') as document:
            document[0].insert_text((40, 40), selectable_text)
            return document.tobytes()
    if selectable_text:
        from pypdf import PdfReader, PdfWriter
        from tests.test_documents import pdf_bytes

        writer = PdfWriter(clone_from=buffer)
        writer.pages[0].merge_page(PdfReader(BytesIO(pdf_bytes(selectable_text))).pages[0])
        output = BytesIO()
        writer.write(output)
        return output.getvalue()
    return buffer.getvalue()


class DocumentLayoutTests(unittest.TestCase):
    @unittest.skipUnless(HAS_PYPDF or HAS_PYMUPDF, 'lecteur PDF requis')
    def test_pdf_columns_are_read_separately(self):
        text, warnings = extract_cv_file('colonnes.pdf', column_pdf())
        self.assertIn('Competences techniques\nPython et requetes SQL\nGit et documentation technique', text)
        self.assertIn('Tableaux de bord Power BI\n\nExperience professionnelle\nApplication de suivi en Java', text)
        self.assertEqual(warnings, [])

    @unittest.skipUnless(HAS_PIL and (HAS_PYPDF or HAS_PYMUPDF), 'Pillow et lecteur PDF requis pour le document fictif')
    def test_ocr_fallback_warns_and_masks_contact(self):
        with patch('skillmatch.documents._ocr_page', return_value='Projet Python et requêtes SQL.\nCourriel : exemple@example.test') as ocr:
            text, warnings = extract_cv_file('cv-scan.pdf', raster_pdf())
        self.assertEqual(ocr.call_args.args[1], 1)
        self.assertEqual(text, 'Projet Python et requêtes SQL.')
        self.assertIn('OCR français', warnings[0])

    @unittest.skipUnless(HAS_PIL and (HAS_PYPDF or HAS_PYMUPDF), 'Pillow et lecteur PDF requis pour le document fictif')
    def test_unrecognized_scan_invites_manual_input(self):
        with patch('skillmatch.documents._ocr_page', return_value=''):
            with self.assertRaisesRegex(DocumentError, 'Aucun texte exploitable'):
                extract_cv_file('cv-scan.pdf', raster_pdf())

    @unittest.skipUnless(HAS_PIL and (HAS_PYPDF or HAS_PYMUPDF), 'Pillow et lecteur PDF requis pour le document fictif')
    def test_raster_with_selectable_contact_still_triggers_ocr(self):
        data = raster_pdf('Courriel : candidat.fictif@example.test')
        with patch('skillmatch.documents._ocr_page', return_value='Projet Python et requêtes SQL.') as ocr:
            text, warnings = extract_cv_file('cv-scan.pdf', data)
        ocr.assert_called_once_with(data, 1)
        self.assertEqual(text, 'Projet Python et requêtes SQL.')
        self.assertIn('OCR français', warnings[0])

    @unittest.skipUnless(HAS_PIL and (HAS_PYPDF or HAS_PYMUPDF), 'Pillow et lecteur PDF requis pour le document fictif')
    def test_unavailable_ocr_does_not_silently_keep_only_title(self):
        data = raster_pdf('Curriculum vitae - Profil candidat')
        with patch('skillmatch.documents._ocr_page', return_value='') as ocr:
            text, warnings = extract_cv_file('cv-scan.pdf', data)
        ocr.assert_called_once_with(data, 1)
        self.assertEqual(text, 'Curriculum vitae - Profil candidat')
        self.assertIn('Texte potentiellement incomplet', warnings[0])

    def test_pdf_glyph_placeholders_are_neither_evidence_nor_words(self):
        with patch('skillmatch.documents._read_pdf_pages', return_value=[('Pyth(cid:186)on \ufffd\ufffd', True)]):
            with patch('skillmatch.documents._ocr_page', return_value=''):
                text, warnings = extract_cv_file('cv.pdf', b'%PDF-')
        self.assertEqual(text, 'Pyth on')
        self.assertIn('Texte potentiellement incomplet', warnings[0])

    def test_docx_with_only_visual_content_gets_actionable_error(self):
        xml = '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
               xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
          <w:body><w:p><w:r><w:drawing><a:blip/></w:drawing></w:r></w:p></w:body></w:document>'''
        output = BytesIO()
        with ZipFile(output, 'w') as archive:
            archive.writestr('word/document.xml', xml)
        with self.assertRaisesRegex(DocumentError, 'images mais aucun texte exploitable'):
            extract_cv_file('cv-image.docx', output.getvalue())

    @unittest.skipUnless(
        os.environ.get('SKILLMATCH_TEST_WINDOWS_OCR') == '1' and HAS_PIL and (HAS_PYPDF or HAS_PYMUPDF),
        'test opt-in avec OCR Windows français, moteur de rendu PDF et Pillow',
    )
    def test_windows_ocr_reads_french_image_only_pdf(self):
        text, warnings = extract_cv_file('cv-scan.pdf', raster_pdf())
        self.assertIn('Développement Python et requêtes SQL.', text)
        self.assertIn('Power BI', text)
        self.assertIn('Français C2 et anglais B2', text)
        self.assertNotIn('exemple@example.test', text)
        self.assertIn('OCR français', warnings[0])

    def test_docx_keeps_a_single_textbox_and_skips_superseded_revisions(self):
        xml = '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
               xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
          <w:body><w:p><w:r><w:t>Compétences actuelles</w:t></w:r>
            <w:r><w:drawing><mc:AlternateContent>
              <mc:Choice><w:txbxContent><w:p><w:r><w:t>Tableaux de bord Power BI</w:t></w:r></w:p></w:txbxContent></mc:Choice>
              <mc:Fallback><w:txbxContent><w:p><w:r><w:t>Tableaux de bord Power BI</w:t></w:r></w:p></w:txbxContent></mc:Fallback>
            </mc:AlternateContent></w:drawing></w:r></w:p>
            <w:p><w:moveFrom><w:r><w:t>Ancienne version Kubernetes</w:t></w:r></w:moveFrom>
              <w:moveTo><w:r><w:t>Déploiement Docker</w:t></w:r></w:moveTo></w:p>
          </w:body></w:document>'''
        output = BytesIO()
        with ZipFile(output, 'w') as archive:
            archive.writestr('word/document.xml', xml)
        text, warnings = extract_cv_file('colonnes.docx', output.getvalue())
        self.assertEqual(text, 'Compétences actuelles\nTableaux de bord Power BI\nDéploiement Docker')
        self.assertEqual(warnings, [])
