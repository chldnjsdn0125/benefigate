// 혜택길잡이 AI — 릴스형 혜택 피드 + 오른쪽 아래 챗봇(대화 진단 · SNS 캡처 검증)
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const VERDICT_ICON = { PASS: "✅", FAIL: "❌", CHECK_REQUIRED: "🟡", MISSING: "…" };
const TAG_TONE = { 주거: "home", 자산형성: "save", 취업: "job", 창업: "job", 교육: "edu", 자격증: "edu",
  교통: "life", 문화: "life", 건강: "life", 현금: "save", 출산: "life", 육아: "life", 돌봄: "life" };
const TAG_EMOJI = { 주거: "🏠", 자산형성: "💰", 취업: "💼", 창업: "🚀", 교육: "🎓", 자격증: "📝",
  교통: "🚌", 문화: "🎭", 건강: "🌿", 현금: "💵", 출산: "👶", 육아: "🧸", 돌봄: "🤝" };
// 분야 탭 → 혜택 태그
const CAT_TAGS = { 주거: ["주거"], 자산형성: ["자산형성"], "취업·창업": ["취업", "창업"], "교육·자격증": ["교육", "자격증"],
  "출산·육아": ["출산", "육아"], "돌봄·복지": ["돌봄"],
  "생활·문화": ["교통", "문화", "건강", "현금"] };
const CATEGORIES = ["전체", ...Object.keys(CAT_TAGS), "♥ 저장"];

let sessionId = null;
let benefits = [];       // 최근 판정 결과 (상세 시트용)
let stories = [];        // 피드 카드
let hiddenCount = 0;
let category = "전체";
let profileDirty = false; // 챗봇에서 정보가 바뀌면 닫을 때 피드를 다시 고른다
let lastProfileSig = "[]";
let sheetId = null;

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || "서버와 연결하지 못했어요.");
  if (data.session_id) sessionId = data.session_id;
  return data;
}
const badge = (code, text) => `<span class="badge ${code}">${VERDICT_ICON[code] || ""} ${esc(text)}</span>`;
// Figma '충족 · 체크' / '확인 필요 · 안내' 아이콘 + 글자만 있는 상태 표시
const STATUS_ICON = { PASS: "check-pass", FAIL: "line-fail", CHECK_REQUIRED: "check-info", MISSING: "check-info" };
const vchip = (code, text) => `<span class="vchip ${code}"><img src="/static/icons/${STATUS_ICON[code] || "check-info"}.svg" width="16" height="16" alt="">${esc(text)}</span>`;
// 상세 시트의 '상태 라인 아이콘' (Figma: pass · check · fail)
const LINE_ICON = { PASS: "line-pass", FAIL: "line-fail", CHECK_REQUIRED: "line-check", MISSING: "line-check" };
const lineIcon = (code) => `<span class="li16"><img src="/static/icons/${LINE_ICON[code] || "line-check"}.svg" width="13" height="13" alt=""></span>`;
const SHORT_TEXT = { PASS: "충족", FAIL: "미충족", CHECK_REQUIRED: "확인 필요", MISSING: "정보 필요" };
function amountLines(a) {  // amountHtml과 같은 규칙으로 줄을 나누되 글자만 돌려준다
  const parts = [];
  for (const p of String(a || "").split(/,\s+|\s+(?=\+\s)/)) {
    if (parts.length && p.replace(/[+\s]/g, "").length < 5) parts[parts.length - 1] += " " + p;
    else parts.push(p);
  }
  return parts.flatMap((part) => { const m = part.match(/^(.*?)\s*(\([^()]*\))$/); return m && m[1] ? [m[1], m[2]] : [part]; });
}
// 스토리 판정 문구: 용어 대신 '몇 가지만 하면 되는지'를 말로
const VERDICT_CHIP = { PASS: "신청 가능", CHECK_REQUIRED: "확인 필요", MISSING: "정보 필요", FAIL: "조건 불충족" };
const KOR_NUM = ["", "한", "두", "세", "네"];
const howMany = (n) => (n >= 1 && n <= 4 ? `${KOR_NUM[n]} 가지` : `${n}가지`);
function verdictTitle(s) {
  const c = s.counts || {};
  if (s.overall === "PASS") return "신청할 수 있어요";
  if (s.overall === "FAIL") return "이번엔 받기 어려워요";
  if (s.overall === "CHECK_REQUIRED") return c.CHECK_REQUIRED ? `${howMany(c.CHECK_REQUIRED)}만 확인하면 돼요` : "직접 확인할 조건이 남았어요";
  return c.MISSING ? `${howMany(c.MISSING)}만 더 알려주세요` : "정보를 조금만 더 알려주세요";
}
function verdictBody(s) {  // 제목과 같은 말은 반복하지 않고, 해당 조건만
  if (s.overall === "MISSING") return "챗봇에서 몇 가지만 답하면 바로 판정해 드려요.";
  const bullets = String(s.overall_reason || "").split("\n").filter((l) => l.trim().startsWith("•"));
  return bullets.length ? bullets.join("\n") : s.overall_reason;
}
// 표지 그림: Figma에 있는 일러스트(돈주머니)는 그림으로, 나머지 분야는 이모지
const ILLUST = { 자산형성: "illust-money", 현금: "illust-money" };
const illust = (tag, size) => ILLUST[tag]
  ? `<img class="illust" src="/static/icons/${ILLUST[tag]}.svg" width="${size}" height="${size}" alt="">`
  : `<span class="illust emoji" style="font-size:${Math.round(size * 0.8)}px">${TAG_EMOJI[tag] || "📌"}</span>`;
function toast(text) {
  const t = $("#toast"); t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => (t.hidden = true), 2200);
}
function loadSaved() { try { return JSON.parse(localStorage.getItem("savedStories") || "[]"); } catch { return []; } }
function storeSaved(list) { try { localStorage.setItem("savedStories", JSON.stringify(list)); } catch { /* 저장 불가 환경 */ } }
function ddayText(p) {
  if (p.type === "always") return p.note || "연중 상시 신청";  // '학기별 신청', '지역별 수시 모집' 등 혜택별 안내 우선
  if (p.type === "monthly") return "매월 신청";
  const d = Math.ceil((new Date(p.end + "T23:59:59") - new Date()) / 86400000);
  return d >= 0 ? `마감 D-${d}` : "마감됨";
}
function setMode(mode) { if (mode) $("#mode").textContent = mode === "llm" ? "AI 모드" : "규칙 모드 · API 키 없음"; }

// ================= 스토리 (메인) =================
// 혜택 1개 = 슬라이드 3장: ① 표지(금액·마감) ② 추천 이유·주요 조건 ③ 판정·다음 행동
const SLIDES = 3;
const DURATION = 6000; // 슬라이드당 자동 넘김(ms)
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
let gIdx = 0, sIdx = 0, elapsed = 0, lastTick = 0, holding = false, userPaused = false, ended = false;

function loadSeen() { try { return JSON.parse(localStorage.getItem("seenStories") || "[]"); } catch { return []; } }
function markSeen(id) { const s = loadSeen(); if (!s.includes(id)) { s.push(id); try { localStorage.setItem("seenStories", JSON.stringify(s)); } catch { /* 저장 불가 */ } } }
const inCat = (s, c) => c === "전체" || (c === "♥ 저장" ? loadSaved().includes(s.id) : (CAT_TAGS[c] || [c]).some((t) => s.tags.includes(t)));
const visible = () => stories.filter((s) => inCat(s, category));

async function loadFeed() {
  const data = await api("/api/feed", { session_id: sessionId, profile: {}, interests: [] });
  stories = data.stories; hiddenCount = data.hidden_count;
  setMode(data.mode);
  lastProfileSig = JSON.stringify(data.profile);
  renderCats(); go(0, 0);
}

