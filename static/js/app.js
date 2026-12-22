(function () {
  window.showToast = function (msg) {
    let el = document.getElementById("apex-toast");
    if (!el) { el = document.createElement("div"); el.id = "apex-toast"; document.body.appendChild(el); }
    el.textContent = msg;
    el.className = "toast show";
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove("show"), 3500);
  };
  document.addEventListener("DOMContentLoaded", () => {
    const openBtn = document.getElementById("menu-btn");
    const closeBtn = document.getElementById("drawer-close");
    const drawer = document.getElementById("apex-drawer");
    const backdrop = document.getElementById("drawer-backdrop");
    if (openBtn && drawer && backdrop) {
      openBtn.addEventListener("click", () => { drawer.classList.add("open"); backdrop.classList.add("open"); });
      if (closeBtn) closeBtn.addEventListener("click", () => { drawer.classList.remove("open"); backdrop.classList.remove("open"); });
      backdrop.addEventListener("click", () => { drawer.classList.remove("open"); backdrop.classList.remove("open"); });
    }
    const fab = document.getElementById("support-fab");
    const modal = document.getElementById("support-modal");
    if (fab && modal) fab.addEventListener("click", () => modal.classList.toggle("open"));
  });
})();
