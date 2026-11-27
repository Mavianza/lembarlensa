"use strict";

const ui = Object.fromEntries([...document.querySelectorAll("[id]")].map(node => [node.id, node]));
let project = null;
let activeId = null;
let pageIndex = 0;
let busy = false;
const limit = 36;

function announce(message, error = false) {
  ui.status.textContent = message;
  ui.status.dataset.error = String(error);
}

async function request(path, { method = "GET", body, pdf = false } = {}) {
  const headers = {};
  if (method !== "GET") headers["X-LembarLensa"] = "1";
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const response = await fetch(path, { method, body, headers });
  if (response.ok) return pdf ? response.blob() : response.json();
  const problem = await response.json().catch(() => ({}));
  const error = new Error(problem.error || "Permintaan gagal. Periksa server lokal dan coba lagi.");
  error.status = response.status;
  throw error;
}

function imageURL(id) {
  return "/foto/" + id + ".jpg";
}

function indexOfActive() {
  return project?.photos.findIndex(photo => photo.id === activeId) ?? -1;
}

function availability() {
  const index = indexOfActive();
  const count = project?.photos.length ?? 0;
  const unavailable = busy || !project;
  ui.export.disabled = unavailable || !count;
  ui.add.disabled = unavailable || count >= limit;
  ui.demo.disabled = unavailable || count > 0;
  ui.prev.disabled = unavailable || pageIndex === 0;
  ui.next.disabled = unavailable || pageIndex + 1 >= (project?.pages.length ?? 0);
  ui.up.disabled = unavailable || index <= 0;
  ui.down.disabled = unavailable || index < 0 || index + 1 >= count;
  ui.remove.disabled = unavailable || index < 0;
  for (const id of ["sheet-title", "density", "save-settings", "caption", "save-caption"]) {
    ui[id].disabled = unavailable;
  }
  for (const button of ui.photos.querySelectorAll("button")) button.disabled = unavailable;
}

function setModel(next, { forceSettings = false, selected = activeId } = {}) {
  if (forceSettings || !project || project.title !== next.title || project.layout !== next.layout) {
    ui["sheet-title"].value = next.title;
    ui.density.value = String(next.layout);
  }
  project = next;
  const selectedIndex = project.photos.findIndex(photo => photo.id === selected);
  const index = selectedIndex >= 0 ? selectedIndex : 0;
  activeId = project.photos[index]?.id ?? null;
  pageIndex = Math.floor(index / (project.layout * project.layout));
  ui.heading.textContent = project.title;
  ui.summary.textContent = project.photos.length + " foto · " + project.pages.length + " halaman A4";
  ui["photo-count"].textContent = project.photos.length + " / " + limit;
  ui["photo-empty"].hidden = Boolean(project.photos.length);
  renderRows();
  renderPaper();
  availability();
}

function choosePhoto(id) {
  activeId = id;
  pageIndex = Math.floor(indexOfActive() / (project.layout * project.layout));
  const picked = renderRows();
  renderPaper();
  availability();
  picked?.focus({ preventScroll: true });
}

function renderRows() {
  const nodes = document.createDocumentFragment();
  let selectedButton;
  for (const [index, photo] of project.photos.entries()) {
    const row = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pick";
    const selected = activeId === photo.id;
    button.setAttribute("aria-pressed", String(selected));
    if (selected) selectedButton = button;
    const number = document.createElement("span");
    number.textContent = String(index + 1).padStart(2, "0");
    const image = document.createElement("img");
    image.src = imageURL(photo.id);
    image.alt = "";
    image.width = 54;
    image.height = 40;
    image.loading = "lazy";
    const name = document.createElement("span");
    name.textContent = photo.caption || "Tanpa keterangan";
    button.append(number, image, name);
    button.addEventListener("click", () => choosePhoto(photo.id));
    row.append(button);
    nodes.append(row);
  }
  ui.photos.replaceChildren(nodes);
  const photo = project.photos[indexOfActive()];
  ui["photo-detail"].hidden = !photo;
  ui.caption.value = photo?.caption ?? "";
  return selectedButton;
}