function renderCats() {
  $("#cats").innerHTML = CATEGORIES.map((c) => {
    return `<button class="cat${c === category ? " on" : ""}" data-cat="${c}">${c}</button>`;
  }).join("");
  $("#cats").querySelectorAll(".cat").forEach((b) => (b.onclick = () => { category = b.dataset.cat; renderCats(); go(0, 0); }));
}


// ---- 가독성 헬퍼: 긴 문장을 줄 단위로 나눈다 ----
const sentences = (t) => esc(t).replace(/\.\s+/g, ".\n");                      // 문장마다 줄바꿈
const commaLines = (t) => esc(t).split(/,\s+/).join("\n");                     // "A, B" → 줄마다
function amountHtml(a) {  // "월 최대 20만원, 최대 12개월분 (회차별 상이)" → 줄마다, 괄호 설명은 작게
  const parts = [];
  for (const p of String(a || "").split(/,\s+|\s+(?=\+\s)/)) {
    if (parts.length && p.replace(/[+\s]/g, "").length < 5) parts[parts.length - 1] += " " + p;  // "+ 이자"처럼 짧은 건 앞 줄에 붙임
    else parts.push(p);
  }
  return parts.map((part) => {
    const m = part.match(/^(.*?)\s*(\([^()]*\))$/);
    return m && m[1] ? `<span class="a-line">${esc(m[1])}</span><span class="a-note">${esc(m[2])}</span>`
                     : `<span class="a-line">${esc(part)}</span>`;
  }).join("");
}

function slideHtml(s) {
  const tag = s.tags[0];
  if (sIdx === 0) return `
    <div class="slide cover">
      <div class="cover-illust" aria-hidden="true">${illust(tag, 72)}</div>
      <span class="chip">#${esc(tag)}</span>
      <h2>${esc(s.name)}</h2>
      <div class="amount">${amountHtml(s.amount)}</div>
      <p class="summary pre">${sentences(s.summary)}</p>
      <span class="pill">신청 기간 · ${esc(ddayText(s.period))}</span>
    </div>`;
  if (sIdx === 1) return `
    <div class="slide why-slide">
      <p class="eyebrow">이 혜택을 보여드린 이유</p>
      <div class="why pre"><b>추천 이유</b>${esc(s.reason)}</div>
      <p class="eyebrow">공고문 핵심 조건</p>
      <ul class="checks-list">${s.key_checks.map((c) => `<li><span>${esc(c.label)}</span>${vchip(c.verdict, c.verdict_text)}</li>`).join("")}</ul>
    </div>`;
  return `
    <div class="slide verdict-slide">
      <p class="eyebrow">지금까지 알려주신 정보로 보면</p>
      <div class="verdict-head">
        <span class="spill ${s.overall}">${lineIcon(s.overall)}${VERDICT_CHIP[s.overall] || ""}</span>
        <h3 class="verdict-title">${esc(verdictTitle(s))}</h3>
      </div>
      <p class="reason pre">${esc(verdictBody(s))}</p>
      <div class="slide-actions">
        <button class="primary" data-act="save-diagnose">${loadSaved().includes(s.id) ? "♥" : "♡"} 저장하고 자격 진단하기</button>
        <button class="ghost" data-act="detail">조건별 근거 · 신청 방법 보기</button>
      </div>
    </div>`;
}

function render() {
  const list = visible();
  const v = $("#viewer");
  if (ended || !list.length) {
    v.className = "viewer tone-intro";
    v.innerHTML = `<div class="slide end">
      <div class="big-emoji">✨</div>
      <h2>${list.length ? "모든 혜택 스토리를 봤어요" : "이 분야에 맞는 혜택이 없어요"}</h2>
      <p>${hiddenCount ? `조건이 맞지 않는 ${hiddenCount}개는 뺐어요.` : ""} SNS에서 본 지원금이 있다면 캡처를 올려 검증해보세요.</p>
      <div class="slide-actions"><button class="primary" data-act="verify-sample">📷 예시 캡처로 SNS 검증해보기</button>
      ${list.length ? '<button class="ghost" data-act="restart">처음부터 다시 보기</button>' : ""}</div></div>`;
    bindActions(); return;
  }
  const s = list[gIdx];
  const saved = loadSaved().includes(s.id);
  v.className = `viewer tone-${TAG_TONE[s.tags[0]] || "home"}`;
  v.dataset.id = s.id;
  v.innerHTML = `
    <div class="bars">${Array.from({ length: SLIDES }, (_, i) => `<span><i style="width:${i < sIdx ? 100 : 0}%"></i></span>`).join("")}</div>
    <div class="story-head">
      <span class="avatar story-av">${illust(s.tags[0], 22)}</span>
      <div class="sh-text"><b>${esc(s.agency)}</b></div>
      <button class="icon-btn pause" data-act="pause" aria-label="${userPaused ? "재생" : "일시정지"}">${userPaused
        ? '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12-7.5z" fill="currentColor"/></svg>'
        : '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor"/><rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor"/></svg>'}</button>
    </div>
    <div class="tap-zones" aria-hidden="true"><span class="tz prev"></span><span class="tz next"></span></div>
    ${slideHtml(s)}
    <div class="story-foot">
      <button class="ask" data-act="diagnose">AI에게 이 혜택 물어보기</button>
      <button class="icon-btn foot-btn ${saved ? "saved" : ""}" data-act="save" aria-label="${saved ? "저장 취소" : "저장"}" aria-pressed="${saved}"><img src="/static/icons/heart.svg" width="24" height="24" alt=""></button>
      <button class="icon-btn foot-btn" data-act="share" aria-label="공유"><img src="/static/icons/share.svg" width="24" height="24" alt=""></button>
    </div>
    <span class="sr" aria-live="polite">${esc(s.name)} ${sIdx + 1}번째 장</span>`;
  bindActions();
  if (sIdx === SLIDES - 1) markSeen(s.id);
}

function bindActions() { $("#viewer").querySelectorAll("[data-act]").forEach((b) => (b.onclick = (e) => { e.stopPropagation(); storyAction(b); })); }

function go(g, s) {
  const n = visible().length;
  ended = false;
  if (g >= n) { ended = true; g = Math.max(0, n - 1); }
  gIdx = Math.max(0, g); sIdx = s; elapsed = 0;
  render();
}
const nextSlide = () => (sIdx < SLIDES - 1 ? go(gIdx, sIdx + 1) : go(gIdx + 1, 0));
const prevSlide = () => (sIdx > 0 ? go(gIdx, sIdx - 1) : gIdx > 0 ? go(gIdx - 1, 0) : go(0, 0));

