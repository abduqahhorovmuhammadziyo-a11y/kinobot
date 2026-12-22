const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
if (tg) {
  tg.ready();
  tg.expand();
  try { tg.setHeaderColor("#0b0f1b"); } catch (_) {}
}

const state = {
  boot: null,
  catalog: { q: "", kind: "all", sort: "latest", genre: "all", prem: "0", page: 0 },
  profileListMode: "favorites",
  passportUrl: null,
};

function haptic(type = "light") {
  try { tg && tg.HapticFeedback && tg.HapticFeedback.impactOccurred(type); } catch (_) {}
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.add("hidden"), 2500);
}

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (tg && tg.initData) headers["X-Telegram-Init-Data"] = tg.initData;
  if (opts.body && typeof opts.body !== "string") {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, { ...opts, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw { status: res.status, data };
  return data;
}

function openBotDeepLink(arg) {
  const bot = state.boot && state.boot.bot_username;
  if (!bot) {
    showToast("Botda kod: " + arg);
    return;
  }
  const url = `https://t.me/${bot}?start=${encodeURIComponent(arg)}`;
  if (tg && tg.openTelegramLink) tg.openTelegramLink(url);
  else window.open(url, "_blank");
}

function fmtDate(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleDateString("uz-UZ");
}

function esc(s) {
  return String(s || "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function loadBootstrap() {
  const data = await api("/api/bootstrap");
  state.boot = data;
  const u = data.user;
  document.getElementById("user-rank-sub").textContent = `${u.rank.emoji} ${u.rank.title} • ${u.rank.xp} XP`;
  document.getElementById("top-tokens").textContent = `🪙 ${u.tokens}`;
  const vipEl = document.getElementById("top-vip");
  if (u.premium_active) {
    vipEl.textContent = "💎 VIP";
    vipEl.classList.add("is-vip");
  } else {
    vipEl.textContent = "🆓 Oddiy";
    vipEl.classList.remove("is-vip");
  }
  renderSponsorGate();
  renderGenreSelect();
  renderPremiumTab();
  renderProfileHeader();
}

function renderSponsorGate() {
  const gate = document.getElementById("sponsor-gate");
  const links = document.getElementById("sponsor-links");
  const msg = document.getElementById("sponsor-gate-msg");
  if (!state.boot || state.boot.subscription_ok || !state.boot.missing_sponsors?.length) {
    gate.classList.add("hidden");
    return;
  }
  msg.classList.add("hidden");
  links.innerHTML = state.boot.missing_sponsors.map(sp =>
    `<a class="opt-btn" style="text-decoration:none" href="${esc(sp.url)}" target="_blank" rel="noopener">📢 ${esc(sp.title)}</a>`
  ).join("");
  gate.classList.remove("hidden");
}

function renderGenreSelect() {
  const sel = document.getElementById("genre-select");
  if (!sel || !state.boot || !state.boot.genres) return;
  const cur = state.catalog.genre;
  sel.innerHTML = state.boot.genres.map(g =>
    `<option value="${esc(g.key)}" ${g.key === cur ? "selected" : ""}>${esc(g.label)}</option>`
  ).join("");
}

function renderCard(it) {
  const rate = it.user_rating > 0 ? `⭐ ${it.user_rating}` : (it.rating_imdb ? `IMDb ${it.rating_imdb}` : "");
  const icon = it.kind === "movie" ? "🎬" : "📺";
  return `
    <div class="movie-card" data-kind="${esc(it.kind)}" data-code="${esc(it.code)}">
      <div class="poster-wrap">
        ${it.premium ? '<span class="vip-badge">💎 VIP</span>' : ""}
        ${rate ? `<span class="rate-badge">${esc(rate)}</span>` : ""}
        <img class="movie-poster" src="${esc(it.poster_url)}" alt="${esc(it.title)}" loading="lazy" />
      </div>
      <div class="movie-meta">
        <div class="movie-title">${esc(it.title)}</div>
        <div class="movie-sub">${icon} #${esc(it.code)} • 👁 ${it.views}</div>
      </div>
    </div>`;
}

async function loadCatalog(append = false) {
  const c = state.catalog;
  if (!append) c.page = 0;
  const qs = new URLSearchParams({
    q: c.q, kind: c.kind, sort: c.sort, genre: c.genre, premium: c.prem, page: String(c.page),
  });
  const data = await api(`/api/catalog?${qs.toString()}`);
  const grid = document.getElementById("catalog-grid");
  const html = data.items.map(renderCard).join("");
  if (append) grid.insertAdjacentHTML("beforeend", html);
  else grid.innerHTML = html;

  document.getElementById("catalog-empty").classList.toggle("hidden", data.items.length > 0 || append);
  document.getElementById("load-more-btn").classList.toggle("hidden", !data.has_more);
}

async function openDetail(kind, code) {
  haptic();
  const modal = document.getElementById("detail-modal");
  const body = document.getElementById("modal-body");
  modal.classList.remove("hidden");
  body.innerHTML = '<div class="empty">Yuklanmoqda...</div>';

  try {
    const it = await api(`/api/item/${encodeURIComponent(kind)}/${encodeURIComponent(code)}`);
    const stars = [1, 2, 3, 4, 5].map(n =>
      `<button class="star-btn ${it.user_score === n ? "active" : ""}" data-score="${n}">${n}⭐</button>`
    ).join("");
    let epsHtml = "";
    const seasons = Object.keys(it.episodes || {});
    if (seasons.length) {
      epsHtml = `<div style="margin-top:14px"><div class="card-title" style="font-size:14px">📺 Mavsumlar</div>` +
        seasons.map(s => {
          const eps = it.episodes[s];
          const pills = eps.slice(0, 18).map(n => `<span class="ep-pill">${n}-qism</span>`).join("");
          const more = eps.length > 18 ? `<span class="ep-pill">+${eps.length - 18}</span>` : "";
          return `<p class="muted" style="margin-top:6px"><b>${s}-mavsum</b> (${eps.length} qism):</p><div class="ep-pills">${pills}${more}</div>`;
        }).join("") + `</div>`;
    }

    const renderReviewsHtml = (revs) => (revs && revs.length)
      ? revs.map(r => `<div class="review-item"><div class="review-meta">👤 ID ${r.user_id} • ${r.score}⭐</div><div>${esc(r.review)}</div></div>`).join("")
      : '<p class="muted">Hali sharhlar yo\'q. Birinchi bo\'lib fikr qoldiring!</p>';

    const similarHtml = (it.similar && it.similar.length)
      ? `<div style="margin-top:14px"><div class="card-title" style="font-size:14px">🎬 O'xshashlar</div><div class="similar-row">${it.similar.map(renderCard).join("")}</div></div>`
      : "";

    const botUser = state.boot && state.boot.bot_username;
    const shareBtnHtml = botUser ? `<button class="btn btn-share" id="share-item-btn" title="Ulashish">📤</button>` : "";
    const backdropHtml = it.backdrop_url
      ? `<div class="modal-backdrop-hero"><img class="modal-backdrop-img" src="${esc(it.backdrop_url)}" alt="" /></div>`
      : "";

    body.innerHTML = `
      ${backdropHtml}
      <div class="modal-hero ${it.backdrop_url ? "has-backdrop" : ""}">
        <img class="modal-poster" src="${esc(it.poster_url)}" alt="${esc(it.title)}" />
        <div style="min-width:0; flex:1">
          <h3>${esc(it.title)}</h3>
          <p class="muted" style="margin:6px 0">${esc(it.badges || `Kod #${it.code}`)}</p>
          <p class="muted">${it.premium ? "💎 Premium kontent" : "🆓 Oddiy kontent"}${it.has_hd ? " • 🎞 1080p" : ""} • 👁 ${it.views}</p>
        </div>
      </div>
      <div class="modal-body-pad">
        <p class="muted" style="margin-bottom:12px">${esc(it.description)}</p>
        ${it.director ? `<p class="muted" style="margin-bottom:6px">🎥 <b>${it.kind === "series" ? "Yaratuvchi" : "Rejissyor"}:</b> ${esc(it.director)}</p>` : ""}
        ${it.cast_names ? `<p class="muted" style="margin-bottom:10px">👥 <b>Rollarda:</b> ${esc(it.cast_names)}</p>` : ""}
        <div class="modal-actions">
          <button class="btn btn-gold btn-watch" id="watch-in-bot-btn">▶️ Botda tomosha qilish</button>
          ${(it.has_trailer || it.trailer_url) ? `<button class="btn btn-blue btn-trailer" id="trailer-btn">🎞 Qisqa video / Treyler</button>` : ""}
          <button class="btn btn-fav" id="fav-toggle-btn">${it.is_favorite ? "💔 Olish" : "❤️ Sevimli"}</button>
          ${shareBtnHtml}
        </div>
        <div class="card-title" style="font-size:14px">⭐ Baho bering (+5 XP)</div>
        <div class="stars-row" id="modal-stars">${stars}</div>
        ${epsHtml}
        <div style="margin-top:14px">
          <div class="card-title" style="font-size:14px">💬 Sharhlar</div>
          <div id="modal-reviews-list">${renderReviewsHtml(it.reviews)}</div>
          <div class="promo-row" style="margin-top:8px">
            <input id="review-input" type="text" maxlength="300" placeholder="Qisqa sharhingizni yozing..." />
            <button id="review-send-btn" class="btn btn-blue">Yuborish</button>
          </div>
        </div>
        ${similarHtml}
      </div>
    `;

    document.getElementById("watch-in-bot-btn").onclick = () => openBotDeepLink(it.code);
    const trBtn = document.getElementById("trailer-btn");
    if (trBtn) {
      trBtn.onclick = () => {
        if (it.has_trailer) {
          openBotDeepLink("tr_" + it.code);
        } else if (it.trailer_url) {
          if (tg && tg.openLink) tg.openLink(it.trailer_url);
          else window.open(it.trailer_url, "_blank");
        }
      };
    }
    if (botUser) {
      document.getElementById("share-item-btn").onclick = () => {
        if (tg && tg.switchInlineQuery) {
          tg.switchInlineQuery(`share_${it.code}`, ["users", "groups", "channels"]);
          return;
        }
        const link = `https://t.me/${botUser}?start=${encodeURIComponent(it.code)}`;
        const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(`🎬 ${it.title} — botda tomosha qiling!`)}`;
        if (tg && tg.openTelegramLink) tg.openTelegramLink(shareUrl);
        else window.open(shareUrl, "_blank");
      };
    }
    document.getElementById("fav-toggle-btn").onclick = async (e) => {
      const res = await api("/api/favorite", { method: "POST", body: { kind: it.kind, code: it.code } });
      e.target.textContent = res.is_favorite ? "💔 Olish" : "❤️ Sevimli";
      showToast(res.is_favorite ? "❤️ Sevimlilarga qo'shildi" : "💔 Sevimlilardan olindi");
    };
    document.getElementById("modal-stars").onclick = async (e) => {
      const btn = e.target.closest(".star-btn");
      if (!btn) return;
      const score = Number(btn.dataset.score);
      const res = await api("/api/rate", { method: "POST", body: { kind: it.kind, code: it.code, score } });
      document.querySelectorAll("#modal-stars .star-btn").forEach(b => b.classList.toggle("active", Number(b.dataset.score) === score));
      showToast(res.xp_earned ? `⭐ ${score}/5 saqlandi! +${res.xp_earned} XP` : `⭐ ${score}/5 yangilandi!`);
      loadBootstrap();
    };
    document.getElementById("review-send-btn").onclick = async () => {
      const inp = document.getElementById("review-input");
      const text = inp.value.trim();
      if (!text) return;
      try {
        const res = await api("/api/review", { method: "POST", body: { kind: it.kind, code: it.code, review: text } });
        inp.value = "";
        document.getElementById("modal-reviews-list").innerHTML = renderReviewsHtml(res.reviews);
        showToast("💬 Sharhingiz saqlandi!");
      } catch (_) {
        showToast("⚠️ Sharhni saqlab bo'lmadi.");
      }
    };
  } catch (_) {
    body.innerHTML = '<div class="empty">⚠️ Ma\'lumotni yuklab bo\'lmadi.</div>';
  }
}

async function loadGames() {
  const g = await api("/api/games/state");
  const r = g.rank;
  document.getElementById("game-rank-title").textContent = `${r.emoji} ${r.title}`;
  document.getElementById("game-xp-badge").textContent = `${r.xp} XP`;
  const next = r.next_xp || Math.max(r.xp, 1000);
  document.getElementById("game-xp-bar").style.width = `${Math.min(100, Math.round((r.xp / next) * 100))}%`;
  document.getElementById("game-energy").textContent = g.energy_unlimited
    ? `♾ Cheksiz (🪙 savoldan: ${g.quiz_tokens_left}/${g.quiz_tokens_limit})`
    : `⚡ Energiya: ${g.energy_left}/${g.energy_limit} • 🪙 ${g.quiz_tokens_left}/${g.quiz_tokens_limit}`;
  document.getElementById("game-boxes").textContent = `🎁 Quti: ${g.box_left}/${g.box_limit}`;

  // Photo Quiz (Kadrdan Top)
  const qPhoto = document.getElementById("quiz-photo");
  const qText = document.getElementById("quiz-question");
  const qOpts = document.getElementById("quiz-options");
  document.getElementById("quiz-feedback").classList.add("hidden");
  if (!g.photo_quiz) {
    qPhoto.classList.add("hidden");
    qText.textContent = "👏 Hozircha barcha viktorina savollarini yechdingiz!";
    qOpts.innerHTML = "";
  } else {
    if (g.photo_quiz.photo_url) {
      qPhoto.src = g.photo_quiz.photo_url;
      qPhoto.classList.remove("hidden");
    } else {
      qPhoto.classList.add("hidden");
    }
    qText.textContent = g.photo_quiz.question_text;
    qOpts.innerHTML = g.photo_quiz.options.map((opt, idx) =>
      `<button class="opt-btn" data-qid="${g.photo_quiz.id}" data-idx="${idx}">${idx + 1}. ${esc(opt)}</button>`
    ).join("");
  }

  // Emoji puzzle
  const ep = document.getElementById("emoji-prompt");
  const eo = document.getElementById("emoji-options");
  document.getElementById("emoji-feedback").classList.add("hidden");
  if (!g.emoji_puzzle) {
    ep.textContent = "👏 Hammasi yechildi!";
    eo.innerHTML = "";
  } else {
    ep.textContent = g.emoji_puzzle.emojis;
    eo.innerHTML = g.emoji_puzzle.options.map((opt, idx) =>
      `<button class="opt-btn" data-pid="${g.emoji_puzzle.id}" data-idx="${idx}">${idx + 1}. ${esc(opt)}</button>`
    ).join("");
  }

  // Kino Battle
  const bb = document.getElementById("battle-box");
  if (!g.battle) {
    bb.innerHTML = '<p class="muted">Hozircha faol battle yo\'q.</p>';
  } else {
    const b = g.battle;
    const tot = Math.max(1, b.votes_a + b.votes_b);
    const pa = (b.votes_a + b.votes_b) ? Math.round((b.votes_a * 100) / tot) : 50;
    const pb = 100 - pa;
    bb.innerHTML = `
      <div class="row-between small-meta"><span>${esc(b.title_a)} (${pa}%)</span><span>${esc(b.title_b)} (${pb}%)</span></div>
      <div class="battle-bar"><div class="battle-a" style="width:${pa}%"></div><div class="battle-b" style="width:${pb}%"></div></div>
      ${b.already_voted
        ? '<div class="notice ok">✅ Siz ovoz bergansiz!</div>'
        : `<div class="options-col">
            <button class="opt-btn battle-vote" data-bid="${b.id}" data-choice="a">1️⃣ ${esc(b.title_a)}</button>
            <button class="opt-btn battle-vote" data-bid="${b.id}" data-choice="b">2️⃣ ${esc(b.title_b)}</button>
           </div>`}`;
  }

  // Leaderboard
  document.getElementById("leaderboard-list").innerHTML = g.leaderboard.map((row, idx) =>
    `<div class="lb-row"><span>${idx + 1}. ${esc(row.rank_emoji)} ID ${row.user_id}</span><b>${row.xp} XP</b></div>`
  ).join("") || '<p class="muted">Hali o\'yinchilar yo\'q.</p>';
}

function renderPremiumTab() {
  if (!state.boot) return;
  const u = state.boot.user;
  const disc = u.active_discount;
  document.getElementById("prem-status-title").textContent = u.premium_active
    ? `💎 Premium faol (${fmtDate(u.premium_expires_at)} gacha)`
    : (disc ? `🔥 ${disc.percent}% chegirma faol (${disc.code})!` : "Barcha imkoniyatlar bitta paketda");

  const list = document.getElementById("plans-list");
  list.innerHTML = state.boot.plans.map(p => {
    const hasDisc = p.discount_percent && p.orig_price && p.price < p.orig_price;
    const sub = p.price
      ? (hasDisc
          ? `<s>${p.orig_price.toLocaleString("ru-RU")}</s> ${p.price.toLocaleString("ru-RU")} so'm (-${p.discount_percent}%) • ${p.stars} ⭐ • ${p.tokens} 🪙`
          : `${p.price.toLocaleString("ru-RU")} so'm • ${p.stars} ⭐ • ${p.tokens} 🪙`)
      : `${p.tokens} 🪙 (24 soat sinov)`;
    const cardBtn = p.price ? `<button class="mini-btn blue" onclick="openBotDeepLink('premium')">💳/⭐</button>` : "";
    return `
      <div class="plan-card">
        <div>
          <div><b>${esc(p.emoji)} ${esc(p.name)}</b></div>
          <div class="muted">${sub}</div>
        </div>
        <div class="plan-actions">
          <button class="mini-btn gold tok-buy-btn" data-days="${p.days}">${p.tokens} 🪙</button>
          ${cardBtn}
        </div>
      </div>`;
  }).join("");
}

