// Shared by every page that acts for a rider.
//
// Asks the server who is signed in, then fills each [data-bigo-id] field with the ID
// that account linked and makes it read-only. Elements marked data-show-when="..."
// show only for the matching state: anonymous, unlinked or linked.
//
// This only keeps a page from offering an ID the account cannot use. Every request
// is still checked on the server.
(function () {
  async function whoAmI() {
    try {
      const res = await fetch("/api/me", {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) throw new Error(String(res.status));
      return await res.json();
    } catch (_) {
      return { logged_in: false, username: null, bigo_id: null };
    }
  }

  function stateOf(me) {
    if (!me.logged_in) return "anonymous";
    return me.bigo_id ? "linked" : "unlinked";
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const me = await whoAmI();
    const state = stateOf(me);
    const account = { ...me, state };
    window.x3Account = account;

    document.querySelectorAll("[data-bigo-id]").forEach((field) => {
      field.value = me.bigo_id || "";
      field.readOnly = Boolean(me.bigo_id);
    });

    document.querySelectorAll("[data-show-when]").forEach((el) => {
      const states = el.dataset.showWhen.split(/\s+/);
      el.hidden = !states.includes(state);
    });

    document.dispatchEvent(new CustomEvent("x3:account", { detail: account }));
  });
})();
