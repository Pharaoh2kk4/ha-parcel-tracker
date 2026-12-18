// Lovelace card: list of parcels, menus, archive and add form.
// Type: custom:parcel-tracker-card
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const when = (v) =>
  v ? new Date(v).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" }) : "";

// Where each one knows the parcel: China, Uzbekistan, or both (cargo)
const SIDES = { cainiao: "CN", uzpost: "UZ", mkexpress: "CN→UZ", myeds: "CN→UZ",
  fadcargo: "CN→UZ", mandarin: "CN→UZ", fargo: "UZ", sf: "CN", yunexpress: "CN", ems: "CN",
  chinapost: "CN", jd: "CN", yanwen: "CN", fourpx: "CN", dhl: "мир", fedex: "мир",
  ups: "мир", aramex: "мир", emu: "UZ", bts: "UZ", ipost: "CN→UZ" };
const tag = (side) => (side ? ` <span class="side">${esc(side)}</span>` : "");

const SOURCES = { manual: "вручную", cainiao: "Cainiao", uzpost: "Почта Узбекистана",
  mkexpress: "MK Express", myeds: "MyEDS", fadcargo: "FAD Cargo",
  mandarin: "Mandarin Cargo", fargo: "Fargo" };

const MANUAL = { sf: "SF Express", yunexpress: "YunExpress", ems: "EMS",
  chinapost: "China Post", jd: "JD Logistics", yanwen: "Yanwen", fourpx: "4PX",
  dhl: "DHL", fedex: "FedEx", ups: "UPS", aramex: "Aramex", emu: "EMU Express",
  bts: "BTS Express", ipost: "iPost" };

// A bookmark for the carrier page: the user passes the site's check, clicks it,
// and the event lines open in Home Assistant. The data travels after "#", which
// a browser does not send to any server.
const bookmarklet = (panel) => "javascript:" + encodeURIComponent(
  `(()=>{const l=document.body.innerText.split("\\n");` +
  `const d=/20\\d\\d[-/.]\\d|\\d\\.\\d\\d\\.20\\d\\d|[A-Z][a-z]{2} \\d{1,2}, 20\\d\\d/;` +
  `const t=l.filter((x,i)=>d.test(x)||d.test(l[i-1]||"")).join("\\n").slice(0,6000);` +
  `if(!t){alert("На странице не видно событий с датами");return}` +
  `window.open(${JSON.stringify(panel)}+"#parcel-import="+encodeURIComponent(t))})()`);

const STATUSES = { pending: "Ожидает", accepted: "Принята", in_transit: "В пути",
  customs: "Таможня", delivery: "Доставка", delivered: "Получена", problem: "Проблема" };

const item = (act, label, extra = "") =>
  `<button type="button" data-act="${act}" ${extra}>${esc(label)}</button>`;