function renderProfileHeader() {
  if (!state.boot) return;
  const u = state.boot.user;
  document.getElementById("prof-name").textContent = `${u.rank.emoji} ${u.full_name}`;
  document.getElementById("prof-meta").textContent = `ID: ${u.id} • ${u.rank.title} (${u.rank.xp} XP)`;
  document.getElementById("st-watched").textContent = u.stats.watched;
  document.getElementById("st-favs").textContent = u.stats.favorites;
  document.getElementById("st-wins").textContent = u.rank.wins;
  document.getElementById("st-tokens").textContent = u.tokens;
}

async function loadProfileLists() {
  const data = await api("/api/profile/lists");
  const items = state.profileListMode === "favorites" ? data.favorites : data.history;
  document.getElementById("profile-items-grid").innerHTML = items.map(renderCard).join("");
  document.getElementById("profile-items-empty").classList.toggle("hidden", items.length > 0);
}

function loadPassportImg() {
  const img = document.getElementById("passport-img");
  fetch("/api/passport.png", { headers: tg && tg.initData ? { "X-Telegram-Init-Data": tg.initData } : {} })
    .then(r => r.ok ? r.blob() : null)
    .then(blob => {
      if (!blob) return;
      if (state.passportUrl) URL.revokeObjectURL(state.passportUrl);
      state.passportUrl = URL.createObjectURL(blob);
      img.src = state.passportUrl;
      img.classList.remove("hidden");
    })
    .catch(() => {});
}

