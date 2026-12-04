/**
 * LifeAnalytics — RescueTime AI Chrome/Edge/Brave Background Service Worker (Manifest V3)
 *
 * - Tracks active tab domain, title & `tab.audible` (preserving lecture audio!)
 * - Queries `chrome.idle.queryState(120)`
 * - Skips incognito windows & sensitive banking/password domains locally
 * - Sends real-time heartbeats to `http://127.0.0.1:8000/api/v1/live/heartbeat`
 * - Enforces FocusTime Shield by redirecting `-2` distracting sites to `blocked.html`
 */

const DEFAULT_BACKEND = "http://127.0.0.1:8000";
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
let cachedFocusTime = { is_active: false, remaining_sec: 0, block_level: 1, blocked_domains: HARD_BLOCKED_DOMAINS };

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

async function sendActiveTabHeartbeat() {
  try {
    const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (!tabs || tabs.length === 0) return;
    const tab = tabs[0];
    if (!tab || tab.incognito || !tab.url) return;
    if (tab.url.startsWith("chrome://") || tab.url.startsWith("chrome-extension://")) return;

    const domain = extractDomain(tab.url);
    if (!domain || shouldSkipPrivacy(tab.url, tab.title)) return;

    // Instant <50ms local Hyper-Focus check using cached FocusTime state
    const isShorts = tab.url.toLowerCase().includes("youtube.com/shorts");
    const list = (cachedFocusTime.blocked_domains && cachedFocusTime.blocked_domains.length > 0)
      ? cachedFocusTime.blocked_domains
      : HARD_BLOCKED_DOMAINS;
    const matchesHardBlock = isShorts || list.some((bd) => domain === bd || domain.endsWith("." + bd));
    if (cachedFocusTime.is_active && matchesHardBlock && tab.id) {
      const shieldUrl = chrome.runtime.getURL(
        `blocked.html?domain=${encodeURIComponent(domain)}&rem=${encodeURIComponent(cachedFocusTime.remaining_sec || 0)}`
      );
      await chrome.tabs.update(tab.id, { url: shieldUrl });
      return;
    }

    const idleState = await chrome.idle.queryState(120);
    const idleSeconds = idleState === "active" ? 0.0 : 125.0;

    const cfg = await chrome.storage.local.get(["backendUrl", "userId"]);
    const backendUrl = (cfg.backendUrl || DEFAULT_BACKEND).replace(/\/$/, "");
    const userId = cfg.userId || "local_user";

    const resp = await fetch(`${backendUrl}/api/v1/live/heartbeat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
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
      cachedFocusTime = data.focustime;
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