// 자동 넘김: 길게 누름·일시정지·챗봇/상세 열림·탭 숨김·모션 줄이기 설정이면 멈춘다
function isPaused() { return holding || userPaused || reduceMotion || ended || document.hidden || !$("#sheet").hidden || tab !== "home"; }
function tick(t) {
  const dt = lastTick ? t - lastTick : 0; lastTick = t;
  if (!isPaused() && visible().length) {
    elapsed += dt;
    const bar = $(`#viewer .bars span:nth-child(${sIdx + 1}) i`);
    if (bar) bar.style.width = `${Math.min(100, (elapsed / DURATION) * 100)}%`;
    if (elapsed >= DURATION) nextSlide();
  }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

// 탭(좌 1/3 이전 장, 나머지 다음 장) · 길게 눌러 일시정지
// 드래그: 카드가 손가락/마우스를 따라오고, 충분히 밀거나 빠르게 튕기면 다음·이전 혜택으로 넘어간다
const viewer = $("#viewer");
let press = null, holdTimer = null;
// 화면 자체가 길어져서 위아래 드래그(스크롤)는 브라우저 기본 스크롤로 처리.
// 여기서는 탭(슬라이드 넘김)과 길게 누르기(일시정지)만 다룬다.
viewer.addEventListener("pointerdown", (e) => {
  if (e.target.closest("button")) return;
  press = { x: e.clientX, y: e.clientY };
  holdTimer = setTimeout(() => { if (press) { holding = true; viewer.classList.add("held"); } }, 250);
});
viewer.addEventListener("pointermove", (e) => {
  if (press && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 10) { clearTimeout(holdTimer); press.moved = true; }
});
function endPress(e, cancelled) {
  if (!press) return;
  clearTimeout(holdTimer);
  const p = press; press = null;
  const wasHold = holding; holding = false; viewer.classList.remove("held");
  if (cancelled || p.moved || wasHold || ended) return; // 스크롤·드래그였으면 탭으로 치지 않음
  const r = viewer.getBoundingClientRect();
  (e.clientX - r.left < r.width / 3 ? prevSlide : nextSlide)();
}
viewer.addEventListener("pointerup", (e) => endPress(e, false));
viewer.addEventListener("pointercancel", (e) => endPress(e, true));

// PC: 양옆 버튼으로 이전·다음 혜택
function slideTo(dir) {
  const target = gIdx + dir;
  if (target < 0 || target >= visible().length) return;
  go(target, 0);
}
$("#prevB").onclick = () => slideTo(-1);
$("#nextB").onclick = () => slideTo(1);

async function storyAction(btn) {
  const id = $("#viewer").dataset.id;
  const s = stories.find((x) => x.id === id);
  switch (btn.dataset.act) {
    case "open-chat": return openChat();
    case "verify-sample": openChat(); return verifySample();
    case "restart": return go(0, 0);
    case "pause": userPaused = !userPaused; return render();
    case "diagnose": return diagnose(id);
    case "save-diagnose": {  // ♡ 저장하고 자격 진단하기
      const list = loadSaved();
      if (!list.includes(id)) { storeSaved([...list, id]); syncSaved(); renderCats(); toast("저장했어요 · 이어서 자격을 진단할게요"); }
      return diagnose(id);
    }
    case "detail": return openSheet(id);
    case "save": {
      const list = loadSaved(); const on = !list.includes(id);
      storeSaved(on ? [...list, id] : list.filter((x) => x !== id));
      syncSaved();
      renderCats(); render();
      if (!on) return toast("저장을 취소했어요");
      toast("저장했어요 · 이어서 자격을 진단할게요");
      return diagnose(id); // 관심 정책 저장 → 상세 자격 진단으로 연결
    }
    case "share": {
      const data = { title: s.name, text: `${s.name} — ${s.summary}`, url: s.apply_url };
      try {
        if (navigator.share) await navigator.share(data);
        else { await navigator.clipboard.writeText(`${data.text}\n${data.url}`); toast("공식 사이트 링크를 복사했어요"); }
      } catch { /* 공유 취소 */ }
    }
  }
}

document.addEventListener("keydown", (e) => {
  if (!$("#sheet").hidden) { if (e.key === "Escape") closeSheet(); return; }
  if ($("#chatPanel").classList.contains("open")) { if (e.key === "Escape") closeChat(); return; }
  if (e.key === "ArrowRight") nextSlide();
  else if (e.key === "ArrowLeft") prevSlide();
  else if (e.key === " " && document.activeElement === document.body) { e.preventDefault(); userPaused = !userPaused; render(); }
});

// ================= 챗봇 =================
// ================= 하단 탭: 홈(스토리) · 챗봇 · 내 정보 =================
let tab = "home";
async function switchTab(next) {
  const prev = tab; tab = next;
  document.body.dataset.tab = next;
  document.querySelectorAll(".tabbar .tab").forEach((b) => {
    const on = b.dataset.tab === next;
    b.classList.toggle("on", on);
    if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  const chat = next === "chat";
  $("#chatPanel").classList.toggle("open", chat); $("#chatPanel").setAttribute("aria-hidden", String(!chat));
  document.body.classList.toggle("chat-open", chat);
  $("#meView").hidden = next !== "me";
  if (chat) { $("#launcherDot").hidden = true; setTimeout(() => $("#input").focus(), 200); }
  if (next === "me") renderMe();
  if (next === "home") window.scrollTo(0, 0);
  if (prev !== "home" && next === "home" && profileDirty) {  // 챗봇에서 정보가 바뀌었으면 스토리를 다시 고른다
    profileDirty = false;
    await loadFeed();
    toast("내 정보로 스토리를 다시 골랐어요");
  }
}
const openChat = () => switchTab("chat");
const closeChat = () => switchTab("home");
document.querySelectorAll(".tabbar .tab").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
$("#closeChat").onclick = closeChat;
$("#profileBtn").onclick = () => switchTab("me");

// 내 정보 탭: 계정 · 내가 알려준 정보 · 저장한 혜택
function renderMe() {
  const acc = $("#meAccount");
  if (me?.user) {
    acc.innerHTML = `<div class="me-row"><img src="/static/brand/compass.png" width="44" height="44" alt="">
      <div><b>${esc(me.user.name)}님</b><small>${me.user.provider === "kakao" ? "카카오" : "Google"} 계정으로 로그인했어요</small></div></div>
      <button type="button" class="ghost small" id="meLogout">로그아웃</button>`;
    $("#meLogout").onclick = async () => { await fetch("/auth/logout", { method: "POST" }); toast("로그아웃했어요"); await loadMe(); renderMe(); };
  } else {
    acc.innerHTML = `<div class="me-row"><img src="/static/brand/compass.png" width="44" height="44" alt="">
      <div><b>로그인하고 내 정보 저장하기</b><small>다음에 다시 와도 이어서 진단할 수 있어요</small></div></div>
      <a class="primary small" href="/login?next=/">로그인</a>`;
  }
  renderProfile();
  if (!consent) $("#profile").insertAdjacentHTML("beforeend",
    '<div class="pf-actions"><button type="button" class="primary small" id="meStart">챗봇에서 맞춤 진단 시작하기</button></div>');
  const start = $("#meStart"); if (start) start.onclick = openChat;
  const saved = loadSaved().map((id) => stories.find((s) => s.id === id)).filter(Boolean);
  $("#meSaved").innerHTML = saved.length
    ? saved.map((s) => `<button type="button" class="me-item" data-open="${esc(s.id)}"><b>${esc(s.name)}</b><small>${esc(s.amount)}</small></button>`).join("")
    : '<p class="me-empty">스토리에서 ♡를 누르면 여기에 모여요.</p>';
  $("#meSaved").querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openSheet(b.dataset.open)));
}

function addMsg(text, who) {
  const el = document.createElement("div");
  el.className = `msg ${who}`; el.textContent = text;
  $("#log").appendChild(el); $("#log").scrollTop = $("#log").scrollHeight;
  return el;
}
function addRich(html) {
  const el = document.createElement("div");
  el.className = "msg bot rich"; el.innerHTML = html;
  el.querySelectorAll("[data-open]").forEach((b) => (b.onclick = () => openSheet(b.dataset.open)));
  $("#log").appendChild(el); $("#log").scrollTop = $("#log").scrollHeight;
  return el;
}

// 질문 하나를 그린다: 버튼(칩) · 복수 선택 · 연·월 선택. 버튼을 누르면 그 글자가 내 메시지로 들어간다.
function renderChips(questions = [], extra = []) {
  const box = $("#chips");
  box.innerHTML = "";
  const add = (label, fn, cls = "") => {
    const b = document.createElement("button");
    b.className = `chip-btn ${cls}`; b.type = "button"; b.textContent = label; b.onclick = fn; box.appendChild(b);
    return b;
  };
  const q = questions[0];
  if (q) {
    const isSkip = (c) => /건너뛰기|잘 모르겠어요/.test(c);
    if (q.input === "multi") renderMulti(box, q, add, isSkip);
    else if (q.input === "ym") renderYM(box, q, add);
    else q.chips.forEach((c) => {
      if (c === "직접 입력") add(c, () => { $("#input").placeholder = "예: 월 150만 원"; $("#input").focus(); }, "alt");
      else add(c, () => send(c), isSkip(c) ? "alt" : "");
    });
    if (q.input !== "multi" && q.input !== "ym" && /모름/.test(q.question) && !q.chips.includes("모름")) add("모름", () => send("모름"), "alt");
    if (!q.basic) add("지금까지 정보로 판정하기", () => send("", true), "soft")
      .insertAdjacentHTML("beforeend", '<img src="/static/icons/arrow-right.svg" width="14" height="14" alt="">');
  }
  extra.forEach(([label, fn, kind]) => {
    const b = add(label, fn, "soft");
    if (kind === "camera") b.insertAdjacentHTML("afterbegin", '<img src="/static/icons/chip-camera.svg" width="15" height="15" alt="">');
  });
}

function renderMulti(box, q, add, isSkip) {
  const picked = new Set();
  const done = document.createElement("button");
  q.chips.filter((c) => !isSkip(c)).forEach((c) => {
    const b = add(c, () => {
      picked.has(c) ? picked.delete(c) : picked.add(c);
      b.classList.toggle("on", picked.has(c)); b.setAttribute("aria-pressed", picked.has(c));
      done.disabled = !picked.size; done.textContent = picked.size ? `선택 완료 (${picked.size})` : "선택 완료";
    }, "toggle");
    b.setAttribute("aria-pressed", "false");
  });
  done.type = "button"; done.className = "chip-btn done"; done.textContent = "선택 완료"; done.disabled = true;
  done.onclick = () => send([...picked].join(", "));
  box.appendChild(done);
  q.chips.filter(isSkip).forEach((c) => add(c, () => send(c), "alt"));
}

function renderYM(box, q, add) {
  const now = new Date().getFullYear();
  const wrap = document.createElement("div");
  wrap.className = "ym";
  const years = Array.from({ length: now - 1959 - 14 }, (_, i) => now - 14 - i);
  wrap.innerHTML = `<select aria-label="출생 연도"><option value="">연도</option>${years.map((y) => `<option${y === 2000 ? " selected" : ""}>${y}</option>`).join("")}</select>
    <select aria-label="출생 월"><option value="">월</option>${Array.from({ length: 12 }, (_, i) => `<option>${i + 1}</option>`).join("")}</select>
    <button type="button" class="chip-btn done" disabled>확인</button>`;
  const [ys, ms] = wrap.querySelectorAll("select");
  const ok = wrap.querySelector("button");
  const upd = () => (ok.disabled = !(ys.value && ms.value));
  ys.onchange = upd; ms.onchange = upd;
  ok.onclick = () => send(`${ys.value}년 ${ms.value}월`);
  box.appendChild(wrap);
  q.chips.forEach((c) => add(c, () => send(c), "alt"));  // 답변 건너뛰기
}

// 내 정보 (설정): 조회 · 항목별 수정 · 모두 지우기 · 동의 철회 · (로그인 시) 계정 저장 삭제
const EDITABLE = new Set(["age", "region", "living_with", "housing_type", "monthly_income", "activities", "interests",
  "deposit", "monthly_rent", "is_homeless", "is_household_head", "household_size", "parent_monthly_income",
  "parent_household_size", "assets", "living_with_parents", "employment_status"]);
let lastProfileItems = [];
function renderProfile(items = lastProfileItems) {
  lastProfileItems = items;
  $("#profileCount").textContent = items.length ? `(${items.length})` : "";
  const box = $("#profile");
  const head = `<div class="pf-head"><b>내 정보</b><button type="button" class="pf-fold" aria-label="내 정보 접기"><img src="/static/icons/chevron-up.svg" width="16" height="16" alt=""></button></div>`;
  setTimeout(() => { const f = box.querySelector(".pf-fold"); if (f) f.onclick = () => (box.hidden = true); });
  if (!consent) {
    box.innerHTML = head + `<dt>동의 전</dt><dd>개인정보 수집·이용에 동의하면\n대화로 알려주신 정보가 여기에 정리돼요.</dd>
      <div class="pf-actions"><a href="/privacy" target="_blank" rel="noopener">개인정보 처리방침</a></div>`;
    return;
  }
  const rows = items.length
    ? items.map((i) => `<dt>${esc(i.label)}</dt><dd><span>${esc(i.value)}</span>${EDITABLE.has(i.field)
        ? `<button type="button" class="pf-edit" data-edit="${esc(i.field)}">수정</button>` : ""}</dd>`).join("")
    : "<dt>아직 없어요</dt><dd>대화로 알려주시면 여기에 정리돼요.</dd>";
  const saved = me?.consent === "yes";
  box.innerHTML = head + rows + `
    <div class="pf-actions">
      <span>🔒 동의 ${esc(fmtAt(consent.at))} · 처리방침 ${esc(consent.version)}</span>
      <a href="/privacy" target="_blank" rel="noopener">처리방침</a>
    </div>
    <div class="pf-actions">
      <button type="button" id="clearProfile">내 정보 모두 지우기</button>
      <button type="button" id="withdraw">동의 철회</button>
    </div>
    ${saved ? `<div class="pf-actions"><span>☁️ 내 계정에 저장 중 · 90일 보관</span><button type="button" id="deleteData">저장된 내 정보 삭제</button></div>` : ""}`;
  box.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => editField(b.dataset.edit)));
  $("#clearProfile").onclick = clearProfile;
  $("#withdraw").onclick = withdrawConsent;
  const del = $("#deleteData");
  if (del) del.onclick = deleteAccountData;
}