// Event bindings
document.querySelector(".bottom-nav").addEventListener("click", (e) => {
  const btn = e.target.closest(".nav-btn");
  if (!btn) return;
  haptic();
  const tab = btn.dataset.tab;
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b === btn));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === `tab-${tab}`));
  if (tab === "games") loadGames();
  if (tab === "profile") { loadProfileLists(); loadPassportImg(); }
});

document.getElementById("catalog-filters").addEventListener("click", (e) => {
  const chip = e.target.closest("button.chip");
  if (!chip) return;
  document.querySelectorAll("#catalog-filters button.chip").forEach(c => c.classList.toggle("active", c === chip));
  state.catalog.kind = chip.dataset.kind;
  state.catalog.sort = chip.dataset.sort;
  state.catalog.prem = chip.dataset.prem;
  loadCatalog(false);
});

document.getElementById("genre-select").addEventListener("change", (e) => {
  state.catalog.genre = e.target.value;
  loadCatalog(false);
});

document.getElementById("sponsor-check-btn").addEventListener("click", async () => {
  const msg = document.getElementById("sponsor-gate-msg");
  try {
    const res = await api("/api/check_subscription", { method: "POST" });
    if (res.ok) {
      showToast("✅ Obuna tasdiqlandi!");
      await loadBootstrap();
    } else {
      state.boot.missing_sponsors = res.missing_sponsors;
      renderSponsorGate();
      msg.className = "notice err";
      msg.textContent = "❌ Hali barcha homiy kanallarga obuna bo'lmadingiz.";
      msg.classList.remove("hidden");
    }
  } catch (_) {
    showToast("⚠️ Tekshirib bo'lmadi.");
  }
});

