import { h, mount } from "../dom.js";
import { api } from "../api.js";
import { t, getLang } from "../i18n.js";
import { state, loadTabToken, saveTabToken } from "../state.js";
import { logout } from "../main.js";
import { fmtDate } from "../util.js";
import { errorBox, loading, badge, toast, errText, confirmDialog, field } from "../widgets.js";

// Mirrors backend RESOURCE_ACTIONS / AI_FORBIDDEN for UX only. The backend is the authority and re-checks everything.
export const RESOURCE_ACTIONS = { memory: ["read", "write", "delete", "confirm"], decision: ["read", "write", "approve"], audit: ["read"], export: ["read"], backup: ["create"], admin: ["manage"] };
export const AI_FORBIDDEN = [["admin", "manage"], ["memory", "confirm"], ["backup", "create"]];

function tokenBox(token, onDone) {
  return h("div", { class: "notice stack", role: "alert" }, h("strong", {}, t("admin.token.once")), h("div", { class: "token mono", tabindex: "0" }, token),
    h("p", { class: "small" }, t("admin.token.once.help")), h("button", { type: "button", onclick: onDone }, t("common.close")));
}

export function adminView(root) {
  mount(root, h("h1", {}, t("nav.admin")), loading());
  const flash = h("div", {});
  async function load() {
    let actors;
    try { actors = await api.listActors(); } catch (e) { mount(root, h("h1", {}, t("nav.admin")), errorBox(e)); return; }
    const name = h("input", { type: "text", id: "an", maxlength: 200, required: true });
    const type = h("select", { id: "at" }, ["AI", "HUMAN"].map((x) => h("option", { value: x }, x)));
    const create = h("form", { class: "card stack", onsubmit: async (e) => {
      e.preventDefault();
      try { const r = await api.createActor(name.value.trim(), type.value); mount(flash, tokenBox(r.token, () => mount(flash))); toast(t("common.saved")); await load(); }
      catch (ex) { toast(errText(ex), true); }
    } }, h("h2", {}, t("admin.create")), h("div", { class: "grid" }, field(t("admin.name"), name, null, "an"), field(t("admin.type"), type, null, "at")),
      h("p", { class: "muted small" }, t("admin.create.help")), h("button", { class: "primary", type: "submit" }, t("admin.create.btn")));
    const cards = actors.map((a) => actorCard(a, load, flash));
    mount(root, h("h1", {}, t("nav.admin")), h("p", { class: "notice small" }, t("admin.intro")), flash, create, h("h2", {}, t("admin.actors")), cards);
  }
  load();
}

function actorCard(a, reload, flash) {
  const self = a.id === state.me.actor_id;
  const res = h("select", { id: "gr-" + a.id }, Object.keys(RESOURCE_ACTIONS).map((r) => h("option", { value: r }, r)));
  const act = h("select", { id: "ga-" + a.id });
  const sens = h("select", { id: "gs-" + a.id }, [0, 1, 2, 3].map((n) => h("option", { value: n, selected: n === 1 }, t("sens." + n))));
  const fillActions = () => {
    mount(act, RESOURCE_ACTIONS[res.value].filter((x) => !(a.actor_type === "AI" && AI_FORBIDDEN.some(([r, y]) => r === res.value && y === x))).map((x) => h("option", { value: x }, x)));
  };
  res.addEventListener("change", fillActions); fillActions();
  const disabled = a.status !== "ACTIVE";
  return h("section", { class: "card stack", "aria-label": a.name },
    h("div", { class: "row" }, h("h3", {}, a.name), badge(a.actor_type, a.actor_type === "AI" ? "b-ai" : "b-human"), badge(a.status, disabled ? "b-bad" : "b-muted"), self ? badge(t("admin.you"), "b-warn") : null),
    h("p", { class: "small muted mono" }, a.id + " · " + fmtDate(a.created_at, getLang())),
    a.grants.length ? h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, [t("admin.resource"), t("admin.action"), t("mem.sensitivity"), ""].map((x) => h("th", { scope: "col" }, x)))),
      h("tbody", {}, a.grants.map((g) => h("tr", {}, h("td", {}, g.resource), h("td", {}, g.action), h("td", {}, String(g.max_sensitivity)),
        h("td", {}, h("button", { type: "button", onclick: async () => {
          if (!await confirmDialog({ title: t("admin.grant.revoke"), danger: true, confirmLabel: t("admin.grant.revoke"), body: h("p", {}, a.name + ": " + g.resource + ":" + g.action) })) return;
          try { await api.revokeGrant(a.id, g.resource, g.action); toast(t("common.saved")); await reload(); } catch (e) { toast(errText(e), true); }
        } }, t("admin.grant.revoke")))))))) : h("p", { class: "muted" }, t("admin.nogrants")),
    disabled ? null : h("form", { class: "row", onsubmit: async (e) => {
      e.preventDefault();
      const n = Number(sens.value);
      const msg = h("p", {}, a.name + ": " + res.value + ":" + act.value + " ≤ " + n);
      if (!await confirmDialog({ title: t("admin.grant.title"), confirmLabel: t("admin.grant.set"), body: [msg, h("p", { class: "notice small" }, t("admin.grant.warn"))] })) return;
      try { await api.setGrant(a.id, res.value, act.value, n); toast(t("common.saved")); await reload(); } catch (ex) { toast(errText(ex), true); }
    } }, h("div", {}, h("label", { for: "gr-" + a.id }, t("admin.resource")), res), h("div", {}, h("label", { for: "ga-" + a.id }, t("admin.action")), act),
      h("div", {}, h("label", { for: "gs-" + a.id }, t("mem.sensitivity")), sens), h("button", { type: "submit" }, t("admin.grant.set"))),
    disabled ? null : h("div", { class: "row" },
      h("button", { type: "button", onclick: async () => {
        if (!await confirmDialog({ title: t("admin.rotate"), confirmLabel: t("admin.rotate"), body: [h("p", {}, a.name), h("p", { class: "small" }, t("admin.rotate.help"))] })) return;
        try {
          const r = await api.rotateToken(a.id);
          if (self) { api.setToken(r.token); if (loadTabToken()) saveTabToken(r.token); }
          mount(flash, tokenBox(r.token, () => mount(flash)));
        } catch (e) { toast(errText(e), true); }
      } }, t("admin.rotate")),
      h("button", { type: "button", onclick: async () => {
        if (!await confirmDialog({ title: t("admin.revoke_tokens"), danger: true, confirmLabel: t("admin.revoke_tokens"), body: [h("p", {}, a.name), h("p", { class: "small" }, self ? t("admin.revoke.self") : t("admin.revoke.help"))] })) return;
        try { await api.revokeTokens(a.id); toast(t("common.saved")); if (self) logout(null); } catch (e) { toast(errText(e), true); }
      } }, t("admin.revoke_tokens")),
      self ? null : h("button", { class: "danger", type: "button", onclick: async () => {
        if (!await confirmDialog({ title: t("admin.disable"), danger: true, confirmLabel: t("admin.disable"), body: [h("p", {}, a.name), h("p", { class: "small" }, t("admin.disable.help"))] })) return;
        try { await api.disableActor(a.id); toast(t("common.saved")); await reload(); } catch (e) { toast(errText(e), true); }
      } }, t("admin.disable"))));
}