function applyData(data) {
  benefits = data.benefits || benefits;
  if ("consent" in data) consent = data.consent;
  setMode(data.mode);
  if (data.profile) {
    renderProfile(data.profile);
    const sig = JSON.stringify(data.profile);
    if (sig !== lastProfileSig) { profileDirty = true; lastProfileSig = sig; }
  }
  if (sheetId && !$("#sheet").hidden) renderDetail(sheetId);
}

const SHORT = { PASS: "충족", FAIL: "미충족", CHECK_REQUIRED: "확인 필요", MISSING: "정보 필요" };
const OVERALL_SHORT = { PASS: "신청 가능", FAIL: "받기 어려움", CHECK_REQUIRED: "추가 확인", MISSING: "정보 필요" };
// 결과 카드: '청년미래적금 — 연령 충족 · 소득 신고 여부 확인 필요 · …' 처럼 조건별 상태 + 근거 문장
const resultList = (list) => `<div class="rlist">${list.map((b) => {
  const key = b.results.filter((r) => r.verdict !== "PASS").concat(b.results.filter((r) => r.verdict === "PASS")).slice(0, 3)
    .sort((x, y) => x.no - y.no);
  const why = b.results.find((r) => r.verdict === "FAIL") || b.results.find((r) => r.verdict === "CHECK_REQUIRED");
  const src = why || b.results[0];
  return `<button class="rcard ${b.overall}" data-open="${b.id}">
    <span class="rtop"><b>${esc(b.name)}</b>${vchip(b.overall, OVERALL_SHORT[b.overall])}</span>
    <span class="rconds">${key.map((r) => vchip(r.verdict, `${r.label} ${SHORT[r.verdict]}`)).join("")}</span>
    ${src ? `<span class="rsrc">근거 · “${esc(src.source_text)}”</span>` : ""}
  </button>`;
}).join("")}</div>`;

