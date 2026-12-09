/* 人群卡片只拼固定消息；地点和价格仍交给现有智能体查询。 */
(() => {
  const containers = [...document.querySelectorAll("[data-personas]")];
  const dialog = $("#guide-dialog"), content = $("#guide-dialog-content");
  let personas = [], selected = null, blocked = false;
  const node = (tag, text, className = "") => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const cleanStart = value => String(value || "").replace(/[\r\n\u2028\u2029]/g, "").trim();
  const dateText = date => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

  function setBusy(value) {
    blocked = value;
    document.querySelectorAll("[data-persona], #persona-form button").forEach(b => b.disabled = value);
  }
  function renderCards() {
    for (const container of containers) {
      const grid = node("div", null, "persona-grid");
      for (const persona of personas) {
        const button = node("button", null, "persona-card");
        button.type = "button";
        button.dataset.persona = persona.id;
        const copy = node("span", null, "persona-copy");
        copy.append(node("b", persona.title), node("small", persona.subtitle));
        button.append(node("span", persona.emoji, "persona-emoji"), copy);
        grid.append(button);
      }
      container.replaceChildren(node("h3", "和谁去？点一个，我来排"), grid);
    }
    // 接口可能在聊天开始后才回来，不能让新卡片绕过等待锁。
    setBusy(blocked || busy);
  }
  function openPersona(id) {
    if (busy || blocked) return;
    selected = personas.find(p => p.id === id);
    if (!selected) return;
    const now = new Date(), date = new Date(now);
    if (now.getHours() >= 14) date.setDate(date.getDate() + 1);
    const form = node("form");
    form.id = "persona-form";
    // 空出发点用指定提示，其余约束仍交给原生表单检查。
    form.noValidate = true;
    const field = (labelText, name, type, value, attrs = {}) => {
      const label = node("label", labelText), input = node("input");
      input.name = name;
      input.type = type;
      input.value = value;
      input.required = true;
      for (const [key, val] of Object.entries(attrs)) input.setAttribute(key, val);
      label.append(input);
      form.append(label);
      return {label, input};
    };
    const start = field("从哪出发", "start", "text", cleanStart(localStorage.getItem("tg_last_start")), {
      maxlength: "30", placeholder: "地铁站、商场、学校都行，例如：五角场", "aria-describedby": "persona-start-error",
    });
    const error = node("span", "", "guide-error");
    error.id = "persona-start-error";
    error.setAttribute("role", "alert");
    start.label.append(error);
    start.input.addEventListener("input", () => { error.textContent = ""; });
    field("哪天", "date", "date", dateText(date), {min: dateText(now)});
    field("几点开始", "time", "time", selected.start_time);
    field("几个人", "people", "number", selected.people, {min: "1", max: "12", step: "1"});
    field("人均预算（元）", "budget", "number", selected.budget, {min: "50", max: "2000", step: "50"});
    const submit = node("button", "就按这个排", "guide-primary");
    submit.type = "submit";
    form.append(submit);
    const title = node("h2", `${selected.emoji} ${selected.title}`);
    title.id = "guide-dialog-title";
    content.replaceChildren(title, node("small", selected.plan, "persona-plan"), form);
    dialog.showModal();
  }
  document.addEventListener("click", e => {
    const button = e.target.closest("[data-persona]");
    if (button) openPersona(button.dataset.persona);
  });
  dialog.addEventListener("submit", e => {
    if (e.target.id !== "persona-form") return;
    e.preventDefault();
    if (busy || blocked || !selected) return;
    const form = e.target, startInput = form.elements.namedItem("start");
    const start = cleanStart(startInput.value);
    startInput.value = start;
    if (!start) {
      $("#persona-start-error").textContent = "先告诉我从哪出发";
      startInput.focus();
      return;
    }
    if (!form.reportValidity()) return;
    const values = new FormData(form);
    const message = `${values.get("date")} ${values.get("time")} 从${start}出发，${selected.who}，一共 ${values.get("people")} 个人。${selected.plan}。全程人均 ${values.get("budget")} 元以内，直接排`;
    localStorage.setItem("tg_last_start", start);
    dialog.close();
    selected = null;
    // 灵感页上选了别的城市：把城市说在前面，不然智能体会默认按上海找
    const city = window.TGGuides?.city?.() || "上海";
    send(city === "上海" ? message : `在${city}，${message}`);
  });
  window.TGPersonas = {setBusy};
  api("/api/inspire/personas").then(result => {
    personas = result.personas;
    renderCards();
  }).catch(() => {
    for (const container of containers) container.replaceChildren(node("p", "人群场景暂时没加载出来，请刷新再试。", "guide-empty"));
  });
})();
