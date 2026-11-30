(() => {
  const list = document.getElementById("message-list");
  const form = document.getElementById("chat-form");
  if (!list || !form) return;
  const input = document.getElementById("chat-input");
  const currentUser = list.dataset.currentUser;
  let lastId = Math.max(0, ...Array.from(list.querySelectorAll("[data-id]")).map(el => Number(el.dataset.id)));
  const escapeText = value => String(value).replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
  const addMessage = msg => {
    const empty = document.getElementById("chat-empty");
    if (empty) empty.remove();
    const mine = msg.username === currentUser;
    const row = document.createElement("div");
    row.className = `message-row ${mine ? "mine" : ""}`;
    row.dataset.id = msg.id;
    const avatar = mine ? "" : `<div class="avatar small-avatar">${escapeText((msg.display_name || "?").slice(0,1).toUpperCase())}</div>`;
    const time = (msg.created_at || "").slice(11,16);
    row.innerHTML = `${avatar}<div class="message-bubble"><span class="message-name">${mine ? "You" : escapeText(msg.display_name)}</span><p>${escapeText(msg.body)}</p><time>${escapeText(time)} UTC</time></div>`;
    list.appendChild(row);
    list.scrollTop = list.scrollHeight;
    lastId = Math.max(lastId, Number(msg.id));
  };
  const refresh = async () => {
    try {
      const response = await fetch(`/api/messages?after=${lastId}`);
      if (!response.ok) return;
      const messages = await response.json();
      messages.forEach(addMessage);
    } catch (_) { /* A later poll will retry. */ }
  };
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const body = input.value.trim();
    if (!body) return;
    input.disabled = true;
    try {
      const response = await fetch("/api/messages", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({body})
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        alert(data.error || "Message could not be sent. Please try again.");
      } else {
        input.value = "";
        await refresh();
      }
    } catch (_) {
      alert("Connection issue. Please try again.");
    } finally {
      input.disabled = false;
      input.focus();
    }
  });
  list.scrollTop = list.scrollHeight;
  setInterval(refresh, 2500);
})();
      
