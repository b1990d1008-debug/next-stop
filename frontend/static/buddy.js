/* 旅伴：选一个表情、起个名字，每份行程顶上的寄语由它落款。
   寄语的正文是后台按天气和行程数据写的（app/buddy.py），这里只管"是谁说的"。
   名字是用户写的，一律用 textContent 放进页面。 */
(() => {
  const BUDDIES = [["🐱", "团子"], ["🐶", "阿旺"], ["🦊", "小狐"], ["🐼", "滚滚"], ["🐰", "糯米"], ["🤖", "小机"]];
  const dialog = $("#guide-dialog"), content = $("#guide-dialog-content");
  let canRead = true, canWrite = true, unsavedBuddy = null, welcomeCard = null;
  const node = (tag, text, className = "") => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };

  // 浏览器限制存储时只尝试一次，本页仍可选旅伴，不假称已经保存到下次。
  function read(key) {
    if (!canRead) return null;
    try { return localStorage.getItem(key); }
    catch { canRead = false; canWrite = false; return null; }
  }
  function write(key, value) {
    if (!canWrite) return false;
    try { localStorage.setItem(key, value); return true; }
    catch { canWrite = false; return false; }
  }
  function storageNotice() {
    if (canWrite || $("#buddy-storage-notice")) return;
    const notice = node("p", "当前浏览器无法完整保存设置；本页仍可用，刷新后可能恢复默认。", "soft");
    notice.id = "buddy-storage-notice";
    notice.setAttribute("role", "status");
    ($("#welcome") || $("#messages") || $("#head"))?.append(notice);
  }
  function finishPicker(done) {
    // 顶栏和欢迎区是同一个选择；完成任一入口后撤下旧欢迎表单。
    welcomeCard?.remove();
    welcomeCard = null;
    done();
    storageNotice();
  }

  // 没选过，或者存的东西坏了：默认就是 🐱 团子
  function buddy() {
    if (unsavedBuddy) return unsavedBuddy;
    try {
      const saved = JSON.parse(read("tg_buddy") || "null");
      const name = typeof saved?.name === "string" ? saved.name.trim().slice(0, 8) : "";
      if (saved && name && BUDDIES.some(([emoji]) => emoji === saved.emoji)) return {emoji: saved.emoji, name};
    } catch { /* 存坏了就用默认的 */ }
    return {emoji: BUDDIES[0][0], name: BUDDIES[0][1]};
  }
  // 换了旅伴：顶栏的按钮、行程上寄语的表情和落款跟着变；寄语的正文不变
  function refresh() {
    const now = buddy();
    $("#buddy").replaceChildren(node("span", now.emoji), node("span", " " + now.name, "buddy-name"));
    storageNotice();
    const note = $(".buddy-note");
    if (!note) return;
    note.querySelector(".buddy-face").textContent = now.emoji;
    note.querySelector("small").textContent = `—— ${now.name}`;
  }
  // 行程头部最下面的寄语。以前存下来的行程没有寄语，就不显示。看别人的攻略时落款用自己的旅伴。
  function renderNote(it) {
    $(".buddy-note")?.remove();
    storageNotice();
    if (typeof it.buddy_note !== "string" || !it.buddy_note) return;
    const now = buddy(), note = node("div", null, "buddy-note");
    note.append(node("span", now.emoji, "buddy-face"), node("p", it.buddy_note), node("small", `—— ${now.name}`));
    $("#head").append(note);
  }

  // 选旅伴的小表单：欢迎区里一张卡片，或者点顶栏按钮时放进弹层。done() 在选完或点"以后再说"之后调用。
  function picker(done, titleId = "") {
    const now = buddy(), form = node("form", null, "buddy-picker");
    const title = node("b", "选一个旅伴，它会在每份行程上给你留句话");
    const faces = node("div", null, "buddy-faces"), name = node("input"), actions = node("div", null, "buddy-actions");
    const ok = node("button", "就它了", "guide-primary"), later = node("button", "以后再说", "buddy-later");
    let chosen = now.emoji;
    if (titleId) title.id = titleId;
    name.maxLength = 8;
    name.value = now.name;
    name.setAttribute("aria-label", "旅伴的名字");
    for (const [emoji, fallback] of BUDDIES) {
      const face = node("button", emoji, "buddy-face-pick");
      face.type = "button";
      face.setAttribute("aria-label", fallback);
      face.setAttribute("aria-pressed", String(emoji === chosen));
      // 点一个表情，名字框里就换成它的默认名字（还可以再改）
      face.addEventListener("click", () => {
        chosen = emoji;
        name.value = fallback;
        faces.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b === face)));
      });
      faces.append(face);
    }
    ok.type = "submit";
    later.type = "button";
    later.addEventListener("click", () => {
      write("tg_buddy_asked", "1");
      finishPicker(done);
    });
    form.addEventListener("submit", e => {
      e.preventDefault();
      const fallback = BUDDIES.find(([emoji]) => emoji === chosen)[1];
      // 名字空着就用这个表情的默认名字
      const selected = {emoji: chosen, name: name.value.trim().slice(0, 8) || fallback};
      const saved = write("tg_buddy", JSON.stringify(selected));
      write("tg_buddy_asked", "1");
      unsavedBuddy = saved ? null : selected;
      refresh();
      finishPicker(done);
    });
    actions.append(ok, later);
    form.append(title, faces, name, actions);
    return form;
  }

  $("#buddy").addEventListener("click", () => {
    content.replaceChildren(picker(() => dialog.close(), "guide-dialog-title"));
    dialog.showModal();
  });
  refresh();
  // 第一次来：欢迎区最上面问一次。选了或点了"以后再说"就不再问
  if (read("tg_buddy_asked") !== "1" && $("#welcome")) {
    welcomeCard = picker(() => {});
    $("#welcome").prepend(welcomeCard);
  }
  storageNotice();
  window.TGBuddy = {renderNote};
})();