async function send(message, force = false) {
  if (!consent) {  // 동의 전에는 개인정보 질문·분석을 하지 않는다
    if (message) addMsg(message, "me");
    addMsg("맞춤 진단을 시작하려면 먼저 개인정보 수집·이용에 동의가 필요해요.", "bot");
    return showConsentCard();
  }
  if (message) addMsg(message, "me");
  $("#input").placeholder = "상황을 말하거나 캡처를 올려보세요";
  $("#chips").innerHTML = "";
  const typing = addMsg("조건을 확인하고 있어요…", "bot typing");
  try {
    const data = await api("/api/chat", { session_id: sessionId, message, force_result: force });
    typing.remove();
    addMsg(data.reply, "bot");
    if (data.final) {
      const order = { PASS: 0, CHECK_REQUIRED: 1, MISSING: 2, FAIL: 3 };
      const sorted = [...data.benefits].sort((a, b) => order[a.overall] - order[b.overall]);
      const mine = sorted.filter((b) => b.interested), others = sorted.filter((b) => !b.interested);
      addRich(`<p class="rhead">조건별 판정 결과 · 카드를 누르면 근거 문장과 신청 방법을 볼 수 있어요</p>${resultList(mine)}
        ${others.length ? `<details class="others"><summary>관심 분야 밖 혜택 ${others.length}개 보기</summary>${resultList(others)}</details>` : ""}`);
      const note = document.createElement("p");
      note.className = "chat-notice";
      note.innerHTML = '<img src="/static/icons/notice-info.svg" width="15" height="15" alt="">최종 수급 자격은 해당 기관의 심사로 결정돼요.';
      $("#log").appendChild(note);
    }
    if (data.explanation) addMsg(`🤖 AI 설명\n${data.explanation}`, "bot ai");
    applyData(data);
    renderChips(data.questions, data.final ? [["스토리로 돌아가기", closeChat], ["예시 SNS 캡처 검증해보기", verifySample, "camera"]] : []);
    if (data.ask_consent) askConsent();
  } catch (e) {
    typing.remove();
    addMsg(e.message, "bot");
    if (/동의/.test(e.message)) { consent = null; showConsentCard(); }
  }
}

// 피드에서 고른 혜택 → 챗봇에서 자격 진단 이어가기
async function diagnose(id) {
  openChat();
  if (!consent) { afterConsent = () => diagnose(id); return showConsentCard(); }
  try {
    const data = await api(`/api/state${sessionId ? `?session_id=${sessionId}` : ""}`);
    applyData(data);
    const b = data.benefits.find((x) => x.id === id);
    let msg = `'${b.name}' 자격을 진단할게요.\n공고문 조건 ${b.results.length}개를 순서대로 비교했어요.\n\n지금 결과: ${b.overall_text}\n${b.overall_reason}`;
    if (data.questions.length) msg += `\n\n정확히 판정하려면 몇 가지만 더 여쭤볼게요.\n${data.questions.map((q) => `• ${q.question}`).join("\n")}`;
    addMsg(msg, "bot");
    addRich(`<button class="primary" data-open="${b.id}">조건별 판정과 신청 방법 보기</button>`);
    renderChips(data.questions);
  } catch (e) { addMsg(e.message, "bot"); }
}

$("#form").onsubmit = (e) => {
  e.preventDefault();
  const v = $("#input").value.trim();
  if (!v) return;
  $("#input").value = ""; $("#input").style.height = "";
  send(v);
};
$("#input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#form").requestSubmit(); }
});
$("#input").addEventListener("input", (e) => { e.target.style.height = ""; e.target.style.height = `${e.target.scrollHeight}px`; });

// ================= 챗봇 안 SNS 캡처 검증 =================
const STATUS_TEXT = { MATCH: ["PASS", "일치"], MISMATCH: ["FAIL", "다름"], NOT_IN_OFFICIAL: ["CHECK_REQUIRED", "공식 공고에 없음"], UNCLEAR: ["MISSING", "판단 어려움"] };
const POST_TONE = { MATCH: "PASS", MISMATCH: "FAIL", OUTDATED: "CHECK_REQUIRED", NOT_FOUND: "MISSING", NOT_POLICY: "MISSING" };

// 업로드 전에 이미지를 줄인다 (긴 변 1600px, JPEG) — 서버리스 요청 크기 제한(4.5MB) 안으로
async function shrinkImage(blob) {
  if (blob.size < 900 * 1024) return blob;
  try {
    const bmp = await createImageBitmap(blob);
    const scale = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(bmp, 0, 0, c.width, c.height);
    const out = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.85));
    return out && out.size < blob.size ? out : blob;
  } catch { return blob; }
}

async function verifyImage(blob) {
  if (!/^image\/(png|jpeg|webp)$/.test(blob.type)) return addMsg("PNG, JPG, WEBP 이미지만 올릴 수 있어요.", "bot");
  if (blob.size > 15 * 1024 * 1024) return addMsg("이미지는 15MB 이하로 올려주세요.", "bot");
  blob = await shrinkImage(blob);
  if (blob.size > 3 * 1024 * 1024) return addMsg("이미지가 너무 커요. 화면 일부만 캡처해서 다시 올려주세요.", "bot");
  const reader = new FileReader();
  reader.onload = async () => {
    const img = document.createElement("div");
    img.className = "msg me img"; img.innerHTML = `<img src="${reader.result}" alt="올린 SNS 캡처">`;
    $("#log").appendChild(img);
    const typing = addMsg("게시글을 읽고 공식 공고와 비교하고 있어요… (10~20초)", "bot typing");
    try {
      const data = await api("/api/verify", { session_id: sessionId, image_base64: String(reader.result).split(",")[1], media_type: blob.type });
      typing.remove();
      renderVerify(data);
    } catch (e) {
      typing.remove();
      addMsg(`검증하지 못했어요. ${e.message}`, "bot");
    }
  };
  reader.readAsDataURL(blob);
}
async function verifySample() { verifyImage(await (await fetch("/static/samples/sns_youth_rent.png")).blob()); }
$("#file").onchange = (e) => { if (e.target.files[0]) verifyImage(e.target.files[0]); e.target.value = ""; };

function renderVerify(data) {
  const c = data.check;
  const d = data.diagnosis;
  const claims = c.claims.map((x) => {
    const [code, label] = STATUS_TEXT[x.status];
    return `<li><div class="vrow"><span>${esc(x.topic)}</span>${badge(code, label)}</div>
      <div class="vs">게시글: <b>${esc(x.post_says)}</b></div>
      <div class="vs">공식: <b>${esc(x.official_says || "—")}</b></div>
      <div class="vs">${esc(x.note)}</div></li>`;
  }).join("");
  addRich(`<div class="vcard">
    <div class="vhead ${POST_TONE[data.verdict]}">${esc(data.verdict_text)}</div>
    <div>${esc(c.summary)}</div>
    ${claims ? `<ul class="vclaims">${claims}</ul>` : ""}
    <div class="vs" style="color:var(--muted);font-size:12px">${esc(c.freshness_note)}</div>
    ${d ? `<div style="margin-top:10px"><b>나에게 해당될까?</b> ${badge(d.overall, d.overall_text)}<div class="pre" style="font-size:13px;margin-top:4px">${esc(d.overall_reason)}</div>
      <button class="primary" data-open="${d.id}">공식 기준으로 조건별 진단 보기</button></div>`
      : c.matched_benefit_id && !consent
        ? `<div style="margin-top:10px;font-size:13px">나에게 해당되는지는 개인정보 수집·이용에 동의하고 시작하면 확인할 수 있어요.</div>`
        : `<div style="margin-top:10px;font-size:13px">등록된 공식 공고와 연결되지 않아 자격을 판정하지 않았어요. 정부24 '보조금24'나 해당 기관 누리집에서 공식 공고를 확인해주세요.</div>`}
  </div>`);
  if (d) api(`/api/state?session_id=${sessionId}`).then(applyData).catch(() => {});
}

