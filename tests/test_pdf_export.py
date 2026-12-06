import pymupdf

from graph.pdf_export import markdown_to_pdf


def test_turkish_text_and_markdown():
    markdown = (
        "# Araştırma\n\nİ ı Ş ş Ğ ğ Ü ü Ö ö Ç ç\n\n## Özet\n\n- **Bulgu** [4]\n\n"
        "| A | B |\n|---|---|\n| Veri | Sonuç |"
    )
    with pymupdf.open(stream=markdown_to_pdf(markdown), filetype="pdf") as doc:
        text = doc[0].get_text()
        for value in ("Araştırma", "İ ı Ş ş Ğ ğ Ü ü Ö ö Ç ç", "Özet", "Bulgu [4]", "Veri", "Sonuç"):
            assert value in text


def test_source_links_and_nonconsecutive_numbers():
    markdown = (
        "# Rapor\n\nBulgu [4], [7].\n\n## Kaynaklar\n\n"
        "4. [Birinci](https://example.org/a)\n7. [İkinci](https://example.org/b)"
    )
    with pymupdf.open(stream=markdown_to_pdf(markdown), filetype="pdf") as doc:
        text = doc[0].get_text()
        assert "4. Birinci" in text
        assert "7. İkinci" in text
        assert {link["uri"] for link in doc[0].get_links()} == {"https://example.org/a", "https://example.org/b"}


def test_long_report_paginates():
    markdown = "# Rapor\n\n" + "\n\n".join(f"Paragraf {i}: " + "Araştırma sonucu. " * 20 for i in range(100))
    with pymupdf.open(stream=markdown_to_pdf(markdown), filetype="pdf") as doc:
        assert len(doc) > 1
        text = "\n".join(page.get_text() for page in doc)
        assert "Paragraf 99" in text
        assert " ".join(text.split()).count("Araştırma sonucu.") == 2000


def test_no_remote_images_or_unsafe_links():
    markdown = "![Görsel](https://example.org/image.png)\n\n[Dosya](file:///secret)\n\n<img src='file:///secret'>"
    with pymupdf.open(stream=markdown_to_pdf(markdown), filetype="pdf") as doc:
        assert "Görsel" in doc[0].get_text()
        assert not doc[0].get_links()
        assert not doc[0].get_images()


def test_empty_markdown():
    with pymupdf.open(stream=markdown_to_pdf("  "), filetype="pdf") as doc:
        assert "Rapor boş." in doc[0].get_text()
