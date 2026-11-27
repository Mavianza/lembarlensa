"""Uji API, penyimpanan, dan keluaran PDF dari satu proyek nyata."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from PIL import Image
from pypdf import PdfReader

from app import create_app
from sheet import PAGE_HEIGHT, PAGE_WIDTH, CAPTION_SIZE, FONT
from reportlab.pdfbase.pdfmetrics import stringWidth

HEADERS = {"X-LembarLensa": "1"}


def make_image(*, fmt="PNG", dimensions=(50, 80), orientation=None):
    output = BytesIO()
    image = Image.new("RGBA" if fmt == "PNG" else "RGB", dimensions, (0, 40, 80, 0) if fmt == "PNG" else (25, 60, 80))
    options = {}
    if orientation is not None:
        exif = image.getexif()
        exif[274] = orientation
        options["exif"] = exif
    image.save(output, fmt, **options)
    return output.getvalue()


class ProjectIntegration(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "proyek.sqlite3"
        self.app = create_app(self.db)
        self.client = self.app.test_client()

    def state(self):
        return self.client.get("/api/project").json

    def change(self, method, path, **values):
        return self.client.open(path, method=method, json=values, headers=HEADERS)

    def upload(self, files, expected=None):
        return self.client.post("/api/photos", headers=HEADERS, data={
            "revision": str(self.state()["revision"] if expected is None else expected),
            "photos": [(BytesIO(data), name) for name, data in files],
        })

    def demo(self):
        response = self.change("POST", "/api/demo", revision=0)
        self.assertEqual(response.status_code, 201)
        return response.json

    def pdf(self):
        response = self.client.get(f"/api/export?revision={self.state()['revision']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        return response.data

    def test_full_edit_reorder_export_restore(self):
        state = self.demo()
        self.assertEqual([len(page) for page in state["pages"]], [4, 1])
        first_id, second_id = [p["id"] for p in state["photos"][:2]]
        edit = self.change("PATCH", f"/api/photos/{first_id}", caption="Café · Uji layar", revision=state["revision"])
        self.assertEqual(edit.status_code, 200)
        moved = self.change("POST", f"/api/photos/{first_id}/move", direction=1, revision=edit.json["revision"])
        self.assertEqual([p["id"] for p in moved.json["photos"][:2]], [second_id, first_id])
        settings = self.change("PATCH", "/api/project", title="Dokumentasi A4", layout=3, revision=moved.json["revision"])
        self.assertEqual(settings.status_code, 200)
        reader = PdfReader(BytesIO(self.pdf()))
        self.assertEqual(len(reader.pages), 1)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.width), PAGE_WIDTH, places=3)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.height), PAGE_HEIGHT, places=3)
        text = reader.pages[0].extract_text()
        self.assertIn("Dokumentasi A4", text)
        self.assertLess(text.index("Pemetaan port"), text.index("Café"))
        reopened = create_app(self.db).test_client()
        self.assertEqual(reopened.get("/api/project").json, settings.json)

    def test_batch_corrupt_restores_exact_pdf_and_revision(self):
        start = self.demo()
        before = self.pdf()
        response = self.upload([("bagus.png", make_image()), ("rusak.png", b"not an image")], start["revision"])
        self.assertEqual(response.status_code, 422)
        self.assertIn("rusak.png", response.json["error"])
        self.assertEqual(self.state(), start)
        self.assertEqual(self.pdf(), before)
        self.assertEqual(len(PdfReader(BytesIO(before)).pages), 2)

    def test_exif_and_transparency_normalize_for_preview_and_pdf(self):
        response = self.upload([
            ("putar.jpg", make_image(fmt="JPEG", dimensions=(90, 40), orientation=6)),
            ("latar.png", make_image()),
        ])
        self.assertEqual(response.status_code, 201)
        first, second = response.json["photos"]
        self.assertEqual((first["width"], first["height"]), (40, 90))
        for item in (first, second):
            pic = self.client.get(f"/foto/{item['id']}.jpg")
            with Image.open(BytesIO(pic.data)) as image:
                self.assertEqual(image.size, (item["width"], item["height"]))
                self.assertNotIn(274, image.getexif())
                if item is second:
                    self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
        self.assertEqual(len(PdfReader(BytesIO(self.pdf())).pages), 1)

    def test_same_revision_concurrent_edits_allow_exactly_one(self):
        state = self.demo()
        barrier = Barrier(2)

        def task(title):
            with self.app.test_client() as other:
                barrier.wait(timeout=3)
                return other.patch("/api/project", headers=HEADERS, json={
                    "title": title, "layout": 2, "revision": state["revision"],
                }).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(task, ["Judul pertama", "Judul kedua"]))
        self.assertEqual(sorted(outcomes), [200, 409])
        self.assertEqual(self.state()["revision"], state["revision"] + 1)
        stale = self.client.get(f"/api/export?revision={state['revision']}")
        self.assertEqual(stale.status_code, 409)

    def test_export_is_byte_for_byte_identical_and_layout_safe(self):
        state = self.demo()
        longest = "W" * 64
        first = state["photos"][0]["id"]
        updated = self.change("PATCH", f"/api/photos/{first}", caption=longest, revision=state["revision"])
        self.assertEqual(updated.status_code, 200)
        compact = self.change("PATCH", "/api/project", title="W" * 65, layout=3, revision=updated.json["revision"])
        cell = compact.json["pages"][0][0]
        x, y, w, h = cell["cell"]
        ix, iy, iw, ih = cell["image"]
        self.assertGreaterEqual(ix, x)
        self.assertGreaterEqual(iy, y)
        self.assertLessEqual(ix + iw, x + w)
        self.assertLessEqual(iy + ih, y + h)
        self.assertEqual("".join(cell["caption"]), longest)
        self.assertTrue(all(stringWidth(line, FONT, CAPTION_SIZE) <= w - 16 for line in cell["caption"]))
        self.assertEqual(self.pdf(), self.pdf())

    def test_invalid_options_empty_export_and_boundary_move(self):
        self.assertEqual(self.client.get("/api/export?revision=0").status_code, 422)
        no_header = self.client.post("/api/demo", json={"revision": 0})
        self.assertEqual(no_header.status_code, 403)
        self.assertEqual(self.change("PATCH", "/api/project", title="A", layout=True, revision=0).status_code, 422)
        state = self.demo()
        first = state["photos"][0]["id"]
        self.assertEqual(self.change("POST", f"/api/photos/{first}/move", direction=-1, revision=state["revision"]).status_code, 422)
        self.assertEqual(self.change("PATCH", f"/api/photos/{first}", caption="📷", revision=state["revision"]).status_code, 422)
        self.assertEqual(self.change("POST", "/api/demo", revision=state["revision"]).status_code, 422)
        self.assertEqual(self.state(), state)

    def test_remove_is_persistent_and_page_count_updates(self):
        state = self.demo()
        fifth = state["photos"][-1]["id"]
        removed = self.change("DELETE", f"/api/photos/{fifth}", revision=state["revision"])
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(len(removed.json["pages"]), 1)
        self.assertEqual(self.client.get(f"/foto/{fifth}.jpg").status_code, 404)
        self.assertEqual(self.change("DELETE", f"/api/photos/{fifth}", revision=removed.json["revision"]).status_code, 404)
        self.assertEqual(self.state(), removed.json)
