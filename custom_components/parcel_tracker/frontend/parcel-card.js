// Lovelace card: list of parcels + add form. Type: custom:parcel-tracker-card
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const when = (v) =>
  v ? new Date(v).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" }) : "";

class ParcelTrackerCard extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._open = new Set();
  }

  getCardSize() {
    return 5;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this.shadowRoot) this._build();
    this._render();
  }

  // Built once, so that typing in the form survives state updates.
  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        ha-card { padding: 16px; }
        h2 { margin: 0 0 8px; font-size: 1.2em; }
        .row { border-top: 1px solid var(--divider-color); padding: 10px 0; }
        .head { display: flex; justify-content: space-between; gap: 8px; cursor: pointer; }
        .sub, li { color: var(--secondary-text-color); font-size: .9em; }
        .badge { white-space: nowrap; font-weight: 600; color: var(--primary-color); }
        .problem .badge { color: var(--error-color); }
        .bar { height: 4px; background: var(--divider-color); margin-top: 6px; }
        .bar div { height: 4px; background: var(--primary-color); }
        .problem .bar div { background: var(--error-color); }
        form { display: grid; gap: 8px; margin-top: 12px; }
        input, button { font: inherit; padding: 8px; border-radius: 6px;
          border: 1px solid var(--divider-color); background: var(--card-background-color);
          color: var(--primary-text-color); }
        button { cursor: pointer; }
        .error { color: var(--error-color); }
      </style>
      <ha-card>
        <h2></h2>
        <div id="list"></div>
        <form>
          <input name="number" placeholder="Трек-номер *" required>
          <input name="name" placeholder="Название">
          <input name="phone" placeholder="Телефон (необязательно)">
          <button type="submit">Добавить посылку</button>
          <div class="error"></div>
        </form>
      </ha-card>`;
    root.querySelector("form").addEventListener("submit", (e) => this._add(e));
    root.getElementById("list").addEventListener("click", (e) => this._click(e));
  }

  async _call(service, data) {
    const error = this.shadowRoot.querySelector(".error");
    error.textContent = "";
    try {
      await this._hass.callService("parcel_tracker", service, data);
      return true;
    } catch (err) {
      error.textContent = err.message;
      return false;
    }
  }

  async _add(event) {
    event.preventDefault();
    const form = event.target;
    const data = Object.fromEntries(
      [...new FormData(form)].filter(([, v]) => v.trim())
    );
    if (await this._call("add", data)) form.reset();
  }

  _click(event) {
    if (event.target.closest("a")) return;
    const row = event.target.closest("[data-number]");
    if (!row) return;
    const number = row.dataset.number;
    if (event.target.matches("button")) {
      if (confirm(`Удалить посылку ${number} вместе с историей?`))
        this._call("remove", { number });
      return;
    }
    this._open.has(number) ? this._open.delete(number) : this._open.add(number);
    this._render();
  }

  _render() {
    const parcels = Object.values(this._hass.states)
      .filter((s) => s.attributes.parcel_tracker)
      .sort((a, b) => b.attributes.progress - a.attributes.progress);
    const inTransit = parcels.filter((s) => s.state !== "delivered").length;
    this.shadowRoot.querySelector("h2").textContent =
      `📦 ${this._config.title || "Посылки"} · ${inTransit} в пути`;
    this.shadowRoot.getElementById("list").innerHTML = parcels
      .map((s) => {
        const a = s.attributes;
        const info = [a.location, a.last_event, when(a.last_event_time)]
          .filter(Boolean).join(" · ") || a.hint || "Данных пока нет";
        const history = this._open.has(a.tracking_number)
          ? `<ul>${a.events
              .map((e) => `<li>${esc(when(e.time))} — ${esc(e.location)} ${esc(e.text)}</li>`)
              .join("")}</ul>${a.url
              ? `<p><a href="${esc(a.url)}" target="_blank" rel="noreferrer">Открыть на сайте Cainiao</a></p>`
              : ""}<button type="button">Удалить</button>`
          : "";
        return `
          <div class="row ${s.state === "problem" ? "problem" : ""}"
               data-number="${esc(a.tracking_number)}">
            <div class="head">
              <b>${esc(a.parcel_name)}</b>
              <span class="badge">${esc(a.stuck ? "Застряла?" : a.status_name)}</span>
            </div>
            <div class="sub">${esc(info)}</div>
            <div class="bar"><div style="width:${Number(a.progress)}%"></div></div>
            ${history}
          </div>`;
      })
      .join("");
  }
}

customElements.define("parcel-tracker-card", ParcelTrackerCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "parcel-tracker-card",
  name: "Трекер посылок",
  description: "Список посылок и форма добавления",
});
