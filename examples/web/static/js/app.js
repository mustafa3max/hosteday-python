/* Main SPA controller for HosteDay Auctions Web App */

import { applyDomTranslations, getSavedLang, t } from "./i18n.js";
import { WebPushManager } from "./push.js";
import { BrowserRealtimeClient } from "./realtime.js";

const state = {
  lang: getSavedLang(),
  theme: localStorage.getItem("hosteday_theme") === "light" ? "light" : "dark",
  user: null,
  publicConfig: null,
  online: true,
  activeView: "auctions",
  auctions: [],
  activeAuction: null,
  activePresenceChannel: null,
  currentPrice: 0,
  highestBidder: "—",
  endsAtUtc: null,
  participants: new Map(),
  bidActivity: [],
  notes: [],
  notesPage: 1,
  notesLastPage: 1,
  notesFilter: "all",
  notesLoaded: false,
  notifications: [],
  unreadNotifs: 0,
  boundPrivateUserChannel: null,
};

const $ = (id) => document.getElementById(id);

function showToast(level, message) {
  const container = $("toastContainer");
  const el = document.createElement("div");
  el.className = `toast toast-${level}`;
  el.textContent = message;
  container.prepend(el);
  setTimeout(() => el.remove(), 4200);
}

async function api(url, options = {}) {
  const resp = await fetch(url, options);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || `Request failed (${resp.status})`);
  }
  return data;
}

