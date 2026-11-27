"""Uji aplikasi dengan server HTTP lokal dan Chromium."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app


class BrowserIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=os.environ.get("LEMBARLENSA_CHROMIUM"))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = create_app(Path(directory.name) / "notes.sqlite3")
        self.server = make_server("127.0.0.1", 0, self.app, threaded=True)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        self.context = self.browser.new_context(accept_downloads=True, viewport={"width": 1366, "height": 768})
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.goto(self.url)
        expect(self.page.locator("#demo")).to_be_enabled()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def load_demo(self):
        self.page.locator("#demo").click()
        expect(self.page.locator("#photo-count")).to_have_text("5 / 36")
        expect(self.page.locator(".paper-cell")).to_have_count(4)
        self.page.wait_for_function("Array.from(document.querySelectorAll('.paper-image')).every(i => i.naturalWidth > 0)")

    def capture(self, filename):
        target = os.environ.get("LEMBARLENSA_SCREENSHOTS")
        if target:
            self.page.mouse.move(2, 2)
            self.page.screenshot(path=Path(target) / filename, type="jpeg", quality=87, animations="disabled")

    def test_photo_edit_page_navigation_export_and_reload(self):
        expect(self.page.locator("#export")).to_be_disabled()
        self.capture("kosong.jpg")
        self.load_demo()
        expect(self.page.locator("#export")).to_be_enabled()
        self.capture("desktop.jpg")
        self.page.get_by_role("button", name="Halaman berikutnya").click()
        expect(self.page.locator("#page-counter")).to_have_text("Halaman 2 / 2")
        expect(self.page.locator(".paper-caption")).to_have_text("05. Catatan serah terima")
        self.page.get_by_role("button", name="Halaman sebelumnya").click()
        self.page.locator(".pick").nth(1).press("Enter")
        self.page.get_by_label("Keterangan foto terpilih").fill("Pemeriksaan panel")
        self.page.locator("#save-caption").click()
        expect(self.page.locator(".paper-caption").nth(1)).to_have_text("Pemeriksaan panel")
        self.page.locator("#up").click()
        expect(self.page.locator(".paper-caption").first).to_have_text("Pemeriksaan panel")
        self.page.get_by_label("Judul PDF").fill("Dokumentasi lab")
        self.page.get_by_label("Susunan per halaman").select_option("3")
        self.page.locator("#save-settings").click()
        expect(self.page.locator("#heading")).to_have_text("Dokumentasi lab")
        expect(self.page.locator("#page-counter")).to_have_text("Halaman 1 / 1")
        with self.page.expect_download() as saved:
            self.page.locator("#export").click()
        self.assertEqual(saved.value.suggested_filename, "lembarlensa.pdf")
        page = PdfReader(saved.value.path()).pages[0]
        self.assertIn("Dokumentasi lab", page.extract_text())
        self.assertLess(page.extract_text().index("Pemeriksaan panel"), page.extract_text().index("Sketsa topologi"))
        self.page.reload()
        expect(self.page.locator(".paper-caption").first).to_have_text("Pemeriksaan panel")
        expect(self.page.locator("#heading")).to_have_text("Dokumentasi lab")

    def test_batch_failure_then_add_and_remove_photo(self):
        self.load_demo()
        with self.page.expect_file_chooser() as picker:
            self.page.locator("#add").click()
        picker.value.set_files([
            {"name": "foto.jpg", "mimeType": "image/jpeg", "buffer": (ROOT / "examples/contoh-1.jpg").read_bytes()},
            {"name": "gagal.png", "mimeType": "image/png", "buffer": b"broken"},
        ])
        expect(self.page.locator("#status")).to_contain_text("gagal.png")
        expect(self.page.locator("#photo-count")).to_have_text("5 / 36")
        self.capture("validasi.jpg")
        self.page.locator("#files").set_input_files(ROOT / "examples/contoh-2.jpg")
        expect(self.page.locator("#photo-count")).to_have_text("6 / 36")
        self.page.locator(".pick").last.click()
        expect(self.page.locator("#page-counter")).to_have_text("Halaman 2 / 2")
        self.page.locator("#remove").click()
        expect(self.page.locator("#photo-count")).to_have_text("6 / 36")
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.locator("#remove").click()
        expect(self.page.locator("#photo-count")).to_have_text("5 / 36")

    def test_mobile_and_revision_conflict_feedback(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.load_demo()
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth === innerWidth"))
        self.page.locator("#preview-title").scroll_into_view_if_needed()
        self.capture("ponsel.jpg")
        another = self.context.new_page()
        another.goto(self.url)
        expect(another.locator("#sheet-title")).to_have_value("Dokumentasi ruang praktik")
        another.locator("#sheet-title").fill("Proyek dari tab kedua")
        another.locator("#save-settings").click()
        expect(another.locator("#heading")).to_have_text("Proyek dari tab kedua")
        self.page.locator("#sheet-title").fill("Perubahan lama")
        self.page.locator("#save-settings").click()
        expect(self.page.locator("#status")).to_contain_text("Proyek berubah di tab lain")
        expect(self.page.locator("#heading")).to_have_text("Proyek dari tab kedua")
        self.page.set_viewport_size({"width": 320, "height": 740})
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth === innerWidth"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
