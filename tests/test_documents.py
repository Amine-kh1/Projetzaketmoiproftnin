from importlib.util import find_spec
from io import BytesIO
import unittest
from xml.sax.saxutils import escape
from zipfile import ZipFile

from skillmatch.documents import DocumentError, extract_cv_file


WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
PACKAGE_NAMESPACE = "http://schemas.openxmlformats.org/package/2006"
OFFICE_NAMESPACE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def docx_bytes(*paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{escape(paragraph)}</w:t></w:r></w:p>" for paragraph in paragraphs)
    contents = (
        f'<Types xmlns="{PACKAGE_NAMESPACE}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{DOCX_MIME}"/>'
        '</Types>'
    )
    relationships = (
        f'<Relationships xmlns="{PACKAGE_NAMESPACE}/relationships">'
        f'<Relationship Id="rId1" Type="{OFFICE_NAMESPACE}/officeDocument" Target="word/document.xml"/>'
        '</Relationships>'
    )
    document = f'<w:document xmlns:w="{WORD_NAMESPACE}"><w:body>{body}</w:body></w:document>'
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", contents)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def pdf_bytes(*pages, password=None):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(width=595, height=842)
        if text is None:
            continue
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 50 750 Td ({text}) Tj ET".encode("ascii"))
        page.replace_contents(stream)
    if password:
        writer.encrypt(password)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class DocumentTests(unittest.TestCase):
    def test_docx_extracts_text_and_removes_labelled_contact(self):
        data = docx_bytes(
            "Contact : exemple.docker@example.test",
            "Projets universitaires avec Python et Git.",
            "Participation à la documentation technique et aux revues de code.",
        )
        text, warnings = extract_cv_file("candidature.DOCX", data)
        self.assertIn("Projets universitaires avec Python et Git.", text)
        self.assertIn("documentation technique", text)
        self.assertNotIn("example.test", text)
        self.assertIsInstance(warnings, list)

    def test_broken_or_unsupported_files_are_rejected(self):
        for filename, content in [("cv.docx", b"broken"), ("cv.pdf", b"not a pdf"), ("cv.txt", b"Plain text")]:
            with self.subTest(filename=filename), self.assertRaises(DocumentError):
                extract_cv_file(filename, content)

    def test_docx_without_text_is_rejected(self):
        with self.assertRaises(DocumentError):
            extract_cv_file("cv.docx", docx_bytes("   "))


@unittest.skipUnless(find_spec("pypdf"), "pypdf est nécessaire pour les tests d’import PDF")
class PdfTests(unittest.TestCase):
    def test_partial_pdf_keeps_text_and_reports_empty_page(self):
        data = pdf_bytes("Projet de fin d etudes : application Python et requetes SQL.", None)
        text, warnings = extract_cv_file("cv.pdf", data)
        self.assertIn("application Python et requetes SQL", text)
        self.assertTrue(warnings)

    def test_textless_and_protected_pdfs_are_rejected(self):
        for data in [pdf_bytes(None), pdf_bytes("Projet de fin d etudes en Python.", password="fictif")]:
            with self.subTest(length=len(data)), self.assertRaises(DocumentError):
                extract_cv_file("cv.pdf", data)