function formatPrice(val) {
  if (val === null || val === undefined || val === "") {
    return t(state.lang, "market_price_tbd");
  }
  const num = Number(val);
  if (Number.isNaN(num)) return String(val);
  return Number.isInteger(num) ? `$${num.toLocaleString()}` : `$${num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function renderAvatar(el, user) {
  el.innerHTML = "";
  const initial = ((user?.name || user?.email || "U").trim()[0] || "U").toUpperCase();
  if (user?.avatar_url) {
    const img = document.createElement("img");
    img.src = user.avatar_url;
    img.alt = user.name || "Avatar";
    img.onerror = () => {
      el.textContent = initial;
    };
    el.appendChild(img);
  } else {
    el.textContent = initial;
  }
}

/* ------------------------------------------------------------------ */
/* Theme & Language                                                   */
/* ------------------------------------------------------------------ */

function applyTheme(mode) {
  state.theme = mode;
  localStorage.setItem("hosteday_theme", mode);
  document.documentElement.setAttribute("data-theme", mode);
  $("themeToggleBtn").textContent = t(state.lang, mode === "dark" ? "theme_to_light" : "theme_to_dark");
  $("setDarkThemeBtn").className = mode === "dark" ? "primary-btn" : "secondary-btn";
  $("setLightThemeBtn").className = mode === "light" ? "primary-btn" : "secondary-btn";
}

function applyLanguage(lang) {
  state.lang = lang;
  localStorage.setItem("hosteday_lang", lang);
  applyDomTranslations(lang);
  $("langToggleBtn").textContent = t(lang, "lang_switch_btn");
  $("setArLangBtn").className = lang === "ar" ? "primary-btn" : "secondary-btn";
  $("setEnLangBtn").className = lang === "en" ? "primary-btn" : "secondary-btn";
  applyTheme(state.theme);
  updateConnectionUi(state.online);
  renderParticipants();
  renderBidActivity();
  renderNotes();
  renderProfile();
  renderLiveBadge(realtime.connected);
}

function updateConnectionUi(isOnline) {
  state.online = isOnline;
  const badge = $("statusBadge");
  badge.className = `status-pill ${isOnline ? "status-online" : "status-offline"}`;
  $("statusText").textContent = t(state.lang, isOnline ? "status_connected" : "status_offline");
}

function renderLiveBadge(connected) {
  const badge = $("liveBadge");
  badge.className = `status-pill ${connected ? "status-online" : "status-offline"}`;
  badge.textContent = t(state.lang, connected ? "auctions_status_live" : "auctions_status_paused");
}

/* ------------------------------------------------------------------ */
/* Notifications & Web Push                                           */
/* ------------------------------------------------------------------ */

function recordNotification({ title, body }) {
  const time = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  state.notifications.unshift({ title, body, time });
  if (state.activeView !== "notifications") {
    state.unreadNotifs += 1;
    updateUnreadBadge();
  }
  renderNotifications();
  showToast("info", body ? `${title}: ${body}` : title);
}

function updateUnreadBadge() {
  const badge = $("notifUnreadBadge");
  if (state.unreadNotifs > 0) {
    badge.textContent = String(state.unreadNotifs);
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }
}

function renderNotifications() {
  const feed = $("notifFeed");
  const empty = $("notifEmptyState");
  feed.innerHTML = "";
  if (state.notifications.length === 0) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");
  for (const item of state.notifications) {
    const card = document.createElement("div");
    card.className = "card notif-card";
    card.innerHTML = `
      <div class="notif-card-top">
        <strong class="section-title" style="margin:0"></strong>
        <span class="muted-text small-text"></span>
      </div>
      <p class="muted-text"></p>
    `;
    card.querySelector("strong").textContent = item.title;
    card.querySelector("span").textContent = item.time;
    card.querySelector("p").textContent = item.body || "";
    feed.appendChild(card);
  }
}

const pushManager = new WebPushManager({
  onForegroundNotification: (n) => recordNotification(n),
});

const realtime = new BrowserRealtimeClient({
  onConnectionChange: (connected) => renderLiveBadge(connected),
});

async function bindUserNotificationChannels() {
  if (!state.publicConfig?.realtime?.enabled) return;

  const onNotif = ({ data }) => {
    const nested = data?.data && typeof data.data === "object" ? data.data : {};
    const merged = { ...nested, ...data };
    recordNotification({
      title: merged.title || merged.subject || "HosteDay",
      body: merged.body || merged.message || "",
    });
  };

  await realtime.subscribe("announcements", {
    NotificationReceived: onNotif,
    "notification.received": onNotif,
    NotificationSent: onNotif,
  });

  if (state.boundPrivateUserChannel) {
    realtime.unsubscribe(state.boundPrivateUserChannel);
    state.boundPrivateUserChannel = null;
  }

  if (state.user?.id) {
    const priv = `private-user.${state.user.id}`;
    state.boundPrivateUserChannel = priv;
    await realtime.subscribe(priv, {
      NotificationReceived: onNotif,
      "notification.received": onNotif,
      NotificationSent: onNotif,
    });
  }
}

/* ------------------------------------------------------------------ */
/* Navigation & Auth State                                            */
/* ------------------------------------------------------------------ */

function showAuthCard(cardId) {
  ["loginCard", "registerCard", "forgotCard"].forEach((id) => {
    $(id).classList.toggle("hidden", id !== cardId);
  });
}

function setAuthenticatedUser(user) {
  state.user = user;
  if (user) {
    $("authScreen").classList.add("hidden");
    $("appShell").classList.remove("hidden");
    renderProfile();
    if (state.publicConfig?.realtime?.enabled) {
      realtime.connect(state.publicConfig.realtime.wsUrl);
      bindUserNotificationChannels();
    }
    if (pushManager.isSupported && Notification.permission !== "granted") {
      $("enablePushBtn").classList.remove("hidden");
    }
    $("pushToggleCheckbox").checked = Boolean(pushManager.token);
    loadAuctions();
  } else {
    $("appShell").classList.add("hidden");
    $("authScreen").classList.remove("hidden");
    showAuthCard("loginCard");
    realtime.disconnect();
  }
}

function switchView(viewName) {
  state.activeView = viewName;
  document.querySelectorAll(".page-view").forEach((sec) => {
    sec.classList.toggle("hidden", sec.id !== `view-${viewName}`);
  });
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  closeMobileSidebar();

  if (viewName === "notifications") {
    state.unreadNotifs = 0;
    updateUnreadBadge();
  } else if (viewName === "notes" && !state.notesLoaded) {
    loadNotes(1);
  }
}

function closeMobileSidebar() {
  $("sidebar").classList.remove("open");
  $("sidebarBackdrop").classList.add("hidden");
}

/* ------------------------------------------------------------------ */
/* Live Auctions                                                      */
/* ------------------------------------------------------------------ */

function setBiddingEnabled(enabled) {
  document.querySelectorAll(".bid-action").forEach((b) => (b.disabled = !enabled));
  $("customBidInput").disabled = !enabled;
  $("customBidBtn").disabled = !enabled;
}

function updateAuctionPriceUi(amount, bidder) {
  state.currentPrice = Number(amount) || 0;
  $("auctionPrice").textContent = formatPrice(state.currentPrice);
  if (bidder) {
    state.highestBidder = bidder;
    $("highestBidderLabel").textContent = t(state.lang, "auctions_highest_bidder", { name: bidder });
  }
}

function renderParticipants() {
  const list = $("participantsList");
  list.innerHTML = "";
  $("participantsTitle").textContent = t(state.lang, "auctions_participants_title", {
    count: state.participants.size,
  });
  if (state.participants.size === 0) {
    const li = document.createElement("li");
    li.className = "muted-text";
    li.textContent = t(state.lang, "auctions_participants_empty");
    list.appendChild(li);
    return;
  }
  for (const info of state.participants.values()) {
    const name = info.name || info.display_name || info.email || (state.lang === "ar" ? "عضو" : "Guest");
    const li = document.createElement("li");
    li.textContent = `●  ${name}`;
    list.appendChild(li);
  }
}

function renderBidActivity() {
  const list = $("activityList");
  list.innerHTML = "";
  if (state.bidActivity.length === 0) {
    const li = document.createElement("li");
    li.className = "muted-text";
    li.textContent = t(state.lang, "auctions_activity_empty");
    list.appendChild(li);
    return;
  }
  for (const entry of state.bidActivity) {
    const li = document.createElement("li");
    const msgSpan = document.createElement("span");
    msgSpan.textContent = t(state.lang, "auctions_bid_row", {
      bidder: entry.bidder,
      amount: formatPrice(entry.amount),
    });
    const timeSpan = document.createElement("span");
    timeSpan.className = "muted-text small-text";
    timeSpan.textContent = entry.time;
    li.append(msgSpan, timeSpan);
    list.appendChild(li);
  }
}

async function loadAuctions() {
  $("auctionTitle").textContent = t(state.lang, "auctions_loading");
  setBiddingEnabled(false);
  try {
    const data = await api("/bff/auctions");
    state.auctions = data.items || [];
    const sel = $("auctionSelect");
    sel.innerHTML = "";
    for (const a of state.auctions) {
      const opt = document.createElement("option");
      opt.value = String(a.id);
      opt.textContent = a.title || `Auction #${a.id}`;
      sel.appendChild(opt);
    }
    if (state.auctions.length === 0) {
      state.activeAuction = null;
      state.endsAtUtc = null;
      $("auctionTitle").textContent = t(state.lang, "auctions_empty");
      $("auctionPrice").textContent = "—";
      $("auctionTimer").textContent = "--:--";
      return;
    }
    await selectAuction(state.auctions[0]);
  } catch (err) {
    showToast("error", err.message);
  }
}