function element(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function position(node, [x, y, w, h]) {
  node.style.left = (x / project.pageWidth * 100) + "%";
  node.style.top = (y / project.pageHeight * 100) + "%";
  node.style.width = (w / project.pageWidth * 100) + "%";
  node.style.height = (h / project.pageHeight * 100) + "%";
}

function renderPaper() {
  const items = project.pages[pageIndex];
  if (!items) {
    ui.paper.replaceChildren(element("div", "paper-empty", "Tambahkan foto untuk melihat susunannya."));
    ui["page-counter"].textContent = "Belum ada halaman";
    return;
  }
  ui["page-counter"].textContent = "Halaman " + (pageIndex + 1) + " / " + project.pages.length;
  const nodes = document.createDocumentFragment();
  const heading = element("p", "paper-heading", project.title);
  heading.style.fontSize = (project.titleSize / project.pageWidth * 100) + "cqw";
  nodes.append(heading, element("div", "paper-line"));
  for (const [index, tile] of items.entries()) {
    const ordinal = pageIndex * project.layout ** 2 + index + 1;
    const frame = element("div", "paper-cell");
    position(frame, tile.cell);
    frame.append(element("span", "paper-index", String(ordinal).padStart(2, "0")));
    const caption = element("p", "paper-caption");
    for (const [lineIndex, line] of tile.caption.entries()) {
      if (lineIndex) caption.append(document.createElement("br"));
      caption.append(line);
    }
    frame.append(caption);
    const image = element("img", "paper-image");
    image.alt = "Foto " + ordinal + (tile.caption.length ? " · " + tile.caption.join(" ") : "");
    image.src = imageURL(tile.id);
    position(image, tile.image);
    nodes.append(frame, image);
  }
  const footer = element("div", "paper-foot");
  footer.append(element("span", "", project.photos.length + " foto"), element("span", "", ui["page-counter"].textContent));
  nodes.append(footer);
  ui.paper.replaceChildren(nodes);
}

async function run(operation, { progress, message, pdf = false, forceSettings = false } = {}) {
  if (busy) return;
  busy = true;
  availability();
  announce(progress || "Menyimpan proyek…");
  try {
    const next = await operation();
    if (!pdf) setModel(next, { forceSettings });
    announce(message || "Proyek tersimpan.");
  } catch (error) {
    if (error.status === 409) {
      try {
        setModel(await request("/api/project"), { forceSettings: true });
        announce("Proyek berubah di tab lain. Tampilan sudah diperbarui. Ulangi tindakan.", true);
      } catch {
        announce(error.message, true);
      }
    } else announce(error.message, true);
  } finally {
    busy = false;
    availability();
  }
}

function update(path, method, values, options) {
  if (!project) return;
  return run(() => request(path, { method, body: { ...values, revision: project.revision } }), options);
}

ui.settings.addEventListener("submit", event => {
  event.preventDefault();
  update("/api/project", "PATCH", { title: ui["sheet-title"].value, layout: Number(ui.density.value) },
    { message: "Pengaturan lembar diterapkan.", forceSettings: true });
});
ui.demo.addEventListener("click", () => update("/api/demo", "POST", {}, {
  progress: "Memuat lima foto contoh…", message: "Lima foto sintetis dimuat. Pilih foto untuk mengubah keterangannya.",
}));
ui.add.addEventListener("click", () => ui.files.click());
ui.files.addEventListener("change", () => {
  const files = [...ui.files.files];
  ui.files.value = "";
  if (!files.length) return;
  if (files.length + project.photos.length > limit || files.some(file => file.size > 8 * 1024 ** 2)
      || files.reduce((size, file) => size + file.size, 0) > 32 * 1024 ** 2) {
    announce("Batasnya 36 foto per proyek, 8 MiB per foto, dan 32 MiB per batch.", true);
    return;
  }
  const body = new FormData();
  body.set("revision", project.revision);
  for (const file of files) body.append("photos", file);
  run(() => request("/api/photos", { method: "POST", body }),
    { progress: "Memeriksa seluruh batch foto…", message: files.length + " foto ditambahkan." });
});
ui["photo-detail"].addEventListener("submit", event => {
  event.preventDefault();
  if (activeId !== null) update("/api/photos/" + activeId, "PATCH", { caption: ui.caption.value }, {
    message: "Keterangan foto disimpan.",
  });
});
ui.remove.addEventListener("click", () => {
  if (activeId !== null && window.confirm("Hapus foto terpilih dari proyek?")) {
    update("/api/photos/" + activeId, "DELETE", {}, { message: "Foto dihapus dari proyek." });
  }
});
for (const [button, direction] of [[ui.up, -1], [ui.down, 1]]) {
  button.addEventListener("click", () => update("/api/photos/" + activeId + "/move", "POST", { direction }, {
    message: "Urutan foto disimpan.",
  }));
}
for (const [button, direction] of [[ui.prev, -1], [ui.next, 1]]) {
  button.addEventListener("click", () => {
    pageIndex += direction;
    renderPaper();
    availability();
  });
}

ui.export.addEventListener("click", () => run(async () => {
  const blob = await request("/api/export?revision=" + project.revision, { pdf: true });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "lembarlensa.pdf";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1200);
}, { pdf: true, progress: "Membuat PDF dari revisi saat ini…", message: "PDF siap diunduh." }));

availability();
request("/api/project").then(next => {
  setModel(next);
  announce(next.photos.length ? "Proyek tersimpan dibuka kembali." : "Tambahkan foto atau muat contoh untuk mulai.");
}).catch(() => announce("Proyek gagal dibuka. Jalankan server lokal, lalu muat ulang halaman.", true));