document.getElementById("mood-open-btn").addEventListener("click", () => {
  haptic();
  const modal = document.getElementById("detail-modal");
  const body = document.getElementById("modal-body");
  modal.classList.remove("hidden");
  const moods = [
    ["fun", "😂 Kulgi / Yengil"],
    ["adrenaline", "💥 Adrenalin / Jangari"],
    ["deep", "🧠 Chuqur ma'noli"],
    ["chill", "💕 Romantik / Iliq"],
    ["scary", "👻 Qo'rqinchli / Sirli"],
  ];
  body.innerHTML = `
    <div class="card-title">🧠 Kayfiyatga mos kino tanlash</div>
    <p class="muted" style="margin-bottom:10px">Hozirgi kayfiyatingizni tanlang:</p>
    <div class="options-col" id="mood-choices">
      ${moods.map(([k, lbl]) => `<button class="opt-btn" data-mood="${k}">${lbl}</button>`).join("")}
    </div>
    <div id="mood-results" class="similar-row" style="margin-top:12px"></div>
  `;
  document.getElementById("mood-choices").onclick = async (ev) => {
    const btn = ev.target.closest(".opt-btn");
    if (!btn) return;
    const out = document.getElementById("mood-results");
    out.innerHTML = '<div class="muted">Tanlanmoqda...</div>';
    try {
      const res = await api(`/api/mood?mood=${encodeURIComponent(btn.dataset.mood)}`);
      out.innerHTML = res.items.length ? res.items.map(renderCard).join("") : '<p class="muted">Mos kontent topilmadi.</p>';
    } catch (_) {
      out.innerHTML = '<p class="muted">Xatolik yuz berdi.</p>';
    }
  };
});

