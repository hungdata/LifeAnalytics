(function () {
  try {
    chrome.storage.local.get(["dashboardUrl"]).then((cfg) => {
      const el = document.getElementById("backToDashboard");
      if (el && cfg && cfg.dashboardUrl) el.href = cfg.dashboardUrl;
    });
  } catch (_) {}

  const params = new URLSearchParams(window.location.search);
  const dom = params.get("domain");
  const remRaw = Number(params.get("rem") || 0);

  if (dom) {
    document.getElementById("blockedDomain").textContent = dom;
  }

  let remSec = Number.isFinite(remRaw) && remRaw > 0 ? Math.round(remRaw) : 0;
  const hadTimer = remSec > 0;
  const timerEl = document.getElementById("remTimer");

  function renderClock() {
    if (remSec <= 0) {
      timerEl.textContent = hadTimer
        ? "Phiên bảo vệ đã hoàn tất"
        : "Đang bảo vệ phiên làm việc";
      return;
    }
    const h = Math.floor(remSec / 3600);
    const m = Math.floor((remSec % 3600) / 60);
    const s = remSec % 60;
    const fmt = h > 0
      ? `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
      : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    timerEl.textContent = `Còn lại ${fmt}`;
  }

  renderClock();
  if (remSec > 0) {
    const intervalId = setInterval(() => {
      if (remSec > 0) {
        remSec -= 1;
        renderClock();
      } else {
        clearInterval(intervalId);
      }
    }, 1000);
  }
})();