class ParcelTrackerCard extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._open = new Set(); // parcels with the log unfolded
    this._menu = null; // "top" or a tracking number
    this._archive = true; // shown from the start, the menu can hide it
    this._shown = "";
  }

  getCardSize() {
    return 5;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this.shadowRoot) this._build();
    this._render();
    this._takeImport();
  }

  // Built once, so that typing in the form survives state updates.
  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        ha-card { display: block; padding: 16px; }
        .title { display: flex; justify-content: space-between; align-items: center; }
        h2 { margin: 0 0 8px; font-size: 1.2em; }
        h3 { margin: 0 0 4px; font-size: 1em; }
        .toggle { border: none; background: none; padding: 6px 0 0; font-size: .9em;
          color: var(--primary-color); }
        .log { max-height: 320px; overflow-y: auto; margin-top: 6px; padding: 4px 10px 8px;
          border: 1px solid var(--divider-color); border-radius: 8px; font-size: .9em; }
        .day { margin: 10px 0 4px; font-weight: 600; }
        .entry { display: flex; gap: 10px; padding: 3px 0; }
        .time { flex: none; width: 3.2em; color: var(--secondary-text-color); }
        .change { font-weight: 600; color: var(--primary-color); }
        .meta { color: var(--secondary-text-color); font-size: .92em; }
        ul { margin: 4px 0; padding-left: 20px; }
        .section { border-top: 2px solid var(--divider-color);
          margin-top: 12px; padding-top: 12px; }
        h3 + .row, h3 + .note { border-top: none; }
        .row { border-top: 1px solid var(--divider-color); padding: 10px 0; }
        .head { display: flex; align-items: center; gap: 8px; cursor: pointer; }
        .head b { flex: 1; overflow-wrap: anywhere; }
        .sub, li { color: var(--secondary-text-color); font-size: .9em; }
        .badge { white-space: nowrap; font-weight: 600; color: var(--primary-color); }
        .problem .badge { color: var(--error-color); }
        .bar { height: 4px; background: var(--divider-color); margin-top: 6px; }
        .bar div { height: 4px; background: var(--primary-color); }
        .problem .bar div { background: var(--error-color); }
        form { display: grid; gap: 8px; margin-top: 12px; }
        [hidden] { display: none !important; }
        .tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--divider-color); }
        .tabs .tab { border: none; border-bottom: 2px solid transparent; border-radius: 0;
          background: none; padding: 8px 14px; color: var(--secondary-text-color); }
        .tabs .tab.on { border-bottom-color: var(--primary-color); color: var(--primary-color); }
        .need { margin-top: 6px; padding: 8px 10px; border-radius: 8px; font-size: .9em;
          border: 1px solid var(--warning-color, #ffa600); }
        .need a { color: var(--primary-color); }
        .tg-settings { display: grid; gap: 8px; margin: 8px 0; }
        .tg-settings label { display: grid; gap: 4px; font-size: .9em; }
        .tg-settings .check { display: flex; align-items: center; gap: 8px; }
        .side { font-size: .75em; padding: 0 5px; border-radius: 4px;
          border: 1px solid var(--divider-color); color: var(--secondary-text-color); }
        textarea { width: 100%; box-sizing: border-box; margin: 6px 0; padding: 8px;
          font: inherit; border-radius: 8px; border: 1px solid var(--divider-color);
          background: var(--card-background-color); color: var(--primary-text-color); }
        select { width: 100%; box-sizing: border-box; margin-top: 6px; padding: 8px;
          border-radius: 8px; border: 1px solid var(--divider-color);
          background: var(--card-background-color); color: var(--primary-text-color); }
        input, button { font: inherit; padding: 8px; border-radius: 6px;
          border: 1px solid var(--divider-color); background: var(--card-background-color);
          color: var(--primary-text-color); }
        button { cursor: pointer; }
        .wrap { position: relative; }
        .dots { border: none; background: none; font-size: 20px; line-height: 1;
          padding: 4px 10px; }
        .menu { position: absolute; right: 0; top: 100%; z-index: 5; min-width: 230px;
          display: grid; padding: 4px; border-radius: 8px;
          border: 1px solid var(--divider-color);
          background: var(--card-background-color);
          box-shadow: 0 4px 16px rgba(0, 0, 0, .35); }
        .menu button { border: none; text-align: left; font-weight: 400; }
        .menu button:hover { background: var(--divider-color); }
        .src { color: var(--secondary-text-color); font-size: .85em; margin-top: 6px; }
        a { color: var(--primary-color); }
        .note { color: var(--secondary-text-color); font-size: .9em; }
        .error { color: var(--error-color); }
      </style>
      <ha-card>
        <div class="title"><h2></h2><div id="top" class="wrap"></div></div>
        <div id="tabs"></div>
        <div id="list"></div>
        <form id="paste" class="section" hidden>
          <h3></h3>
          <div class="note">Откройте сайт по ссылке, выделите строки событий вместе с датами,
            скопируйте и вставьте сюда.</div>
          <textarea name="text" rows="6" required></textarea>
          <button type="submit">Добавить в историю</button>
          <button type="button" data-act="paste-close">Отмена</button>
        </form>
        <div id="telegram" hidden></div>
        <form id="connect" class="section" hidden>
          <h3>Подключить бота</h3>
          <div class="note">1. Откройте <a href="https://t.me/BotFather" target="_blank"
            rel="noreferrer">@BotFather ↗</a>, отправьте /newbot, придумайте имя.<br>
            2. Скопируйте токен, который он пришлёт, вставьте сюда и нажмите «Подключить».<br>
            3. Здесь появится ссылка на вашего бота.</div>
          <input name="token" type="password" placeholder="Токен бота" autocomplete="off" required>
          <button type="submit">Подключить</button>
        </form>
        <form class="section">
          <h3>Добавить посылку</h3>
          <input name="number" placeholder="Трек-номер *" required>
          <input name="name" placeholder="Название">
          <input name="phone" placeholder="Телефон (необязательно)">
          <select name="carrier" aria-label="Перевозчик">
            <option value="">Перевозчик: определить по номеру</option>
            <optgroup label="Проверяются сами">
              ${Object.entries(SOURCES).filter(([id]) => id !== "manual").map(([id, label]) =>
                `<option value="${id}">${label} · ${SIDES[id]}</option>`).join("")}
            </optgroup>
            <optgroup label="Нужно ваше участие">
              ${Object.entries(MANUAL).map(([id, label]) =>
                `<option value="${id}">${label} · ${SIDES[id]}</option>`).join("")}
            </optgroup>
          </select>
          <button type="submit">Добавить посылку</button>
        </form>
        <div class="note"></div>
        <div class="error"></div>
      </ha-card>`;
    root.querySelector("form:not(#paste):not(#connect)").addEventListener("submit", (e) => this._add(e));
    root.getElementById("paste").addEventListener("submit", (e) => this._paste(e));
    root.getElementById("connect").addEventListener("submit", (e) => this._connect(e));
    root.querySelector("ha-card").addEventListener("click", (e) => this._click(e));
    root.querySelector("ha-card").addEventListener("change", (e) => this._tgSettings(e));
  }

  async _call(service, data, note = "") {
    const error = this.shadowRoot.querySelector(".error");
    const status = this.shadowRoot.querySelector(".note");
    error.textContent = "";
    status.textContent = note;
    try {
      await this._hass.callService("parcel_tracker", service, data);
      return true;
    } catch (err) {
      error.textContent = err.message;
      return false;
    } finally {
      status.textContent = "";
    }
  }

  // The form stands outside the list, so updates do not wipe what was pasted.
  _openPaste(number) {
    const form = this.shadowRoot.getElementById("paste");
    form.hidden = !number;
    if (form.dataset.for !== number) form.reset();
    form.dataset.for = number || "";
    if (!number) return;
    form.querySelector("h3").textContent = `Данные с сайта: ${number}`;
    form.scrollIntoView({ block: "center" });
    form.querySelector("textarea").focus();
  }

  async _paste(event) {
    event.preventDefault();
    const form = event.target;
    const data = { number: form.dataset.for, text: form.querySelector("textarea").value };
    if (await this._call("import_events", data)) {
      form.reset();
      this._openPaste("");
    }
  }

  _tgSettings(event) {
    if (!event.target.dataset?.tg) return;
    const box = this.shadowRoot.getElementById("telegram");
    this._call("telegram_mode", {
      mode: box.querySelector('[data-tg="mode"]').value,
      notify: box.querySelector('[data-tg="notify"]').checked,
    });
  }

  async _connect(event) {
    event.preventDefault();
    const form = event.target;
    const token = form.querySelector("input").value.trim();
    if (await this._call("telegram_connect", { token }, "Подключаю…")) form.reset();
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
    if (event.target.closest("[data-manual]")) {
      const number = event.target.closest("[data-number]")?.dataset.number;
      if (number) localStorage.setItem("parcel-tracker-manual", number);
      return;
    }
    if (event.target.closest("a.mark")) {
      event.preventDefault(); // it is meant for the carrier page
      alert("Перетащите эту кнопку на панель закладок, а нажимайте на сайте перевозчика.");
      return;
    }
    const button = event.target.closest("[data-act]");
    const row = event.target.closest("[data-number]");
    const number = row?.dataset.number;
    const chat = event.target.closest("[data-chat]")?.dataset.chat;
    if (button?.dataset.act === "tg-unblock") {
      this._call("telegram_unblock", { chat_id: chat });
      return;
    }
    if (button && chat) {
      this._call("telegram_access", { chat_id: chat, allow: button.dataset.act === "tg-yes" });
      return;
    }
    if (button?.dataset.act === "tab") {
      this._tab = button.dataset.tab;
      this._render();
      return;
    }
    if (button?.dataset.act === "tg-off") {
      if (confirm("Отключить Telegram-бота?")) this._call("telegram_connect", { token: "" });
      return;
    }
    if (button?.dataset.act === "paste") return this._openPaste(number);
    if (button?.dataset.act === "paste-close") return this._openPaste("");
    if (button) {
      this._act(button.dataset.act, number, button.dataset.status);
      return;
    }
    // A click anywhere else closes an open menu.
    if (this._menu) {
      this._menu = null;
      this._render();
      return;
    }
    if (!number || row.dataset.archived || !event.target.closest(".head, .sub")) return;
    this._toggle(number);
    this._render();
  }

  _act(act, number, status) {
    const key = number || "top";
    if (act === "log") {
      this._menu = null;
      this._toggle(number);
    } else if (act === "status-menu") {
      this._statusMenu = true;
    } else if (act === "menu") {
      this._statusMenu = false;
      this._menu = this._menu === key ? null : key;
    } else {
      this._menu = null;
      const name = () => this._find(number)?.attributes.parcel_name || "";
      if (act === "refresh") this._call("refresh", { number }, "Обновляю…");
      else if (act === "status") this._call("set_status", { number, status });
      else if (act === "refresh-all") this._call("refresh", {}, "Обновляю…");
      else if (act === "rename") {
        const value = prompt("Новое название", name())?.trim();
        if (value) this._call("add", { number, name: value });
      } else if (act === "alt") {
        const value = prompt(
          "Новый номер, который выдали при передаче посылки (например, в Почте Узбекистана). " +
          "Старый номер останется в истории.", this._find(number)?.attributes.alt_number || "")?.trim();
        if (value) this._call("add", { number, alt_number: value }, "Проверяю…");
      } else if (act === "remove") {
        if (confirm(`Удалить посылку ${number} вместе с историей?`))
          this._call("remove", { number });
      } else if (act === "archive") {
        this._archive = !this._archive;
      } else if (act === "settings") {
        history.pushState(null, "", "/config/integrations/integration/parcel_tracker");
        window.dispatchEvent(new CustomEvent("location-changed"));
      }
    }
    this._render();
  }

  _toggle(number) {
    this._open.has(number) ? this._open.delete(number) : this._open.add(number);
  }

  _find(number) {
    return Object.values(this._hass.states).find(
      (s) => s.attributes.parcel_tracker && s.attributes.tracking_number === number
    );
  }

  _topMenu(archived) {
    if (this._menu !== "top") return item("menu", "⋮", 'class="dots" aria-label="Меню"');
    return `${item("menu", "⋮", 'class="dots" aria-label="Меню"')}<div class="menu">
      ${item("refresh-all", "Обновить все")}
      ${item("archive", this._archive ? "Скрыть архив" : `Архив полученных (${archived})`)}
      ${this._hass.user?.is_admin ? item("settings", "Настройки") : ""}
    </div>`;
  }

  _parcelMenu() {
    // For carriers a program cannot read: the status seen on their site.
    if (this._statusMenu) {
      return `<div class="menu">${Object.entries(STATUSES)
        .map(([id, label]) => item("status", label, `data-status="${id}"`))
        .join("")}</div>`;
    }
    return `<div class="menu">
      ${item("refresh", "Обновить сейчас")}
      ${item("rename", "Переименовать")}
      ${item("alt", "Номер, выданный при передаче")}
      ${item("status-menu", "Задать статус вручную ›")}
      ${item("remove", "Удалить")}
    </div>`;
  }

  // The "История" line and, when unfolded, the log under it.
  _history(a) {
    const number = a.tracking_number;
    const open = this._open.has(number);
    const count = (a.events || []).length;
    const toggle = item("log", `${open ? "▾" : "▸"} История${count ? ` · событий: ${count}` : ""}`,
      `class="toggle" aria-expanded="${open}"`);
    const log = open
      ? `<div class="log"><div class="meta">${this._numbers(a)}</div>${this._log(a)}</div>`
      : "";
    return toggle + log;
  }

  // Every number the parcel has had, oldest first.
  _numbers(a) {
    const all = [a.tracking_number, ...(a.numbers || []).map((n) => n.number)];
    if (a.alt_number && !all.includes(a.alt_number)) all.push(a.alt_number);
    return `${all.length > 1 ? "Номера" : "Номер"}: ${all.map(esc).join(" → ")}`;
  }

  // One detailed log: every scan and every status change, grouped by day.
  _log(a) {
    const history = a.status_history || [];
    const used = new Set();
    const entries = (a.events || []).map((e) => {
      const change = history.find((h) => h.time === e.time);
      if (change) used.add(change);
      return { time: e.time, status: change?.status_name,
        text: e.text_ru || e.text, original: e.text,
        location: e.location, source: SOURCES[e.source] };
    });
    // Changes without a scan of their own ("stuck"), and the day it was added.
    for (const h of history)
      if (!used.has(h)) entries.push({ time: h.time, status: h.status_name, location: h.location });
    for (const n of a.numbers || [])
      entries.push({ time: n.at, status: undefined,
        text: `Выдан новый трек-номер ${n.number}. Старый: ${n.previous}` });
    if (a.added)
      entries.push({ time: a.added, text: `Добавлена в список под номером ${a.tracking_number}` });
    entries.sort((x, y) => new Date(y.time) - new Date(x.time));

    let day = "";
    return entries.map((e) => {
      const date = new Date(e.time);
      const current = date.toLocaleDateString("ru-RU",
        { day: "numeric", month: "long", year: "numeric" });
      const header = current === day ? "" : `<div class="day">${esc(current)}</div>`;
      day = current;
      const time = date.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
      const meta = [e.location, e.source].filter(Boolean).join(" · ");
      return `${header}<div class="entry">
        <span class="time">${esc(time)}</span>
        <div>
          ${e.status ? `<div class="change">Статус: ${esc(e.status)}</div>` : ""}
          ${e.text ? `<div title="${esc(e.original || "")}">${esc(e.text)}</div>` : ""}
          ${meta ? `<div class="meta">${esc(meta)}</div>` : ""}
        </div>
      </div>`;
    }).join("");
  }

  // The number issued when the parcel was handed to the local carrier.
  _handoff(a) {
    if (!a.alt_number) return "";
    const name = a.handoff?.carrier || "";
    const ru = /uzbekistan|uzpost|o.?zbekiston/i.test(name) ? "Почта Узбекистана" : name;
    const carrier = ru ? ` (${ru})` : "";
    return `<div class="src">Новый номер при передаче: <b>${esc(a.alt_number)}</b>${esc(carrier)}
      · старый: ${esc(a.tracking_number)}</div>`;
  }

  // Links go to the site that really has the parcel; before that, to where we look.
  _checked(a) {
    const sources = a.sources || [];
    const links = sources
      .map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noreferrer">${esc(s.name)} ↗</a>${tag(s.side)}`)
      .join(" · ");
    const found = sources.some((s) => s.found);
    const time = a.checked_at ? `проверено ${when(a.checked_at)}` : "ещё не проверено";
    const text = found
      ? `Найдено: ${links} · ${esc(time)}`
      : `Пока не найдено · ${esc(time)}${links ? ` · искать: ${links}` : ""}`;
    return `<div class="src">${text}</div>`;
  }

  // Official pages that only open in a person's browser.
  _manual(a) {
    // A source that fails now, and pages only a person can open while no
    // program source knows the parcel.
    const down = a.unavailable || [];
    const found = (a.sources || []).some((s) => s.found);
    const pages = [...down, ...(found ? [] : a.manual || [])];
    if (!pages.length) return "";
    const links = pages
      .map((p) => `<a href="${esc(p.url)}" data-manual target="_blank" rel="noreferrer">${
        esc(p.name)} ↗</a>${tag(p.side)}${p.note ? ` (${esc(p.note)})` : ""}`)
      .join(" · ");
    const names = pages.map((p) => esc(p.name)).join(", ");
    const done = (a.events || []).some((e) => e.source === "manual");
    const title = down.length
      ? `⚠ Источник недоступен: ${down.map((p) => esc(p.name)).join(", ")}. ` +
        "Проверить можно самому"
      : done ? "Данные внесены с сайта. Чтобы обновить, откройте его снова"
        : `⚠ Нужно ваше участие: ${names} не отвечает программе`;
    return `<div class="need"><div>${title}</div>
      <div>1. Откройте: ${links} и пройдите проверку, если спросят.</div>
      <div>2. Нажмите там закладку
        <a class="mark" href="${esc(bookmarklet(`${location.origin}/parcel-tracker`))}"
          title="Перетащите на панель закладок">📌 Отправить в HA</a>
        (один раз перетащите её на панель закладок).</div>
      ${item("paste", "или вставить текст вручную", 'class="toggle"')}
    </div>`;
  }

  // Lines sent by the bookmark: shown in the form, added only on the button.
  _takeImport() {
    const mark = "#parcel-import=";
    if (!location.hash.startsWith(mark)) return;
    let text = "";
    try {
      text = decodeURIComponent(location.hash.slice(mark.length));
    } catch {
      return;
    }
    const number = localStorage.getItem("parcel-tracker-manual");
    if (!number || !this._find(number)) return;
    history.replaceState(null, "", location.pathname);
    this._openPaste(number);
    this.shadowRoot.querySelector("#paste textarea").value = text.slice(0, 6000);
  }

  // Administrators see who asks for the bot and answer here.
  _telegram(tg) {
    if (!tg) return "";
    const rows = tg.chats.map((c) => `
      <div class="row" data-chat="${esc(c.id)}">
        <div class="head">
          <b>${esc(c.name)}</b>
          ${c.allowed ? item("tg-no", "Убрать доступ")
            : c.denied ? item("tg-unblock", "Разблокировать")
              : c.asked === false ? ""
                : `${item("tg-yes", "Да")}${item("tg-no", "Нет")}`}
        </div>
        <div class="sub">${c.username ? `@${esc(c.username)} · ` : ""}ID ${esc(c.id)} · ${
          c.allowed ? "доступ есть" : c.denied ? "заблокирован"
            : c.asked === false ? "разблокирован, ждём «Старт»" : "просит доступ"}</div>
      </div>`).join("");
    const link = tg.bot
      ? `<a href="https://t.me/${esc(tg.bot)}" target="_blank" rel="noreferrer">@${esc(tg.bot)} ↗</a>`
      : "";
    const mode = tg.mode || "input";
    const settings = `<div class="tg-settings">
      <label>Как работает бот
        <select data-tg="mode">
          <option value="input" ${mode === "input" ? "selected" : ""}>Только ввод посылок (по ТЗ)</option>
          <option value="full" ${mode === "full" ? "selected" : ""}>Ввод и просмотр посылок в боте</option>
        </select></label>
      <label class="check"><input type="checkbox" data-tg="notify"
        ${tg.notify !== false ? "checked" : ""}> Присылать уведомления о смене статуса</label>
    </div>`;
    return `<div class="section"><h3>Telegram</h3>
      <div class="src">Бот: ${link}. Откройте его и нажмите «Старт».</div>
      ${settings}
      ${item("tg-off", "Отключить бота", 'class="toggle"')}
      ${rows || '<div class="note">Запросов пока нет</div>'}</div>`;
  }

  _row(s) {
    const a = s.attributes;
    const number = a.tracking_number;
    const info = [a.location, a.last_event, when(a.last_event_time)]
      .filter(Boolean).join(" · ") || a.hint || "Данных пока нет";
    return `
      <div class="row ${s.state === "problem" ? "problem" : ""}" data-number="${esc(number)}">
        <div class="head">
          <b>${esc(a.parcel_name)}</b>
          <span class="badge">${esc(a.stuck ? "Застряла?" : a.status_name)}</span>
          <div class="wrap">
            ${item("menu", "⋮", 'class="dots" aria-label="Меню посылки"')}
            ${this._menu === number ? this._parcelMenu() : ""}
          </div>
        </div>
        <div class="sub">${esc(info)}</div>
        <div class="bar"><div style="width:${Number(a.progress)}%"></div></div>
        ${this._handoff(a)}
        ${this._checked(a)}
        ${this._manual(a)}
        ${this._history(a)}
      </div>`;
  }

  _archiveList(archive) {
    if (!this._archive) return "";
    const rows = archive.map((p) => {
      const number = p.tracking_number;
      return `
      <div class="row" data-number="${esc(number)}" data-archived="1">
        <div class="head">
          <b>${esc(p.parcel_name)}</b>
          ${item("remove", "Удалить")}
        </div>
        <div class="sub">${esc(number)} · получена ${esc(when(p.delivered_at))}</div>
        ${this._history(p)}
      </div>`;
    }).join("");
    return `<div class="section"><h3>Архив (${archive.length})</h3>${
      rows || '<div class="note">Архив пуст</div>'}</div>`;
  }

  _render() {
    const states = Object.values(this._hass.states);
    const parcels = states
      .filter((s) => s.attributes.parcel_tracker)
      .sort((a, b) => b.attributes.progress - a.attributes.progress);
    const archive = states.find((s) => s.attributes.parcel_tracker_summary)
      ?.attributes.archive || [];
    const tg = states.find((s) => s.attributes.parcel_tracker_summary)?.attributes.telegram;
    const tgHtml = this._telegram(tg);
    const tgBox = this.shadowRoot.getElementById("telegram");
    if (tgBox.innerHTML !== tgHtml) tgBox.innerHTML = tgHtml;
    // Telegram has its own tab, for administrators only.
    const admin = !!this._hass.user?.is_admin;
    const onTg = admin && this._tab === "telegram";
    const waiting = (tg?.chats || []).filter((c) => !c.allowed && !c.denied && c.asked !== false).length;
    const tabs = admin ? `<div class="tabs">${[["parcels", "Посылки"],
      ["telegram", `Telegram${waiting ? ` (${waiting})` : ""}`]]
      .map(([id, label]) => item("tab", label,
        `data-tab="${id}" class="tab ${(id === "telegram") === onTg ? "on" : ""}"`))
      .join("")}</div>` : "";
    const tabsBox = this.shadowRoot.getElementById("tabs");
    if (tabsBox.innerHTML !== tabs) tabsBox.innerHTML = tabs;
    const root = this.shadowRoot;
    tgBox.hidden = !onTg;
    root.getElementById("connect").hidden = !onTg || !!tg;
    root.getElementById("list").hidden = onTg;
    root.querySelector("form:not(#paste):not(#connect)").hidden = onTg;
    if (onTg) root.getElementById("paste").hidden = true;
    const inTransit = parcels.filter((s) => s.state !== "delivered").length;
    const title = `📦 ${this._config.title || "Посылки"} · ${inTransit} в пути`;
    const top = this._topMenu(archive.length);
    const active = parcels.map((s) => this._row(s)).join("") ||
      '<div class="note">Нет активных посылок</div>';
    const list = `<div class="section"><h3>Активные (${parcels.length})</h3>${active}</div>` +
      this._archiveList(archive);
    // HA calls this on every state change anywhere: redraw only real changes.
    if (title + top + list === this._shown) return;
    this._shown = title + top + list;
    this.shadowRoot.querySelector("h2").textContent = title;
    this.shadowRoot.getElementById("top").innerHTML = top;
    const box = this.shadowRoot.getElementById("list");
    const scroll = new Map([...box.querySelectorAll(".log")]
      .map((el) => [el.closest("[data-number]").dataset.number, el.scrollTop]));
    box.innerHTML = list;
    for (const el of box.querySelectorAll(".log"))
      el.scrollTop = scroll.get(el.closest("[data-number]").dataset.number) || 0;
  }
}