let searchDebounce;
document.getElementById("search-input").addEventListener("input", (e) => {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(() => {
    state.catalog.q = e.target.value.trim();
    loadCatalog(false);
  }, 260);
});

document.getElementById("load-more-btn").addEventListener("click", () => {
  state.catalog.page += 1;
  loadCatalog(true);
});

document.addEventListener("click", (e) => {
  const card = e.target.closest(".movie-card");
  if (card) openDetail(card.dataset.kind, card.dataset.code);
});

document.getElementById("modal-close-btn").onclick = () => document.getElementById("detail-modal").classList.add("hidden");
document.getElementById("modal-close-bg").onclick = () => document.getElementById("detail-modal").classList.add("hidden");

document.getElementById("lucky-boxes").addEventListener("click", async (e) => {
  const btn = e.target.closest(".box-btn");
  if (!btn) return;
  haptic("medium");
  const resEl = document.getElementById("box-result");
  try {
    const res = await api("/api/games/box", { method: "POST" });
    resEl.className = "notice ok";
    resEl.textContent = `🎉 Yutug'ingiz: ${res.label} (+${res.xp_won} XP)`;
    resEl.classList.remove("hidden");
    await loadBootstrap();
    await loadGames();
  } catch (err) {
    resEl.className = "notice err";
    resEl.textContent = err.status === 429 ? "⏳ Bugungi qutilar tugadi! Premium bilan kuniga 2 ta oching." : "⚠️ Xatolik yuz berdi.";
    resEl.classList.remove("hidden");
  }
});