// ================= 상세 시트 =================
async function openSheet(id) {
  if (!benefits.find((b) => b.id === id)) {
    try { applyData(await api(`/api/state${sessionId ? `?session_id=${sessionId}` : ""}`)); } catch (e) { return toast(e.message); }
  }
  sheetId = id;
  $("#sheet").hidden = false;
  renderDetail(id);
  $(".sheet-panel").scrollTop = 0;
}
function closeSheet() { $("#sheet").hidden = true; sheetId = null; }
$("#sheet").querySelectorAll("[data-close]").forEach((b) => (b.onclick = closeSheet));

function periodHtml(p, id) {
  if (p.type !== "window") return `<p>${esc(ddayText(p))} ${p.sample ? '<span class="sample">예시 일정</span>' : ""}</p>`;
  const live = !ddayText(p).includes("마감됨");
  return `<p><b>${esc(p.start)} ~ ${esc(p.end)}</b> (${esc(ddayText(p))}) ${p.sample ? '<span class="sample">예시 일정</span>' : ""}<br>${esc(p.note || "")}</p>
    ${live ? `<a class="ghost small" href="/api/ics/${id}" download>🔔 마감 3일 전 알림 받기 (캘린더 추가)</a>` : ""}`;
}

async function confirmCondition(benefitId, no, confirmed) {
  try {
    const data = await api("/api/confirm", { session_id: sessionId, benefit_id: benefitId, no, confirmed });
    applyData(data);
    const b = data.benefits.find((x) => x.id === benefitId);
    if (confirmed && b && b.overall === "PASS") toast("모든 조건이 확인됐어요 ✅ 신청 방법을 확인해보세요");
  } catch (e) { toast(e.message); }
}

function renderDetail(id) {
  const b = benefits.find((x) => x.id === id);
  if (!b) return;
  const r = b.recipient;
  const conds = b.results.map((c, i) => `
    <li class="cond ${c.verdict}">
      <span class="lstat ${c.verdict}">${lineIcon(c.verdict)}${esc(SHORT_TEXT[c.verdict] || c.verdict_text)}</span>
      <strong class="cond-title">${c.no}번 조건 · ${esc(c.label)}</strong>
      <p class="pre cond-reason">${esc(c.reason)}</p>
      ${c.verdict === "CHECK_REQUIRED" && c.how_to_check ? `<p class="how">확인 방법: ${esc(c.how_to_check)}</p>` : ""}
      ${c.verdict === "CHECK_REQUIRED" && b.overall !== "FAIL" ? `<button class="confirm-btn" data-no="${c.no}">확인했어요, 조건에 맞아요</button>` : ""}
      <button class="src-btn" data-i="${i}">원문 근거 보기</button>
      ${c.confirmed ? `<button class="src-btn undo-btn" data-no="${c.no}">확인 취소</button>` : ""}
      <blockquote class="src" id="src-${i}" hidden>“${esc(c.source_text)}”</blockquote>
    </li>`).join("");

  const altCards = b.alternatives.filter((a) => a.benefit_id && benefits.some((x) => x.id === a.benefit_id));
  const altTexts = b.alternatives.filter((a) => !altCards.includes(a));
  const alts = b.alternatives.length ? `
    <section class="d-sec alt-sec"><h3 class="d-h">대신 받을 수 있는 혜택${altCards.length ? ` ${altCards.length}개가 있어요` : "도 확인해보세요"}</h3>
      ${altCards.map((a) => {
        const t = benefits.find((x) => x.id === a.benefit_id);
        return `<button class="alt-card" data-open="${t.id}"><span class="alt-agency">${esc(t.agency)}</span>
          <span class="lstat ${t.overall}">${lineIcon(t.overall)}${esc(t.overall_text)}</span>
          <strong>${esc(t.name)}</strong><span class="alt-text">${esc(a.text)}</span></button>`;
      }).join("")}
      ${altTexts.map((a) => `<p class="alt-note">• ${esc(a.text)}</p>`).join("")}
    </section>` : "";

  const prep = b.overall === "FAIL" ? "" : `
    ${b.input_fields.length ? `<section class="d-sec"><h3 class="d-h">신청 시 입력할 정보</h3>
      ${b.input_fields.map((f) => `<p class="d-line">• ${esc(f)}</p>`).join("")}</section>` : ""}
    ${b.documents.length ? `<section class="d-sec"><h3 class="d-h">제출 서류와 발급처</h3>
      <div class="doc-table"><div class="doc-row head"><span>서류</span><span>발급처</span></div>
      ${b.documents.map((doc) => `<div class="doc-row"><span>${esc(doc.name)}${doc.note ? `<small>${esc(doc.note)}</small>` : ""}</span>
        <span>${doc.url ? `<a href="${esc(doc.url)}" target="_blank" rel="noopener">${esc(doc.issuer)}</a>` : esc(doc.issuer)}</span></div>`).join("")}
      </div></section>` : ""}
    <section class="d-sec"><h3 class="d-h">단계별 신청 방법</h3>
      <ol class="steps">${b.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol></section>
    <section class="d-sec"><h3 class="d-h">신청 기간</h3>${periodHtml(b.period, b.id)}</section>
    <div class="apply">
      <a class="primary apply-btn" href="${esc(b.apply_url)}" target="_blank" rel="noopener">신청하러 가기 · ${esc(b.apply_site)} ↗</a>
      <small>개인정보 보호를 위해 대리 신청은 하지 않아요.\n공식 사이트로 이동만 도와드려요.</small>
    </div>`;

  const [amountMain, ...amountRest] = amountLines(r.amount);
  const d = $("#detail");
  d.innerHTML = `
    <div class="d-head">
      <h2>${esc(b.name)}</h2>
      <div class="agency"><span>${esc(b.agency)}</span></div>
      <span class="spill ${b.overall}">${lineIcon(b.overall)}${esc(b.overall_text)}</span>
    </div>
    <div class="d-amount"><span class="d-label">지원 금액</span><strong>${esc(amountMain || "")}</strong>
      ${amountRest.map((t) => `<span class="d-sub">${esc(t)}</span>`).join("")}</div>
    <p class="d-summary pre">${sentences(b.summary)}</p>
    <section class="d-sec"><h3 class="d-h">누가, 어떻게 받나요</h3>
      <dl class="recv">
        <div><dt>수령 대상</dt><dd class="pre">${commaLines(r.who)}</dd></div>
        <div><dt>지급 방식</dt><dd class="pre">${esc(r.payment).replace(/\s+—\s+/, "\n")}</dd></div>
        <div><dt>수령 방법</dt><dd class="pre">${sentences(r.how_received)}</dd></div>
      </dl>
      <p class="d-notice">ⓘ 최종 수급 자격은 해당 기관의 심사로 결정돼요.\n이 화면은 공고문 조건과 입력하신 정보를 비교한 결과예요.</p>
    </section>
    <section class="d-sec"><h3 class="d-h">신청 자격 확인</h3>
      <ol class="conds">${conds}</ol>
      <div class="total pre ${b.overall}">종합 결과\n${esc(b.overall_reason)}</div>
      ${b.overall === "MISSING" ? `<div class="detail-actions"><button class="primary small" id="continueChat">챗봇에서 남은 정보 알려주기</button></div>` : ""}
    </section>
    ${alts}${prep}
    <p class="fineprint">출처: ${esc(b.source)}${b.checked_at ? ` · ${esc(b.checked_at)} 공식 자료와 대조` : ""}
      ${(b.source_urls || []).map((u, i) => `<br><a href="${esc(u)}" target="_blank" rel="noopener">공식 출처 ${i + 1} ↗</a>`).join("")}</p>`;

  d.querySelectorAll(".src-btn[data-i]").forEach((btn) => (btn.onclick = () => {
    const q = $(`#src-${btn.dataset.i}`); q.hidden = !q.hidden;
    btn.textContent = q.hidden ? "원문 근거 보기" : "원문 근거 닫기";
  }));
  d.querySelectorAll("[data-open]").forEach((btn) => (btn.onclick = () => { sheetId = btn.dataset.open; renderDetail(sheetId); $(".sheet-panel").scrollTop = 0; }));
  d.querySelectorAll(".confirm-btn").forEach((btn) => (btn.onclick = () => confirmCondition(b.id, +btn.dataset.no, true)));
  d.querySelectorAll(".undo-btn").forEach((btn) => (btn.onclick = () => confirmCondition(b.id, +btn.dataset.no, false)));
  const cont = $("#continueChat");
  if (cont) cont.onclick = () => { closeSheet(); diagnose(b.id); };
}

