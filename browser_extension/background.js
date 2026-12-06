/**
 * LifeAnalytics — RescueTime AI Chrome/Edge/Brave Background Service Worker (Manifest V3)
 *
 * - Tracks active tab domain, title & `tab.audible` (preserving lecture audio!)
 * - Queries `chrome.idle.queryState(120)`
 * - Skips incognito windows & sensitive banking/password domains locally
 * - Sends real-time heartbeats to `http://127.0.0.1:8000/api/v1/live/heartbeat`
 * - Enforces FocusTime Shield by redirecting `-2` distracting sites to `blocked.html`
 */

const DEFAULT_BACKEND = "https://lifeanalytics-api.onrender.com";
const HARD_BLOCKED_DOMAINS = [
  "facebook.com",
  "fb.com",
  "m.facebook.com",
  "web.facebook.com",
  "tiktok.com",
  "instagram.com",
  "threads.net",
  "x.com",
  "twitter.com",
  "netflix.com",
  "reddit.com",
  "twitch.tv",
  "9gag.com",
  "chess.com",
  "lichess.org",
  "poki.com",
  "crazygames.com",
  "itch.io",
  "steampowered.com",
  "epicgames.com",
  "riotgames.com",
  "roblox.com",
  "miniclip.com",
  "shopee.vn",
  "lazada.vn"
];
const LEVEL2_COMM_DOMAINS = [
  "messenger.com",
  "chat.zalo.me",
  "zalo.me",
  "web.telegram.org",
  "telegram.org",
  "discord.com"
];
let cachedFocusTime = {
  is_active: false,
  remaining_sec: 0,
  block_level: 1,
  blocked_domains: HARD_BLOCKED_DOMAINS,
  expiresAtMs: 0
};

function applyFocusTimeSnapshot(ft) {
  if (!ft || typeof ft !== "object") return;
  const rem = Math.max(0, Number(ft.remaining_sec || 0));
  const active = Boolean(ft.is_active) && rem > 0;
  cachedFocusTime = {
    is_active: active,
    remaining_sec: active ? rem : 0,
    block_level: Number(ft.block_level || 1),
    blocked_domains:
      Array.isArray(ft.blocked_domains) && ft.blocked_domains.length > 0
        ? ft.blocked_domains
        : HARD_BLOCKED_DOMAINS,
    expiresAtMs: active ? (Number(ft.expiresAtMs) > Date.now() ? Number(ft.expiresAtMs) : Date.now() + rem * 1000) : 0
  };
}

function persistFocusTimeSnapshot(ft) {
  applyFocusTimeSnapshot(ft);
  try {
    if (chrome.storage && chrome.storage.local && chrome.storage.local.set) {
      const maybePromise = chrome.storage.local.set({ focustimeCache: cachedFocusTime });
      if (maybePromise && typeof maybePromise.catch === "function") {
        maybePromise.catch(() => {});
      }
    }
  } catch (_) {}
}

function isCachedFocusTimeLive() {
  if (!cachedFocusTime.is_active) return false;
  if (cachedFocusTime.expiresAtMs > 0 && Date.now() >= cachedFocusTime.expiresAtMs) {
    cachedFocusTime.is_active = false;
    cachedFocusTime.remaining_sec = 0;
    return false;
  }
  return true;
}

function remainingCachedSeconds() {
  if (!isCachedFocusTimeLive()) return 0;
  if (cachedFocusTime.expiresAtMs > Date.now()) {
    return Math.max(1, Math.round((cachedFocusTime.expiresAtMs - Date.now()) / 1000));
  }
  return Math.max(0, Math.round(cachedFocusTime.remaining_sec || 0));
}

function matchesFocusBlock(rawUrl, domain, ftState) {
  const isShorts = String(rawUrl || "").toLowerCase().includes("youtube.com/shorts");
  const baseList =
    ftState.blocked_domains && ftState.blocked_domains.length > 0
      ? ftState.blocked_domains
      : HARD_BLOCKED_DOMAINS;
  const list =
    Number(ftState.block_level || 1) >= 2
      ? baseList.concat(LEVEL2_COMM_DOMAINS)
      : baseList;
  const matched = isShorts || list.some((bd) => domain === bd || domain.endsWith("." + bd));
  return { matched, isShorts };
}