document.getElementById("emoji-options").addEventListener("click", async (e) => {
  const btn = e.target.closest(".opt-btn");
  if (!btn) return;
  haptic();
  const fb = document.getElementById("emoji-feedback");
  try {
    const res = await api("/api/games/emoji", {
      method: "POST",
      body: { puzzle_id: Number(btn.dataset.pid), selected_index: Number(btn.dataset.idx) },
    });
    fb.className = res.is_correct ? "notice ok" : "notice err";
    fb.textContent = res.is_correct
      ? (res.tokens_earned > 0
          ? `✅ To'g'ri! +${res.tokens_earned} 🪙 va +${res.xp_earned} XP`
          : `✅ To'g'ri! +${res.xp_earned} XP (kunlik savol token limiti tugagan)`)
      : `❌ Xato! To'g'ri javob: ${res.correct_answer}`;
    fb.classList.remove("hidden");
    await loadBootstrap();
    setTimeout(loadGames, 1100);
  } catch (err) {
    fb.className = "notice err";
    fb.textContent = err.status === 429 ? "⚡ Bugungi bepul energiya tugadi! 💎 Premiumda cheksiz." : "⚠️ Xatolik.";
    fb.classList.remove("hidden");
  }
});

document.getElementById("quiz-options").addEventListener("click", async (e) => {
  const btn = e.target.closest(".opt-btn");
  if (!btn) return;
  haptic();
  const fb = document.getElementById("quiz-feedback");
  try {
    const res = await api("/api/games/quiz", {
      method: "POST",
      body: { question_id: Number(btn.dataset.qid), selected_index: Number(btn.dataset.idx) },
    });
    fb.className = res.is_correct ? "notice ok" : "notice err";
    fb.textContent = res.is_correct
      ? (res.tokens_earned > 0
          ? `✅ To'g'ri! +${res.tokens_earned} 🪙 va +${res.xp_earned} XP (Streak: ${res.streak})`
          : `✅ To'g'ri! +${res.xp_earned} XP (kunlik savol token limiti tugagan • Streak: ${res.streak})`)
      : `❌ Xato! To'g'ri javob: ${res.correct_answer}`;
    fb.classList.remove("hidden");
    await loadBootstrap();
    setTimeout(loadGames, 1100);
  } catch (err) {
    fb.className = "notice err";
    fb.textContent = err.status === 429 ? "⚡ Bugungi bepul energiya tugadi! 💎 Premiumda cheksiz." : "⚠️ Xatolik.";
    fb.classList.remove("hidden");
  }
});

