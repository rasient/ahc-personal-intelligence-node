import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { has } from "../main.js";
import { download, safeJson } from "../util.js";
import { loading, errorBox, toast, errText, confirmDialog } from "../widgets.js";

const MAX_IMPORT_BYTES = 8_000_000; // matches the backend's canonical-size ceiling; the server still validates everything

export function dataView(root) {
  const out = h("div", { "aria-live": "polite" });
  const file = h("input", { type: "file", id: "imp", accept: ".json,application/json" });
  const importOut = h("div", { "aria-live": "polite" });
  const exportBtn = h("button", { type: "button", disabled: !has("export", "read"), onclick: async () => {
    if (!await confirmDialog({ title: t("data.export.title"), confirmLabel: t("data.export.btn"), body: [h("p", {}, t("data.export.warn")), h("p", { class: "notice small" }, t("honesty.export"))] })) return;
    mount(out, loading());
    try { const doc = await api.exportAll(); download("ahc-export-" + new Date().toISOString().slice(0, 10) + ".json", JSON.stringify(doc, null, 2));
      mount(out, h("p", {}, t("data.export.done", { m: doc.data?.memories?.length ?? 0, d: doc.data?.decisions?.length ?? 0 }))); }
    catch (e) { mount(out, errorBox(e)); }
  } }, t("data.export.btn"));
  const backupBtn = h("button", { type: "button", disabled: !has("backup", "create"), onclick: async () => {
    if (!await confirmDialog({ title: t("data.backup.title"), confirmLabel: t("data.backup.btn"), body: [h("p", {}, t("data.backup.help")), h("p", { class: "notice small" }, t("honesty.backup"))] })) return;
    mount(out, loading());
    try { const r = await api.backup(); mount(out, h("div", { class: "notice", role: "status" }, h("strong", {}, t("data.backup.done")), h("p", { class: "mono small" }, r.file), h("p", { class: "small" }, t("data.backup.where")), h("p", { class: "small" }, t("honesty.backup")))); }
    catch (e) { mount(out, errorBox(e)); }
  } }, t("data.backup.btn"));
  file.addEventListener("change", async () => {
    mount(importOut);
    const f = file.files?.[0]; if (!f) return;
    if (f.size > MAX_IMPORT_BYTES) { mount(importOut, h("p", { class: "error" }, t("data.import.toolarge"))); return; }
    const doc = safeJson(await f.text());
    if (!doc || typeof doc !== "object" || !doc.data || !Array.isArray(doc.data.memories)) { mount(importOut, h("p", { class: "error" }, t("data.import.invalid"))); return; }
    const n = doc.data.memories.length;
    const hasDec = (doc.data.decisions?.length || 0) + (doc.data.decision_versions?.length || 0) > 0;
    mount(importOut, h("div", { class: "notice stack" }, h("p", {}, t("data.import.preview", { n })), hasDec ? h("p", { class: "error" }, t("data.import.has_decisions")) : null,
      h("p", { class: "small" }, t("data.import.rules")),
      h("button", { class: "primary", type: "button", disabled: hasDec || n === 0 || n > 100, onclick: async () => {
        if (!await confirmDialog({ title: t("data.import.title"), confirmLabel: t("data.import.btn"), body: [h("p", {}, t("data.import.preview", { n })), h("p", { class: "notice small" }, t("data.import.rules"))] })) return;
        try { const r = await api.importMemories(doc); mount(importOut, h("div", { class: "notice", role: "status" }, h("p", {}, t("data.import.done", { n: r.ids.length })), h("a", { href: "#/review" }, t("nav.review")))); file.value = ""; }
        catch (e) { mount(importOut, errorBox(e)); }
      } }, t("data.import.btn"))));
  });
  mount(root, h("h1", {}, t("nav.data")),
    h("section", { class: "card stack" }, h("h2", {}, t("data.export")), h("p", {}, t("data.export.help")), exportBtn),
    h("section", { class: "card stack" }, h("h2", {}, t("data.import")), h("p", {}, t("data.import.help")), h("div", {}, h("label", { for: "imp" }, t("data.import.file")), file), importOut,
      h("p", { class: "muted small" }, t("data.import.limits"))),
    h("section", { class: "card stack" }, h("h2", {}, t("data.backup")), h("p", {}, t("data.backup.help")), backupBtn,
      h("details", {}, h("summary", {}, getLang()==="hu"?"Titkosított mentés (helyi terminál)":"Encrypted backup (local terminal)"), h("p",{},getLang()==="hu"?"A jelszót csak a terminálban add meg. Visszaállítás előtt állítsd le a szolgáltatást.":"Enter the passphrase only in the terminal. Stop the service before restore."),h("pre",{},"ahc-node backup-encrypted\nahc-node verify-encrypted-backup <file>\nahc-node restore-encrypted <file> --yes")),
      h("p", { class: "muted small" }, t("data.backup.cli"))), out);
}
