// The text around the object. Everything is set with textContent: nothing from Jarvis or a model
// is ever treated as HTML.
const $ = (id) => document.getElementById(id);

let noticeTimer = 0;

export const panels = {
  object(meta) {
    if (!meta) {
      $("object").hidden = true;
      return;
    }
    $("object-name").textContent = meta.name || "";
    const credit = [meta.author && `by ${meta.author}`, meta.license].filter(Boolean).join(", ");
    $("object-credit").textContent = credit;
    $("object-hint").textContent = meta.hint || "";
    $("object").hidden = false;
  },

  specs(rows, source) {
    const dl = $("specs-rows");
    dl.replaceChildren();
    for (const [k, v] of rows || []) {
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = String(k);
      dd.textContent = String(v);
      dl.append(dt, dd);
    }
    $("specs-source").textContent = source ? `Source: ${source}` : "";
    $("specs").hidden = !(rows && rows.length);
  },

  explain(title, text, source) {
    $("explain-title").textContent = title || "";
    $("explain-text").textContent = text || "";
    $("explain-source").textContent = source ? `Source: ${source}` : "";
    $("explain").hidden = !text;
  },

  notice(text) {
    const el = $("notice");
    el.textContent = text || "";
    el.hidden = !text;
    clearTimeout(noticeTimer);
    if (text) noticeTimer = setTimeout(() => { el.hidden = true; }, 6000);
  },

  confirm(text) {
    const el = $("confirm");
    el.textContent = text ? `${text} Say yes or no.` : "";
    el.hidden = !text;
  },

  selection(name) {
    const el = $("selection");
    el.textContent = name ? `Selected: ${name}` : "";
    el.hidden = !name;
  },

  loading(name) {
    const el = $("loading");
    el.textContent = name ? `Loading ${name}` : "";
    el.hidden = !name;
  },

  status(text, kind) {
    const el = $("status");
    $("status-text").textContent = text;
    el.className = kind || "";
  },

  offline(show) {
    $("offline").hidden = !show;
  },

  clearInfo() {
    this.specs([], null);
    this.explain("", "", null);
    this.selection(null);
  },
};