async function selectAuction(auction) {
  if (state.activePresenceChannel) {
    realtime.unsubscribe(state.activePresenceChannel);
    state.activePresenceChannel = null;
  }

  state.activeAuction = auction;
  state.participants.clear();
  state.bidActivity = [];
  renderParticipants();
  renderBidActivity();

  $("auctionTitle").textContent = auction.title || `Auction #${auction.id}`;
  const price = Math.max(Number(auction.current_price || 0), Number(auction.starting_price || 0));
  updateAuctionPriceUi(price, auction.winner_name || "—");
  state.endsAtUtc = auction.ends_at ? new Date(auction.ends_at) : null;
  tickCountdown();
  setBiddingEnabled(true);

  const roomName = `auction.${auction.id}`;
  const presenceName = `presence-${roomName}`;
  state.activePresenceChannel = presenceName;

  const onBid = ({ data }) => {
    const p = data?.payload || data?.data || data || {};
    const amt = Number(p.amount || p.current_price || 0);
    const bidder = p.bidder_name || p.winner_name || "—";
    if (amt > state.currentPrice) {
      updateAuctionPriceUi(amt, bidder);
    }
    state.bidActivity.unshift({
      bidder,
      amount: amt,
      time: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    });
    renderBidActivity();
  };

  await realtime.subscribe(presenceName, {
    [roomName]: onBid,
    AuctionBidPlaced: onBid,
    "client-new-bid": onBid,
    "pusher:subscription_succeeded": ({ members }) => {
      state.participants = members;
      renderParticipants();
    },
    "pusher:member_added": ({ members }) => {
      state.participants = members;
      renderParticipants();
    },
    "pusher:member_removed": ({ members }) => {
      state.participants = members;
      renderParticipants();
    },
  });

  try {
    const bidsRes = await api(`/bff/auctions/${encodeURIComponent(auction.id)}/bids`);
    for (const row of bidsRes.items || []) {
      const amt = Number(row.amount || 0);
      state.bidActivity.push({
        bidder: row.bidder_name || "—",
        amount: amt,
        time: "",
      });
      if (amt > state.currentPrice) {
        updateAuctionPriceUi(amt, row.bidder_name || "—");
      }
    }
    renderBidActivity();
  } catch (_err) {
    // non-fatal
  }
}