// ================= 시작 / 처음부터 =================
function greet() {
  const hero = document.createElement("div");
  hero.className = "welcome";
  hero.innerHTML = `
    <img class="welcome-logo" src="/static/brand/compass.png" alt="" width="72" height="72">
    <div class="welcome-text"><h2>안녕하세요!\n혜택길잡이 AI예요.</h2><p>아래 내용을 편하게 말씀해주세요.</p></div>
    <ul class="ask-card">
      <li><span class="ask-ico blue"><img src="/static/icons/q-age.svg" width="18" height="18" alt=""></span><b>나이</b></li>
      <li><span class="ask-ico violet"><img src="/static/icons/q-home.svg" width="18" height="18" alt=""></span><span><b>사는 곳</b><small>월세·전세·부모님 집</small></span></li>
      <li><span class="ask-ico green"><img src="/static/icons/q-work.svg" width="18" height="18" alt=""></span><b>일하는지, 소득은 얼마인지</b></li>
    </ul>
    <p class="welcome-info"><img src="/static/icons/info-shield.svg" width="18" height="18" alt=""><span>공고문 조건을 하나씩 비교해서\n정말 받을 수 있는지 알려드릴게요.</span></p>
    <p class="welcome-info"><img src="/static/icons/info-camera.svg" width="20" height="20" alt=""><span><b>SNS에서 본 지원금이 있다면 캡처를 올려주세요.</b>\n공식 공고와 비교해드려요.</span></p>`;
  $("#log").appendChild(hero);
  renderChips([], [["예: 26살, 월세, 연봉 2,800만 원", () => send("26살, 월세, 연봉 2,800만 원")],
                   ["예시 SNS 캡처 검증해보기", verifySample, "camera"]]);
  // 로그인할 때 이미 동의했으면 동의 카드 없이 바로 시작 (로그인 상태를 확인한 뒤에 결정)
  meReady.then(() => { if (!consent && !me?.agreed) showConsentCard(); });
}

