"""LembarLensa, aplikasi lokal untuk menyusun dokumentasi foto A4."""

import argparse
from io import BytesIO
from pathlib import Path
import sqlite3
from threading import Timer
import webbrowser

from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.serving import make_server

from imaging import MAX_FILE_BYTES, MAX_PHOTOS, InputError, clean_text, decode_photo
from sheet import PAGE_HEIGHT, PAGE_WIDTH, page_plan, render_pdf, title_size
from storage import ConflictError, MissingPhoto, Store

ROOT = Path(__file__).resolve().parent
EXAMPLE_CAPTIONS = (
    "01. Sketsa topologi ruang",
    "02. Pemetaan port",
    "03. Pengujian koneksi",
    "04. Validasi konfigurasi",
    "05. Catatan serah terima",
)


def revision(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 18:
        value = int(value)
    if type(value) is not int or not 0 <= value < 10**18:
        raise InputError("Nomor revisi tidak valid. Muat ulang tampilan.")
    return value


def json_body():
    content = request.get_json(silent=True)
    if not isinstance(content, dict):
        raise InputError("Kirim data proyek sebagai objek JSON.")
    return content


def create_app(database):
    app = Flask(__name__, static_folder=ROOT / "web", static_url_path="/ui")
    app.config.update(
        MAX_CONTENT_LENGTH=33 * 1024 * 1024,
        MAX_FORM_PARTS=40,
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
    )
    store = Store(database)

    def model(state):
        return jsonify({
            **state,
            "pages": page_plan(state),
            "pageWidth": PAGE_WIDTH,
            "pageHeight": PAGE_HEIGHT,
            "titleSize": title_size(state["title"]),
        })

    @app.before_request
    def require_editor_header():
        if request.method in ("POST", "PATCH", "DELETE") and request.headers.get("X-LembarLensa") != "1":
            return jsonify(error="Permintaan perubahan harus berasal dari editor LembarLensa."), 403
        return None

    @app.after_request
    def standard_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith(("/api/", "/foto/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(InputError)
    def input_error(exc):
        return jsonify(error=str(exc)), 422

    @app.errorhandler(ConflictError)
    def conflict_error(exc):
        return jsonify(error=str(exc)), 409

    @app.errorhandler(MissingPhoto)
    def missing_photo(exc):
        return jsonify(error=str(exc)), 404

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_exc):
        return jsonify(error="Unggahan beserta metadata melebihi 33 MiB atau terlalu banyak bagian. Bagi ke beberapa batch."), 413

    @app.errorhandler(sqlite3.Error)
    def storage_error(_exc):
        return jsonify(error="Proyek gagal dibaca atau disimpan. Periksa ruang penyimpanan dan coba lagi."), 503

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/project")
    def get_project():
        return model(store.snapshot())

    @app.patch("/api/project")
    def change_settings():
        payload = json_body()
        title = clean_text(payload.get("title"), "Judul", 65)
        layout = payload.get("layout")
        if type(layout) is not int or layout not in (2, 3):
            raise InputError("Pilih tata letak 2 × 2 atau 3 × 3.")
        return model(store.settings(title, layout, revision(payload.get("revision"))))

    @app.post("/api/photos")
    def add_photos():
        expected = revision(request.form.get("revision"))
        files = request.files.getlist("photos")
        state = store.snapshot(expected)
        if not files or len(state["photos"]) + len(files) > MAX_PHOTOS:
            raise InputError(f"Pilih foto hingga proyek berisi maksimal {MAX_PHOTOS} foto.")
        photos = [decode_photo(file.filename or "Foto", file.stream.read(MAX_FILE_BYTES + 1)) for file in files]
        return model(store.add_photos(photos, expected)), 201

    @app.post("/api/demo")
    def load_example():
        expected = revision(json_body().get("revision"))
        photos = [
            decode_photo(path.name, path.read_bytes(), caption=caption)
            for i, caption in enumerate(EXAMPLE_CAPTIONS, start=1)
            for path in [ROOT / "examples" / f"contoh-{i}.jpg"]
        ]
        return model(store.add_photos(photos, expected, demo=True)), 201

    @app.patch("/api/photos/<int:photo_id>")
    def change_caption(photo_id):
        payload = json_body()
        caption = clean_text(payload.get("caption"), "Keterangan", 64, allow_empty=True)
        return model(store.edit(photo_id, caption, revision(payload.get("revision"))))

    @app.delete("/api/photos/<int:photo_id>")
    def delete_photo(photo_id):
        return model(store.remove(photo_id, revision(json_body().get("revision"))))

    @app.post("/api/photos/<int:photo_id>/move")
    def move_photo(photo_id):
        payload = json_body()
        direction = payload.get("direction")
        if type(direction) is not int or direction not in (-1, 1):
            raise InputError("Arah perpindahan tidak valid.")
        return model(store.move(photo_id, direction, revision(payload.get("revision"))))

    @app.get("/foto/<int:photo_id>.jpg")
    def image(photo_id):
        return send_file(BytesIO(store.image(photo_id)), mimetype="image/jpeg")

    @app.get("/api/export")
    def export():
        state = store.snapshot(revision(request.args.get("revision")), include_images=True)
        payload = render_pdf(state)
        return send_file(BytesIO(payload), mimetype="application/pdf", as_attachment=True, download_name="lembarlensa.pdf")

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", type=Path, default=Path.home() / ".lembarlensa" / "proyek.sqlite3")
    parser.add_argument("--open", action="store_true", help="Buka editor di browser setelah server siap.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port harus antara 1 dan 65535.")
    try:
        app = create_app(args.data)
    except (OSError, sqlite3.Error):
        parser.exit(1, "Penyimpanan proyek tidak dapat dibuka. Periksa lokasi --data.\n")
    server = make_server("127.0.0.1", args.port, app, threaded=True)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"LembarLensa aktif di {url}", flush=True)
    if args.open:
        Timer(0.15, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