async function submitBid(targetAmount, increment) {
  if (!state.activeAuction) return;
  try {
    await api("/bff/auctions/bid", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        auction_id: String(state.activeAuction.id),
        amount: targetAmount,
        increment,
      }),
    });
    updateAuctionPriceUi(targetAmount, state.user?.name || "—");
    showToast("success", t(state.lang, "auctions_bid_success", { amount: formatPrice(targetAmount) }));
  } catch (err) {
    showToast("error", err.message);
  }
}

function tickCountdown() {
  if (!state.endsAtUtc || Number.isNaN(state.endsAtUtc.getTime())) {
    $("auctionTimer").textContent = "--:--";
    return;
  }
  const diff = Math.floor((state.endsAtUtc.getTime() - Date.now()) / 1000);
  if (diff <= 0) {
    $("auctionTimer").textContent = t(state.lang, "auctions_ended");
    return;
  }
  const h = Math.floor(diff / 3600);
  const m = Math.floor((diff % 3600) / 60);
  const s = diff % 60;
  const pad = (n) => String(n).padStart(2, "0");
  $("auctionTimer").textContent = h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

/* ------------------------------------------------------------------ */
/* Notes                                                              */
/* ------------------------------------------------------------------ */

async function loadNotes(page = 1) {
  state.notesLoaded = true;
  const statusEl = $("notesStatus");
  statusEl.textContent = t(state.lang, "notes_loading");
  statusEl.classList.remove("hidden");
  $("notesGrid").innerHTML = "";

  const q = $("notesSearchInput").value.trim();
  const params = new URLSearchParams({
    page: String(page),
    per_page: "12",
  });
  if (q) params.set("search", q);

  try {
    const res = await api(`/bff/notes?${params.toString()}`);
    state.notesPage = res.current_page || 1;
    state.notesLastPage = res.last_page || 1;
    state.notes = res.items || [];
    renderNotes();
  } catch (err) {
    statusEl.textContent = err.message;
  }
}

function renderNotes() {
  const statusEl = $("notesStatus");
  const grid = $("notesGrid");
  if (!grid) return;

  $("notesPageInfoLabel").textContent = t(state.lang, "notes_page_info", {
    current: state.notesPage,
    total: state.notesLastPage,
  });
  $("prevNotesPageBtn").disabled = state.notesPage <= 1;
  $("nextNotesPageBtn").disabled = state.notesPage >= state.notesLastPage;

  const currentUserId = state.user?.id ? String(state.user.id) : "";
  const visible =
    state.notesFilter === "mine" && currentUserId
      ? state.notes.filter((n) => String(n.user_id || "") === currentUserId)
      : state.notes;

  grid.innerHTML = "";
  if (visible.length === 0) {
    statusEl.textContent = t(state.lang, "notes_empty");
    statusEl.classList.remove("hidden");
    return;
  }

  statusEl.classList.add("hidden");
  for (const note of visible) {
    const isMine = Boolean(currentUserId && String(note.user_id || "") === currentUserId);
    const card = document.createElement("article");
    card.className = "card note-card";

    const top = document.createElement("div");
    top.className = "note-card-top";
    const idLabel = document.createElement("span");
    idLabel.className = "note-id";
    idLabel.textContent = `#${note.id ?? "—"}`;
    const badge = document.createElement("span");
    badge.className = `badge-pill ${isMine ? "badge-verified" : "badge-public"}`;
    badge.textContent = t(state.lang, isMine ? "notes_my_badge" : "notes_public_badge");
    top.append(idLabel, badge);

    const body = document.createElement("p");
    body.className = "note-body";
    const text = String(note.data || "").trim();
    body.textContent = text.length > 180 ? `${text.slice(0, 177)}...` : text;

    const footer = document.createElement("div");
    footer.className = "note-card-footer";

    const viewBtn = document.createElement("button");
    viewBtn.className = "secondary-btn";
    viewBtn.type = "button";
    viewBtn.textContent = t(state.lang, "notes_view_btn");
    viewBtn.onclick = () => openNoteDetailModal(note, isMine);
    footer.appendChild(viewBtn);

    if (isMine && note.id !== undefined && note.id !== null) {
      const delBtn = document.createElement("button");
      delBtn.className = "ghost-btn";
      delBtn.type = "button";
      delBtn.textContent = t(state.lang, "notes_delete_btn");
      delBtn.onclick = () => deleteNote(note.id);
      footer.appendChild(delBtn);
    }

    card.append(top, body, footer);
    grid.appendChild(card);
  }
}

function openNoteDetailModal(note, isMine) {
  $("noteModalTitle").textContent = `#${note.id ?? "—"}`;
  const badge = $("noteModalBadge");
  badge.className = `badge-pill ${isMine ? "badge-verified" : "badge-public"}`;
  badge.textContent = t(state.lang, isMine ? "notes_my_badge" : "notes_public_badge");
  $("noteModalBody").textContent = String(note.data || "");
  $("noteDetailModal").classList.remove("hidden");
}

async function deleteNote(noteId) {
  if (!confirm(t(state.lang, "notes_delete_confirm"))) return;
  try {
    await api(`/bff/notes/${encodeURIComponent(noteId)}`, { method: "DELETE" });
    showToast("info", t(state.lang, "notes_deleted_toast"));
    loadNotes(state.notesPage);
  } catch (err) {
    showToast("error", err.message);
  }
}

/* ------------------------------------------------------------------ */
/* Profile & Avatar Lightbox                                          */
/* ------------------------------------------------------------------ */

function renderProfile() {
  const user = state.user;
  if (!user) return;
  $("sidebarUserName").textContent = user.name || user.email || "—";
  $("profileNameDisplay").textContent = user.name || user.email || "—";
  $("profileEmailDisplay").textContent = user.email || "—";
  $("profileNameInput").value = user.name || "";

  renderAvatar($("sidebarAvatar"), user);
  renderAvatar($("profileAvatar"), user);

  const badge = $("profileVerifiedBadge");
  if (user.is_email_verified) {
    badge.className = "badge-pill badge-verified";
    badge.textContent = t(state.lang, "profile_verified");
    $("verifyEmailBtn").classList.add("hidden");
  } else {
    badge.className = "badge-pill badge-warn";
    badge.textContent = t(state.lang, "profile_unverified");
    $("verifyEmailBtn").classList.remove("hidden");
  }
}

function openAvatarLightbox() {
  if (!state.user?.avatar_url) return;
  $("lightboxImage").src = state.user.avatar_url;
  $("avatarLightbox").classList.remove("hidden");
}

/* ------------------------------------------------------------------ */
/* Wire DOM Events & Bootstrap                                        */
/* ------------------------------------------------------------------ */

function wireEvents() {
  $("themeToggleBtn").onclick = () => applyTheme(state.theme === "dark" ? "light" : "dark");
  $("langToggleBtn").onclick = () => applyLanguage(state.lang === "ar" ? "en" : "ar");
  $("setDarkThemeBtn").onclick = () => applyTheme("dark");
  $("setLightThemeBtn").onclick = () => applyTheme("light");
  $("setArLangBtn").onclick = () => applyLanguage("ar");
  $("setEnLangBtn").onclick = () => applyLanguage("en");

  $("statusBadge").onclick = async () => {
    try {
      const res = await api("/bff/connectivity");
      updateConnectionUi(Boolean(res.online));
    } catch (_err) {
      updateConnectionUi(false);
    }
  };

  $("mobileMenuBtn").onclick = () => {
    $("sidebar").classList.toggle("open");
    $("sidebarBackdrop").classList.toggle("hidden");
  };
  $("sidebarBackdrop").onclick = closeMobileSidebar;

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.onclick = () => switchView(btn.dataset.view);
  });

  // Auth navigation & forms
  $("goRegisterBtn").onclick = () => showAuthCard("registerCard");
  $("goForgotBtn").onclick = () => showAuthCard("forgotCard");
  $("backLoginFromRegBtn").onclick = () => showAuthCard("loginCard");
  $("backLoginFromForgotBtn").onclick = () => showAuthCard("loginCard");

  $("loginForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api("/bff/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: $("loginEmail").value.trim(),
          password: $("loginPassword").value,
        }),
      });
      setAuthenticatedUser(res.user);
    } catch (err) {
      showToast("error", err.message);
    }
  };

  $("registerForm").onsubmit = async (e) => {
    e.preventDefault();
    if ($("regPassword").value !== $("regConfirm").value) {
      showToast("error", t(state.lang, "passwords_mismatch"));
      return;
    }
    try {
      const res = await api("/bff/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: $("regName").value.trim(),
          email: $("regEmail").value.trim(),
          password: $("regPassword").value,
        }),
      });
      setAuthenticatedUser(res.user);
    } catch (err) {
      showToast("error", err.message);
    }
  };

  $("forgotForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/bff/auth/forgot-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: $("forgotEmail").value.trim() }),
      });
      showToast("success", t(state.lang, "toast_pwd_reset_sent"));
      showAuthCard("loginCard");
    } catch (err) {
      showToast("error", err.message);
    }
  };

  // Auctions
  $("refreshAuctionsBtn").onclick = loadAuctions;
  $("auctionSelect").onchange = (e) => {
    const found = state.auctions.find((a) => String(a.id) === e.target.value);
    if (found) selectAuction(found);
  };
  document.querySelectorAll(".bid-action").forEach((btn) => {
    btn.onclick = () => {
      const inc = Number(btn.dataset.inc || 50);
      submitBid(state.currentPrice + inc, inc);
    };
  });
  $("customBidForm").onsubmit = (e) => {
    e.preventDefault();
    const target = Number($("customBidInput").value);
    if (!target || target <= state.currentPrice) {
      showToast("error", t(state.lang, "auctions_bid_too_low", { price: formatPrice(state.currentPrice) }));
      return;
    }
    $("customBidInput").value = "";
    submitBid(target, target - state.currentPrice);
  };

  // Notes
  $("refreshNotesBtn").onclick = () => loadNotes(1);
  $("notesSearchForm").onsubmit = (e) => {
    e.preventDefault();
    loadNotes(1);
  };
  document.querySelectorAll("[data-notes-filter]").forEach((chip) => {
    chip.onclick = () => {
      state.notesFilter = chip.dataset.notesFilter;
      document
        .querySelectorAll("[data-notes-filter]")
        .forEach((c) => c.classList.toggle("active", c === chip));
      renderNotes();
    };
  });
  $("prevNotesPageBtn").onclick = () => loadNotes(Math.max(1, state.notesPage - 1));
  $("nextNotesPageBtn").onclick = () =>
    loadNotes(Math.min(state.notesLastPage, state.notesPage + 1));

  $("openAddNoteBtn").onclick = () => {
    $("newNoteTextarea").value = "";
    $("addNoteModal").classList.remove("hidden");
    $("newNoteTextarea").focus();
  };
  $("closeAddNoteBtn").onclick = () => $("addNoteModal").classList.add("hidden");
  $("addNoteModal").onclick = (e) => {
    if (e.target === $("addNoteModal")) $("addNoteModal").classList.add("hidden");
  };
  $("addNoteForm").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("newNoteTextarea").value.trim();
    if (!text) return;
    try {
      await api("/bff/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ data: text }),
      });
      $("addNoteModal").classList.add("hidden");
      showToast("success", t(state.lang, "notes_created_toast"));
      loadNotes(1);
    } catch (err) {
      showToast("error", err.message);
    }
  };
  $("closeNoteDetailBtn").onclick = () => $("noteDetailModal").classList.add("hidden");
  $("noteDetailModal").onclick = (e) => {
    if (e.target === $("noteDetailModal")) $("noteDetailModal").classList.add("hidden");
  };

  // Notifications & Push
  $("clearNotifsBtn").onclick = () => {
    state.notifications = [];
    renderNotifications();
  };
  $("enablePushBtn").onclick = async () => {
    const res = await pushManager.enable();
    if (res.ok) {
      $("enablePushBtn").classList.add("hidden");
      $("pushToggleCheckbox").checked = true;
      showToast("success", t(state.lang, "toast_push_enabled"));
    } else {
      showToast("error", t(state.lang, "toast_push_denied"));
    }
  };
  $("pushToggleCheckbox").onchange = async (e) => {
    if (e.target.checked) {
      const res = await pushManager.enable();
      if (res.ok) {
        $("enablePushBtn").classList.add("hidden");
        showToast("success", t(state.lang, "toast_push_enabled"));
      } else {
        e.target.checked = false;
        showToast("error", t(state.lang, "toast_push_denied"));
      }
    } else {
      await pushManager.disable();
      showToast("info", t(state.lang, "toast_push_disabled"));
    }
  };

  // Profile & Lightbox
  $("profileAvatarBtn").onclick = openAvatarLightbox;
  $("closeLightboxBtn").onclick = () => $("avatarLightbox").classList.add("hidden");
  $("avatarLightbox").onclick = (e) => {
    if (e.target === $("avatarLightbox")) $("avatarLightbox").classList.add("hidden");
  };

  $("reloadProfileBtn").onclick = async () => {
    try {
      const res = await api("/bff/auth/reload", { method: "POST" });
      state.user = res.user;
      renderProfile();
    } catch (err) {
      showToast("error", err.message);
    }
  };

  $("updateNameForm").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api("/bff/auth/profile", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: $("profileNameInput").value.trim() }),
      });
      state.user = res.user;
      renderProfile();
      showToast("success", t(state.lang, "toast_name_updated"));
    } catch (err) {
      showToast("error", err.message);
    }
  };

  $("changeAvatarBtn").onclick = () => $("avatarFileInput").click();
  $("avatarFileInput").onchange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    try {
      const res = await api("/bff/auth/avatar", { method: "POST", body: form });
      state.user = res.user;
      renderProfile();
      showToast("success", t(state.lang, "toast_avatar_updated"));
    } catch (err) {
      showToast("error", err.message);
    } finally {
      e.target.value = "";
    }
  };

  $("verifyEmailBtn").onclick = async () => {
    try {
      await api("/bff/auth/verify-email", { method: "POST" });
      showToast("success", t(state.lang, "toast_verify_sent"));
    } catch (err) {
      showToast("error", err.message);
    }
  };

  $("changePwdBtn").onclick = async () => {
    try {
      await api("/bff/auth/password-reset", { method: "POST" });
      showToast("success", t(state.lang, "toast_pwd_reset_sent"));
    } catch (err) {
      showToast("error", err.message);
    }
  };

  const doSignOut = async () => {
    await api("/bff/auth/logout", { method: "POST" }).catch(() => {});
    setAuthenticatedUser(null);
    showToast("info", t(state.lang, "toast_signed_out"));
  };
  $("profileSignOutBtn").onclick = doSignOut;
  $("settingsSignOutBtn").onclick = doSignOut;

  $("deleteAccountBtn").onclick = async () => {
    if (!confirm(t(state.lang, "profile_delete_confirm"))) return;
    try {
      await api("/bff/auth/delete", { method: "DELETE" });
      setAuthenticatedUser(null);
    } catch (err) {
      showToast("error", err.message);
    }
  };
}

async function bootstrap() {
  applyLanguage(state.lang);
  applyTheme(state.theme);
  wireEvents();
  setInterval(tickCountdown, 1000);

  try {
    const res = await api("/bff/config/public");
    state.publicConfig = res.config;
    pushManager.configure(res.config);
    updateConnectionUi(Boolean(res.online));
    setAuthenticatedUser(res.user);
  } catch (err) {
    updateConnectionUi(false);
    setAuthenticatedUser(null);
    showToast("error", err.message);
  }
}

bootstrap();