document.getElementById("battle-box").addEventListener("click", async (e) => {
  const btn = e.target.closest(".battle-vote");
  if (!btn) return;
  haptic();
  try {
    await api("/api/games/battle", {
      method: "POST",
      body: { battle_id: Number(btn.dataset.bid), choice: btn.dataset.choice },
    });
    showToast("🔥 Ovozingiz qo'shildi! +5 XP");
    await loadBootstrap();
    await loadGames();
  } catch (err) {
    showToast(err.status === 400 ? "ℹ️ Siz allaqachon ovoz bergansiz" : "⚠️ Ovoz berishda xatolik.");
  }
});

document.getElementById("plans-list").addEventListener("click", async (e) => {
  const btn = e.target.closest(".tok-buy-btn");
  if (!btn) return;
  const days = Number(btn.dataset.days);
  try {
    await api("/api/premium/buy_tokens", { method: "POST", body: { days } });
    showToast(`💎 ${days} kunlik Premium faollashtirildi!`);
    await loadBootstrap();
  } catch (err) {
    const r = err.data && err.data.reason;
    showToast(r === "already_premium" ? "ℹ️ Sizda allaqachon Premium faol" : "🔒 Token yetarli emas");
  }
});

document.getElementById("promo-btn").addEventListener("click", async () => {
  const input = document.getElementById("promo-input");
  const out = document.getElementById("promo-result");
  try {
    const res = await api("/api/promo", { method: "POST", body: { code: input.value.trim() } });
    out.className = "notice ok";
    const parts = [];
    if (res.discount_percent) parts.push(`🔥 ${res.discount_percent}% chegirma`);
    if (res.days) parts.push(`${res.days} kun VIP`);
    if (res.tokens) parts.push(`+${res.tokens} 🪙`);
    out.textContent = `🎉 Promokod faollashtirildi! (${parts.join(" ")})`;
    out.classList.remove("hidden");
    input.value = "";
    await loadBootstrap();
  } catch (err) {
    out.className = "notice err";
    out.textContent = "❌ Promokod topilmadi, eskirgan yoki ishlatilgan.";
    out.classList.remove("hidden");
  }
});

document.getElementById("btn-list-favs").onclick = (e) => {
  state.profileListMode = "favorites";
  e.target.classList.add("active");
  document.getElementById("btn-list-hist").classList.remove("active");
  loadProfileLists();
};
document.getElementById("btn-list-hist").onclick = (e) => {
  state.profileListMode = "history";
  e.target.classList.add("active");
  document.getElementById("btn-list-favs").classList.remove("active");
  loadProfileLists();
};
document.getElementById("refresh-passport-btn").onclick = loadPassportImg;

(async () => {
  try {
    await loadBootstrap();
    await loadCatalog(false);
  } catch (e) {
    document.getElementById("catalog-empty").textContent = "⚠️ Mini App faqat Telegram orqali yoki demo rejimda ochiladi.";
    document.getElementById("catalog-empty").classList.remove("hidden");
  }
})();