customElements.define("parcel-tracker-card", ParcelTrackerCard);

// Full page for the sidebar: a header with the menu button and the same card.
class ParcelTrackerPanel extends HTMLElement {
  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  _update() {
    if (!this.shadowRoot) {
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `
        <style>
          :host { display: block; min-height: 100vh;
            background: var(--primary-background-color);
            color: var(--primary-text-color); }
          header { display: flex; align-items: center; gap: 12px; height: 56px;
            padding: 0 12px; font-size: 20px;
            background: var(--app-header-background-color);
            color: var(--app-header-text-color);
            border-bottom: 1px solid var(--divider-color); }
          header button { font: inherit; font-size: 24px; padding: 4px 10px;
            border: none; background: none; color: inherit; cursor: pointer; }
          main { max-width: 640px; margin: 0 auto; padding: 16px; }
        </style>
        <header>
          <button type="button" aria-label="Боковое меню">☰</button>
          <span>Посылки</span>
        </header>
        <main><parcel-tracker-card></parcel-tracker-card></main>`;
      // Home Assistant opens or collapses its sidebar on this event.
      root.querySelector("header button").addEventListener("click", () =>
        this.dispatchEvent(
          new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })
        )
      );
      root.querySelector("parcel-tracker-card").setConfig({});
    }
    this.shadowRoot.querySelector("parcel-tracker-card").hass = this._hass;
  }
}

customElements.define("parcel-tracker-panel", ParcelTrackerPanel);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "parcel-tracker-card",
  name: "Трекер посылок",
  description: "Список посылок, архив и форма добавления",
});