// ================= 개인정보 수집·이용 동의 (필수) =================
let consent = null;        // 서버에 기록된 동의 {at, version} — null이면 개인정보 질문·분석 안 함
let afterConsent = null;   // 동의 후 이어서 할 일 (예: 스토리에서 '진단하기'를 눌렀던 혜택)
const fmtAt = (iso) => { try { return new Date(iso).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" }); } catch { return iso; } };

function showConsentCard() {
  // 아직 답하지 않은 동의 카드가 있으면 새로 만들지 않고 그 카드를 보여준다
  const pending = [...document.querySelectorAll("#log .consent-card")].find((c) => c.querySelector("[data-c]"));
  if (pending) { pending.scrollIntoView({ block: "center" }); return; }
  $("#chips").innerHTML = "";
  const el = addRich(`<div class="consent-card">
    <b>🔒 개인정보 수집·이용 안내 <span class="req">필수</span></b>
    <p>맞춤 혜택을 찾으려면 몇 가지 정보가 필요해요. 시작하기 전에 확인해주세요.</p>
    <dl class="consent-dl">
      <dt>수집 목적</dt><dd>사용자별 맞춤 혜택 추천 및 신청 자격 분석</dd>
      <dt>수집 항목</dt><dd>출생연월, 거주 지역(시·도), 함께 사는 사람, 주거 형태, 소득, 현재 활동, 관심 분야\n혜택 판정에 필요할 때만: 보증금·월세·무주택·세대주·재산 등</dd>
      <dt>이용 범위</dt><dd>개인별 혜택 분석과 맞춤 추천\n분석을 위해 입력 내용이 AI(Google Gemini)로 전송돼요</dd>
      <dt>보유 기간</dt><dd>마지막 대화 후 2시간 뒤 자동 삭제\n(로그인 후 '계정에 저장'에 따로 동의하면 90일)</dd>
      <dt>수집 안 함</dt><dd>이름, 주민등록번호, 전화번호, 상세 주소</dd>
    </dl>
    <p class="consent-refuse">동의를 거부할 권리가 있어요. 거부하면 맞춤 추천은 이용할 수 없지만, 혜택 둘러보기와 SNS 캡처 검증은 그대로 쓸 수 있어요.</p>
    <a class="policy-link" href="/privacy" target="_blank" rel="noopener">개인정보 처리방침 전문 보기 ↗</a>
    <div class="consent-actions"><button type="button" class="primary" data-c="1">동의하고 시작하기</button><button type="button" class="ghost" data-c="0">동의하지 않기</button></div>
  </div>`);
  el.querySelectorAll("[data-c]").forEach((b) => (b.onclick = () => decideConsent(b.dataset.c === "1", el)));
}

async function decideConsent(agree, card) {
  try {
    const data = await api("/api/consent", { session_id: sessionId, agree });
    if (agree) {  // 동의하면 안내 카드는 대화에서 지우고 바로 질문으로 (동의 일시는 '내 정보' 탭에 남음)
      card.remove();
      toast("동의했어요");
    } else {
      card.querySelector(".consent-actions").innerHTML = '<span class="consent-done">동의하지 않았어요</span>';
    }
    if (!agree) {
      sessionId = null; consent = null; afterConsent = null; renderProfile([]);
      addMsg("알겠어요. 개인정보는 받지 않을게요.\n스토리에서 혜택을 자유롭게 둘러보세요.\n\n맞춤 추천이 필요해지면 언제든 다시 동의할 수 있어요.", "bot");
      return renderChips([], [["스토리 둘러보기", closeChat], ["다시 동의하기", showConsentCard], ["예시 SNS 캡처 검증해보기", verifySample, "camera"]]);
    }
    applyData(data);
    if (afterConsent) { const next = afterConsent; afterConsent = null; return next(); }
    if (me?.has_saved_profile) return offerResume();
    addMsg(`좋아요! 한 번에 하나씩 여쭤볼게요.\n버튼을 누르거나 직접 입력해도 돼요.\n\n${data.questions[0].question}`, "bot");
    renderChips(data.questions);
  } catch (e) { toast(e.message); }
}

// 내 정보: 항목 수정 · 모두 지우기 · 동의 철회
async function editField(field) {
  openChat();
  try {
    const data = await api("/api/profile/ask", { session_id: sessionId, field });
    const q = data.questions[0];
    addMsg(`'${q.label}'을(를) 다시 알려주세요.\n${q.question}`, "bot");
    renderChips(data.questions);
  } catch (e) { toast(e.message); }
}
async function clearProfile() {
  if (!confirm("지금까지 알려주신 정보를 모두 지울까요?\n(동의는 유지되고, 처음 질문부터 다시 시작해요)")) return;
  try {
    const r = await fetch(`/api/profile?session_id=${encodeURIComponent(sessionId)}`, { method: "DELETE" });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || "지우지 못했어요.");
    applyData(data); openChat();
    addMsg(`내 정보를 모두 지웠어요.\n처음부터 다시 여쭤볼게요.\n\n${data.questions[0].question}`, "bot");
    renderChips(data.questions);
  } catch (e) { toast(e.message); }
}
async function withdrawConsent() {
  if (!confirm("개인정보 수집·이용 동의를 철회할까요?\n지금까지 알려주신 정보가 모두 삭제되고, 맞춤 추천이 중단돼요.")) return;
  try {
    await api("/api/consent", { session_id: sessionId, agree: false });
    sessionId = null; consent = null; profileDirty = true; renderProfile([]); openChat();
    addMsg("동의를 철회하고 정보를 모두 삭제했어요.\n혜택 둘러보기는 그대로 할 수 있어요.", "bot");
    renderChips([], [["다시 동의하기", showConsentCard], ["스토리 둘러보기", closeChat]]);
  } catch (e) { toast(e.message); }
}

$("#reset").onclick = async () => {
  if (sessionId) await api("/api/reset", { session_id: sessionId }).catch(() => {});
  sessionId = null; benefits = []; profileDirty = false; category = "전체";
  consent = null; afterConsent = null;
  $("#log").innerHTML = ""; renderProfile([]); greet(); closeSheet();
  await loadFeed();
};

// ================= 로그인 상태 (카카오·구글 SSO) =================
let me = null;  // /api/me 응답 (로그인·저장 상태)
let consentAsked = false;

async function loadMe() {
  try {
    me = await api("/api/me");
    const box = $("#account");
    const user = me.user;
    if (!user) { box.innerHTML = `<a class="login-link" href="/login?next=${encodeURIComponent(location.pathname)}">로그인</a>`; renderProfile(); return; }
    // 로그인 후 동의 화면을 건너뛰고 나왔으면 다시 동의 화면으로
    if (!me.agreed) return location.replace(`/consent?next=${encodeURIComponent(location.pathname)}`);
    box.innerHTML = `<span class="me"><i class="prov ${esc(user.provider)}" aria-hidden="true"></i>${esc(user.name)}님</span>
      <button type="button" class="logout" id="logoutBtn">로그아웃</button>`;
    $("#logoutBtn").onclick = async () => { await fetch("/auth/logout", { method: "POST" }); toast("로그아웃했어요"); loadMe(); };
    renderProfile();
    if (me.agreed && !consent) await useLoginConsent();
    if (!me.storage) return;
    // ♥ 저장 목록: 이 기기 + 계정에 있던 것을 합쳐서 양쪽에 반영
    const merged = [...new Set([...loadSaved(), ...me.saved])];
    storeSaved(merged);
    if (merged.length !== me.saved.length) syncSaved();
    renderCats(); render();
    if (me.has_saved_profile && consent) offerResume();  // 동의 전이면 동의 직후에 제안
  } catch { /* 로그인 기능 없이도 서비스는 동작 */ }
}

// 로그인 직후 동의 화면에서 받은 동의를 이 대화에 적용하고 첫 질문부터 바로 시작
async function useLoginConsent() {
  try {
    const data = await api("/api/consent", { session_id: sessionId, agree: true, from_login: true });
    applyData(data); renderProfile();
    if (me.has_saved_profile || !data.questions?.length) return;  // 저장된 정보가 있으면 아래에서 이어서 진단을 제안
    addMsg(`${me.user.name}님, 동의해주셔서 바로 시작할게요.\n버튼을 누르거나 직접 입력해도 돼요.\n\n${data.questions[0].question}`, "bot");
    renderChips(data.questions);
  } catch { showConsentCard(); }  // 동의 기록이 만료됐으면 챗봇에서 다시 동의
}

function syncSaved() {
  if (me?.user && me.storage) api("/api/account/saved", { ids: loadSaved() }).catch(() => {});
}

// 지난번 정보로 이어서 진단
function offerResume() {
  addMsg(`${me.user.name}님, 지난번에 저장한 내 정보가 있어요.\n이어서 진단할까요?`, "bot");
  renderChips([], [["📂 지난번 정보로 이어서 진단", resumeProfile], ["처음부터 새로 시작", () => { $("#chips").innerHTML = ""; greet(); }]]);
  $("#launcherDot").hidden = false;
}
async function resumeProfile() {
  $("#chips").innerHTML = "";
  try {
    const data = await api("/api/account/resume", { session_id: sessionId });
    applyData(data);
    const lines = data.profile.map((p) => `• ${p.label}: ${p.value}`).join("\n");
    let msg = `지난번 정보를 불러왔어요.\n${lines}`;
    if (data.questions.length) msg += `\n\n정확히 판정하려면 몇 가지만 더 여쭤볼게요.\n${data.questions.map((q) => `• ${q.question}`).join("\n")}`;
    addMsg(msg, "bot");
    renderChips(data.questions, data.questions.length ? [] : [["지금까지 정보로 판정하기", () => send("", true)]]);
  } catch (e) { addMsg(e.message, "bot"); }
}

// 저장 동의 (로그인 + 첫 정보가 생겼을 때 한 번)
function askConsent() {
  if (consentAsked || !me?.user) return;
  consentAsked = true;
  const el = addRich(`<b>☁️ 내 정보를 계정에 저장할까요?</b>
    <p class="pre consent-text">다음에 로그인하면 이어서 진단할 수 있어요.\n• 저장: 대화에서 정리한 정보 칸만 (대화 원문은 저장 안 함)\n• 보관: 90일, 언제든 '내 정보'에서 삭제 가능</p>
    <div class="consent-actions"><button class="primary small" data-consent="1">저장할게요</button><button class="ghost small" data-consent="0">저장 안 함</button></div>`);
  el.querySelectorAll("[data-consent]").forEach((b) => (b.onclick = async () => {
    const agree = b.dataset.consent === "1";
    try {
      await api("/api/account/consent", { session_id: sessionId, agree });
      me.consent = agree ? "yes" : "no";
      el.querySelector(".consent-actions").innerHTML = `<span class="consent-done">${agree ? "✅ 저장했어요. 다음에 이어서 볼 수 있어요." : "저장하지 않을게요."}</span>`;
      renderProfile();
    } catch (e) { toast(e.message); }
  }));
}

async function deleteAccountData() {
  if (!confirm("계정에 저장된 내 정보, 확인 기록, ♥ 저장 목록을 삭제할까요?\n(지금 대화는 그대로 남아요)")) return;
  try {
    const r = await fetch("/api/account/data", { method: "DELETE" });
    if (!r.ok) throw new Error("삭제하지 못했어요. 다시 시도해주세요.");
    me.consent = "no"; me.has_saved_profile = false; me.saved = [];
    renderProfile(); toast("계정에 저장된 정보를 삭제했어요");
  } catch (e) { toast(e.message); }
}

const meReady = loadMe();
renderProfile([]);
greet();
loadFeed().catch(() => ($("#viewer").innerHTML = `<div class="loading">서버와 연결하지 못했어요.</div>`));
setTimeout(() => { if (tab !== "chat") $("#launcherDot").hidden = false; }, 2500);