function apiHeaders(apiKey, withJson) {
  const h = {};
  if (withJson) h["Content-Type"] = "application/json";
  if (apiKey) {
    if (apiKey.startsWith("la_dev_") || apiKey.startsWith("la_sess_")) {
      h["Authorization"] = `Bearer ${apiKey}`;
    } else {
      h["X-API-Key"] = apiKey;
    }
  }
  return h;
}

async function syncFocusTimeFromBackend(backendUrl, userId, apiKey) {
  try {
    const resp = await fetch(`${backendUrl}/api/v1/live/status?user_id=${encodeURIComponent(userId)}`, {
      headers: apiHeaders(apiKey, false)
    });
    if (!resp || !resp.ok) return false;
    const data = await resp.json();
    if (data && data.focustime) {
      persistFocusTimeSnapshot(data.focustime);
      return true;
    }
  } catch (_) {}
  return false;
}

try {
  if (chrome.storage && chrome.storage.local && chrome.storage.local.get) {
    const initGet = chrome.storage.local.get(["focustimeCache"]);
    if (initGet && typeof initGet.then === "function") {
      initGet.then((res) => {
        if (res && res.focustimeCache) applyFocusTimeSnapshot(res.focustimeCache);
      }).catch(() => {});
    }
  }
  if (chrome.storage && chrome.storage.onChanged) {
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area === "local" && changes.focustimeCache && changes.focustimeCache.newValue) {
        applyFocusTimeSnapshot(changes.focustimeCache.newValue);
      }
    });
  }
} catch (_) {}

const PRIVACY_SKIP_KEYWORDS = [
  "1password",
  "bitwarden",
  "lastpass",
  "vietcombank",
  "techcombank",
  "mbbank",
  "banking"
];

function extractDomain(rawUrl) {
  try {
    const u = new URL(rawUrl);
    if (u.protocol !== "http:" && u.protocol !== "https:") return "";
    return u.hostname.replace(/^www\./, "").toLowerCase();
  } catch (_) {
    return "";
  }
}

function shouldSkipPrivacy(url, title) {
  const combined = `${url || ""} ${title || ""}`.toLowerCase();
  return PRIVACY_SKIP_KEYWORDS.some((kw) => combined.includes(kw));
}

async function pollPendingPairSession() {
  try {
    if (!chrome.storage || !chrome.storage.local) return;
    const st = await chrome.storage.local.get(["pendingPair"]);
    const pending = st && st.pendingPair;
    if (!pending || !pending.pairCode || !pending.claimVerifier) return;
    if (pending.expiresAtMs && Date.now() > Number(pending.expiresAtMs)) {
      await chrome.storage.local.remove("pendingPair");
      return;
    }
    const backendUrl = String(pending.backendUrl || DEFAULT_BACKEND).replace(/\/$/, "");
    const resp = await fetch(`${backendUrl}/api/v1/auth/pair-sessions/claim`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pair_code: pending.pairCode,
        claim_verifier: pending.claimVerifier
      })
    });
    if (resp.status === 410) {
      await chrome.storage.local.remove("pendingPair");
      return;
    }
    if (!resp.ok) return;
    const data = await resp.json();
    if (data && data.status === "approved" && data.device_token) {
      await chrome.storage.local.set({
        apiKey: data.device_token,
        userEmail: data.email || "",
        userDisplayName: data.display_name || ""
      });
      await chrome.storage.local.remove("pendingPair");
      await sendActiveTabHeartbeat();
    }
  } catch (_) {}
}

async function sendActiveTabHeartbeat() {
  try {
    await pollPendingPairSession();
    const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (!tabs || tabs.length === 0) return;
    const tab = tabs[0];
    if (!tab || tab.incognito || !tab.url) return;
    const cfg = await chrome.storage.local.get(["backendUrl", "userId", "apiKey", "focustimeCache"]);
    const backendUrl = (cfg.backendUrl || DEFAULT_BACKEND).replace(/\/$/, "");
    const userId = cfg.userId || "local_user";
    const apiKey = cfg.apiKey || "";
    if (!apiKey && backendUrl.startsWith("https://")) {
      return;
    }
    if (!cachedFocusTime.is_active && cfg.focustimeCache) {
      applyFocusTimeSnapshot(cfg.focustimeCache);
    }

    if (tab.url.startsWith("chrome://") || tab.url.startsWith("chrome-extension://")) {
      await syncFocusTimeFromBackend(backendUrl, userId, apiKey);
      return;
    }

    const domain = extractDomain(tab.url);
    if (!domain || shouldSkipPrivacy(tab.url, tab.title)) return;

    // Fast Hyper-Focus check with fresh backend verification (prevents stale lockout after Stop)
    if (isCachedFocusTimeLive() && matchesFocusBlock(tab.url, domain, cachedFocusTime).matched) {
      await syncFocusTimeFromBackend(backendUrl, userId, apiKey);
      const recheck = matchesFocusBlock(tab.url, domain, cachedFocusTime);
      if (isCachedFocusTimeLive() && recheck.matched && tab.id) {
        fetch(`${backendUrl}/api/v1/focustime/record-block`, {
          method: "POST",
          headers: apiHeaders(apiKey, true),
          body: JSON.stringify({ user_id: userId, blocked_target: recheck.isShorts ? "youtube.com/shorts" : domain })
        }).catch(() => {});
        const shieldUrl = chrome.runtime.getURL(
          `blocked.html?domain=${encodeURIComponent(domain)}&rem=${encodeURIComponent(remainingCachedSeconds())}`
        );
        await chrome.tabs.update(tab.id, { url: shieldUrl });
        return;
      }
    }

    const idleState = await chrome.idle.queryState(120);
    const idleSeconds = idleState === "active" ? 0.0 : 125.0;

    const resp = await fetch(`${backendUrl}/api/v1/live/heartbeat`, {
      method: "POST",
      headers: apiHeaders(apiKey, true),
      body: JSON.stringify({
        user_id: userId,
        source: "browser_extension",
        app_name: "Google Chrome",
        domain: domain,
        window_title: tab.title || domain,
        url: tab.url,
        idle_seconds: idleSeconds,
        is_audible: Boolean(tab.audible),
        timestamp: new Date().toISOString()
      })
    });

    if (!resp.ok) return;
    const data = await resp.json();
    if (data && data.focustime) {
      persistFocusTimeSnapshot(data.focustime);
    }
    if (data && data.focustime && data.focustime.is_active && data.focustime.should_block && tab.id) {
      const shieldUrl = chrome.runtime.getURL(
        `blocked.html?domain=${encodeURIComponent(domain)}&rem=${encodeURIComponent(data.focustime.remaining_sec || 0)}`
      );
      await chrome.tabs.update(tab.id, { url: shieldUrl });
    }
  } catch (_) {
    // Backend offline — fail silently without interrupting browsing
  }
}

chrome.tabs.onActivated.addListener(() => {
  sendActiveTabHeartbeat();
});

chrome.tabs.onUpdated.addListener((_tabId, changeInfo) => {
  if (changeInfo.status === "complete" || changeInfo.title) {
    sendActiveTabHeartbeat();
    setTimeout(pollPendingPairSession, 2500);
  }
});

chrome.windows.onFocusChanged.addListener((windowId) => {
  if (windowId !== chrome.windows.WINDOW_ID_NONE) {
    sendActiveTabHeartbeat();
  }
});

chrome.alarms.create("lifeanalytics_heartbeat", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "lifeanalytics_heartbeat") {
    sendActiveTabHeartbeat();
  }
});

setInterval(sendActiveTabHeartbeat, 3000);
