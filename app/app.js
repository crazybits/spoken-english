"use strict";
const $ = id => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const store = JSON.parse(localStorage.getItem("kaikou200") || "{}");
store.best ||= {}; store.at ||= 1; store.voice ||= "f"; store.auto ??= true;
const save = () => localStorage.setItem("kaikou200", JSON.stringify(store));
const KIND = { link: "join", glide: "join", flap: "join", yod: "fuse", reduce: "fuse", stop: "stop", drop: "stop" };
const grade = s => s >= 80 ? "good" : s >= 60 ? "mid" : "bad";

let items = [], cur, audio = new Audio(), mineURL = null, raf = 0, stopAt = null, token = 0;
let rec = null; // 进行中的录音

/* ---------- 音标显示 ---------- */
function ipaNodes(ipa) {
  const out = [];
  for (const part of ipa.replace(/'/g, "\u031A").split(/(\([^)]*\))/)) if (part) out.push(el("span", part[0] === "(" ? "drop" : "", part));
  return out;
}

/* ---------- 渲染一句一页 ---------- */
function show(id, userMove = true) {
  id = Math.min(items.length, Math.max(1, id));
  cancelRec(); stopAudio(); token++;
  cur = items[id - 1]; store.at = id; save();
  if (mineURL) URL.revokeObjectURL(mineURL);
  mineURL = null; $("mine").disabled = true; $("result").hidden = true; status("");
  $("group").textContent = cur.group; $("pos").value = id; $("count").textContent = items.length;
  $("prev").disabled = id === 1; $("next").disabled = id === items.length;
  $("zh").textContent = cur.zh;
  drawWords(); drawTips(); progress();
  audio.src = src(); audio.load();
  if (store.auto && userMove) follow();
}
const src = () => `audio/${String(cur.id).padStart(3, "0")}-${store.voice}.mp3`;

function drawWords(scored) {
  const box = $("sentence"); box.replaceChildren();
  cur.words.forEach((w, i) => {
    const r = scored && scored[i];
    const b = el("button", "w" + (w.stress ? " stress" : "") + (w.weak ? " weak" : "") + (r ? " " + grade(r.s) : ""));
    b.title = "点击只听这个词" + (r ? `\n本次 ${r.s} 分，单念 /${w.cit}/` : "");
    b.append(el("span", "t", w.t));
    // 正确音标始终保留，评分后的逐音结果放在它下面，方便对照着再读
    const ipa = el("span", "ipa"), sub = el("span", r ? "got" : "cit", r ? null : `单念 /${w.cit}/`);
    ipa.append(...ipaNodes(w.ipa));
    if (r) r.phones.forEach(p => sub.append(el("span", "ph " + grade(p.s), p.p)));
    b.append(ipa, sub);
    b.onclick = () => playWord(i);
    box.append(b);
  });
  requestAnimationFrame(drawArcs);
}

function drawArcs() {
  const box = $("sentence"), o = box.getBoundingClientRect(), NS = "http://www.w3.org/2000/svg";
  box.querySelector("svg")?.remove();
  const svg = document.createElementNS(NS, "svg"); svg.setAttribute("aria-hidden", "true");
  const ts = [...box.querySelectorAll(".t")].map(t => t.getBoundingClientRect());
  for (const l of cur.links) {
    const a = ts[l.at], b = ts[l.at + 1], k = KIND[l.type];
    if (!a || !b) continue;
    const inset = r => Math.min(16, r.width * .3), y = a.bottom - o.top - 17, sameLine = Math.abs(a.top - b.top) < 5;
    const x1 = a.right - o.left - inset(a), x2 = b.left - o.left + inset(b), y2 = b.bottom - o.top - 17;
    const ds = sameLine ? [`M${x1} ${y}Q${(x1 + x2) / 2} ${y + 17} ${x2} ${y}`]
      : [`M${x1} ${y}q10 11 26 11`, `M${x2} ${y2}q-10 11 -26 11`]; // 换行时画两个半弧
    for (const d of ds) {
      const p = document.createElementNS(NS, "path");
      p.setAttribute("d", d); p.setAttribute("fill", "none"); p.setAttribute("stroke-width", "2.5"); p.setAttribute("stroke-linecap", "round");
      p.style.stroke = `var(--${k})`; if (k === "stop") p.setAttribute("stroke-dasharray", "2 5");
      svg.append(p);
    }
  }
  box.append(svg);
}

function drawTips() {
  const ul = $("tips"); ul.replaceChildren();
  const add = (a, b, c, k) => { const li = el("li"); li.append(el("span", "a", a), el("span", "b " + (k || ""), b), el("span", "c", c)); ul.append(li); };
  const bare = t => t.replace(/[,.?!]$/, "");
  for (const l of cur.links) add(`${bare(cur.words[l.at].t)} ${bare(cur.words[l.at + 1].t)}`, l.ipa, l.tip, KIND[l.type]);
  const seen = new Set();
  for (const w of cur.words) if (w.weak && !seen.has(w.w)) { seen.add(w.w); add(bare(w.t), `/${w.ipa.replace(/'/g, "")}/`, `弱读，单念时是 /${w.cit}/`); }
  const st = cur.words.filter(w => w.stress).map(w => bare(w.t));
  if (st.length) add("重音", "", `落在 ${st.join("、")}，读得更响、更长`);
}

function progress() {
  const n = Object.keys(store.best).length;
  $("bar").firstElementChild.style.width = 100 * n / items.length + "%";
  $("bar").setAttribute("aria-valuenow", n); $("bar").setAttribute("aria-valuemax", items.length);
  $("bar").title = `已练 ${n} 句`;
}
const status = t => { $("status").textContent = t; };

/* ---------- 播放 ---------- */
// iPhone:播放时走扬声器且不受静音键影响，录音时再切换
const session = type => { try { if (navigator.audioSession) navigator.audioSession.type = type; } catch {} };
function stopAudio() { audio.pause(); cancelAnimationFrame(raf); stopAt = null; document.querySelectorAll(".w.now").forEach(e => e.classList.remove("now")); }
function play({ rate = 1, from = 0, to = null, url = src(), mark = true } = {}) {
  cancelRec(); stopAudio(); session("playback");
  const full = new URL(url, location).href;
  if (audio.src !== full) audio.src = full;
  audio.playbackRate = rate; audio.preservesPitch = true; stopAt = to;
  const seek = () => { audio.currentTime = from; };
  if (audio.readyState) seek(); else audio.addEventListener("loadedmetadata", seek, { once: true });
  const marks = mark ? cur.marks[store.voice] : null, ws = document.querySelectorAll(".w");
  const tick = () => {
    if (stopAt != null && audio.currentTime >= stopAt) return stopAudio();
    marks?.forEach((m, i) => ws[i]?.classList.toggle("now", audio.currentTime >= m[0] && audio.currentTime < m[1]));
    raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);
  return audio.play().catch(e => { if (e.name !== "AbortError") { stopAudio(); status("点一下“听示范”开始播放。"); throw e; } });
}
function playWord(i) {
  const m = cur.marks[store.voice]?.[i];
  m ? play({ rate: .85, from: Math.max(0, m[0] - .04), to: m[1] + .05 }) : play();
}
audio.addEventListener("ended", stopAudio);

/* ---------- 录音 ---------- */
const WORKLET = URL.createObjectURL(new Blob([`registerProcessor("tap",class extends AudioWorkletProcessor{process(i){const c=i[0][0];if(c)this.port.postMessage(c.slice());return true}})`], { type: "text/javascript" }));

async function startRec() {
  stopAudio(); cancelRec();
  const m = cur.marks[store.voice], len = m ? m.at(-1)[1] - m[0][0] : 0; // 示范时长
  const r = rec = { chunks: [], live: true, limit: 2 + 1.8 * (m?.at(-1)[1] ?? 3), min: .5 * len };
  $("rec").classList.add("on"); $("recText").textContent = "准备中…";
  if (!navigator.mediaDevices) { cancelRec(); return status("这个地址不能录音，请用 https:// 开头的手机地址打开"); }
  session("play-and-record");
  try {
    r.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true } });
    if (!r.live) return release(r);
    r.ctx = new AudioContext();
    await Promise.race([r.ctx.resume(), new Promise(ok => setTimeout(ok, 1500))]);
    if (!r.live) return release(r);
    if (r.ctx.state !== "running") { cancelRec(); return status("点一下“开始录音”继续"); } // 手机要求先触摸
    await r.ctx.audioWorklet.addModule(WORKLET);
    if (!r.live) return release(r);
  } catch (e) {
    if (rec !== r) return release(r); // 已经翻页或重新录音
    cancelRec();
    status(e.name === "NotAllowedError" ? "麦克风被拒绝。请在浏览器的网站设置里允许麦克风；仍不行就到系统设置的“隐私与安全性 → 麦克风”中允许浏览器。" : e.name === "NotFoundError" ? "没有找到麦克风。" : "无法录音:" + e.message);
    return;
  }
  const node = new AudioWorkletNode(r.ctx, "tap"); r.ctx.createMediaStreamSource(r.stream).connect(node);
  $("recText").textContent = "正在听…"; status("请读出这句话，读完会自动停止并评分");
  r.vad = new VAD(r.ctx.sampleRate, { hang: 1, limit: r.limit, min: r.min });
  const g = $("level").getContext("2d");
  node.port.onmessage = ({ data }) => {
    if (!r.live) return;
    r.chunks.push(data);
    const state = r.vad.push(data), lv = r.vad.level;
    const c = $("level"); g.clearRect(0, 0, c.width, c.height); g.fillStyle = getComputedStyle(document.body).getPropertyValue("--acc"); const wd = Math.min(1, lv * 7) * c.width; g.fillRect((c.width - wd) / 2, 0, wd, c.height);
    if (state) finishRec();
  };
}
function release(r) { r.live = false; r.stream?.getTracks().forEach(t => t.stop()); if (r.ctx && r.ctx.state !== "closed") r.ctx.close(); }
function cancelRec() {
  if (rec) { release(rec); rec = null; status(""); }
  $("rec").classList.remove("on"); $("recText").textContent = "开始录音";
  const c = $("level"); c.getContext("2d").clearRect(0, 0, c.width, c.height);
}
async function finishRec() {
  const r = rec; if (!r) return;
  if (!r.ctx || !r.chunks.length) return cancelRec();
  const rate = r.ctx.sampleRate; cancelRec();
  if (r.vad.start == null) return status("没有听到说话声，请靠近麦克风再读一遍");
  const n = r.chunks.reduce((a, c) => a + c.length, 0), my = ++token, item = cur;
  const off = new OfflineAudioContext(1, Math.ceil(n / rate * 16000), 16000), buf = off.createBuffer(1, n, rate);
  let p = 0; for (const c of r.chunks) { buf.copyToChannel(c, 0, p); p += c.length; }
  const s = off.createBufferSource(); s.buffer = buf; s.connect(off.destination); s.start();
  // 只留人声部分，前后的背景噪音不参与评分
  const [from, to] = r.vad.range(), pcm = (await off.startRendering()).getChannelData(0).slice(Math.round(from * 16000), Math.round(to * 16000));
  if (my !== token) return;
  if (mineURL) URL.revokeObjectURL(mineURL);
  mineURL = URL.createObjectURL(wav(pcm)); $("mine").disabled = false;
  status("正在评分…");
  let res;
  try { res = await (await fetch(`/api/score?id=${item.id}&voice=${store.voice}`, { method: "POST", body: pcm })).json(); }
  catch { res = { ok: false, error: "连不上评分服务，请重新打开 start.command。" }; }
  if (my !== token) return;
  if (!res.ok) { $("result").hidden = true; drawWords(); return status(res.error); }
  status(small.matches ? `${res.total} 分，向下滑看建议` : ""); showResult(res);
}
function wav(f) {
  const b = new DataView(new ArrayBuffer(44 + f.length * 2)), str = (o, s) => [...s].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); b.setUint32(4, 36 + f.length * 2, true); str(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
  b.setUint32(24, 16000, true); b.setUint32(28, 32000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); str(36, "data"); b.setUint32(40, f.length * 2, true);
  f.forEach((v, i) => b.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 32767, true));
  return new Blob([b], { type: "audio/wav" });
}

/* ---------- 评分结果 ---------- */
const HOWTO = {
  "θ": "舌尖轻放上下齿之间，只吹气", "ð": "舌尖放上下齿之间，同时声带振动", "v": "上齿轻碰下唇并振动声带，别读成 w", "w": "双唇收圆再放开，别用牙碰嘴唇",
  "r": "舌头向后卷、不碰上颚", "l": "舌尖顶住上齿龈，词尾也要顶到位", "n": "舌尖顶住上齿龈，气流从鼻子出", "ŋ": "舌根抬起，像“昂”的尾音", "z": "和 s 同口型，但声带要振动",
  "æ": "嘴张大、嘴角向两边拉", "ɛ": "嘴半开，比 æ 小", "ɪ": "短促放松，不是短版的“衣”", "iː": "嘴角拉开，拖长", "ʊ": "短促放松，嘴唇略圆", "uː": "嘴唇收圆，拖长",
  "ʌ": "嘴自然微张，短促", "ə": "最放松、最轻的音，一带而过", "ɝː": "卷舌并拖长", "ɚ": "轻轻卷舌", "ɑː": "嘴张大，拖长", "ɔː": "嘴唇略圆，拖长", "oʊ": "从 o 滑到 ʊ，嘴唇逐渐收圆",
  "eɪ": "从 e 滑到 ɪ，要滑到位", "aɪ": "从 a 滑到 ɪ，要滑到位", "aʊ": "从 a 滑到 ʊ，嘴唇收圆", "ʃ": "嘴唇略突出，像“嘘”", "tʃ": "像“吃”但不卷舌，嘴唇突出", "dʒ": "tʃ 的浊音，声带振动",
  "h": "轻轻哈气", "ɾ": "舌尖快速弹一下上齿龈", "əl": "舌尖顶住上齿龈收尾", "s": "舌尖靠近齿龈，只送气", "f": "上齿轻碰下唇吹气", "m": "双唇闭紧，气流从鼻子出",
};
function showResult(r) {
  drawWords(r.words);
  const prev = store.best[cur.id]; store.best[cur.id] = Math.max(prev || 0, r.total); save(); progress();
  $("total").textContent = r.total; $("total").className = grade(r.total);
  $("verdict").textContent = r.total >= 90 ? "很地道" : r.total >= 80 ? "不错" : r.total >= 60 ? "再练练" : "多听几遍再读";
  $("subs").replaceChildren(...[["发音", r.accuracy], ["完整", r.completeness], ["流利", r.fluency]].map(([k, v]) => { const d = el("div"); d.append(el("dt", "", k), el("dd", grade(v), v)); return d; }));
  const adv = [], bare = t => t.replace(/[,.?!]$/, "");
  const lost = r.words.filter(w => w.s < 40).map(w => bare(w.t));
  if (r.extra) adv.push("读出的内容比这句话多，请只读屏幕上的句子");
  if (lost.length) adv.push(`没听清或漏读：${lost.join("、")}`);
  const low = r.words.flatMap(w => w.s < 40 ? [] : w.phones.filter(p => p.s < 60).map(p => ({ ...p, w: bare(w.t) }))).sort((a, b) => a.s - b.s).slice(0, 3);
  for (const p of low) {
    const how = HOWTO[p.p] || HOWTO[p.p.replace(/r$/, "")];
    adv.push(`${p.w} 的 /${p.p}/ ${p.heard ? `听起来像 /${p.heard}/` : "不够清楚"}${how ? `。${how}` : ""}`);
  }
  if (r.pauses.length) adv.push(`${r.pauses.slice(0, 2).map(i => `${bare(r.words[i].t)} 和 ${bare(r.words[i + 1].t)}`).join("、")} 之间停顿较长，试着连起来`);
  else if (r.ratio > 1.5) adv.push(`用时是示范的 ${r.ratio} 倍，弱读词再轻快一些`);
  if (prev != null) adv.push(r.total > prev ? `比之前最好的 ${prev} 分又进步了` : `这句的最好成绩是 ${prev} 分`);
  $("advice").replaceChildren(...adv.map(t => el("li", "", t)));
  $("result").hidden = false;
}

/* ---------- 自动跟读:示范 → 录音 ---------- */
async function follow() {
  const my = token;
  try { await play(); } catch { return; }
  audio.addEventListener("ended", () => { if (my === token && store.auto && !rec) startRec(); }, { once: true });
}

/* ---------- 目录 ---------- */
function drawList() {
  const f = $("filter").value, body = $("listBody"); body.replaceChildren(); let g = "";
  for (const i of items) {
    const b = store.best[i.id];
    if ((f === "todo" && b != null) || (f === "low" && !(b < 80))) continue;
    if (i.group !== g) { g = i.group; body.append(el("h3", "", g)); }
    const r = el("button", "row"); r.append(el("span", "n", i.id), el("span", "", i.en), el("span", "s " + (b != null ? grade(b) : ""), b ?? ""));
    r.setAttribute("aria-current", i.id === cur.id);
    r.onclick = () => { $("list").close(); show(i.id); }; body.append(r);
  }
  $("jump").replaceChildren(new Option("跳到场景", ""), ...[...body.querySelectorAll("h3")].map(h => new Option(h.textContent)));
  if (!body.children.length) body.append(el("p", "", "没有符合条件的句子"));
}
$("openList").onclick = () => { drawList(); $("list").showModal(); $("listBody").querySelector('[aria-current="true"]')?.scrollIntoView({ block: "center" }); };
$("closeList").onclick = () => $("list").close();
$("list").onclick = e => { if (e.target === $("list")) $("list").close(); };
$("filter").onchange = drawList;
$("jump").onchange = e => { [...$("listBody").querySelectorAll("h3")].find(h => h.textContent === e.target.value)?.scrollIntoView(); e.target.value = ""; };

/* ---------- 事件 ---------- */
$("goto").onsubmit = e => {
  e.preventDefault();
  const n = parseInt($("pos").value, 10);
  $("pos").blur();
  if (n >= 1 && n <= items.length) show(n); else status(`请输入 1 到 ${items.length} 之间的编号`);
};
$("pos").onfocus = e => e.target.select();
$("pos").onblur = () => { $("pos").value = cur.id; }; // 没按回车就恢复原编号
$("pos").onkeydown = e => { if (e.key === "Escape") e.target.blur(); };
const toggleRec = () => rec ? finishRec() : startRec();
$("play").onclick = () => { store.auto ? (token++, follow()) : play().catch(() => {}); };
$("slow").onclick = () => play({ rate: .65 }).catch(() => {});
$("rec").onclick = toggleRec;
$("mine").onclick = () => mineURL && play({ url: mineURL, mark: false }).catch(() => {});
$("prev").onclick = () => show(cur.id - 1); $("next").onclick = () => show(cur.id + 1);
$("voice").onchange = e => { store.voice = e.target.value; save(); play().catch(() => {}); };
$("auto").onchange = e => { store.auto = e.target.checked; save(); if (store.auto) { token++; follow(); } };
addEventListener("keydown", e => {
  if ($("list").open || $("phoneBox").open || e.metaKey || e.ctrlKey || e.altKey || e.repeat || e.target.tagName === "SELECT" || e.target === $("pos")) return;
  const act = { " ": () => $("play").click(), s: () => $("slow").click(), r: toggleRec, p: () => $("mine").click(), g: () => $("pos").focus(), ArrowLeft: () => $("prev").click(), ArrowRight: () => $("next").click() }[e.key.length === 1 ? e.key.toLowerCase() : e.key];
  if (act) { e.preventDefault(); act(); }
});
/* ---------- 手机 ---------- */
// 窄屏时把翻页按钮并入底部操作区，单手就能按到
const small = matchMedia("(max-width:640px)"), touch = matchMedia("(pointer:coarse)"); // touch 包括 iPad
const place = () => { if (small.matches) $("rec").before($("prev")), $("rec").after($("next")); else document.querySelector("footer").prepend($("prev")), document.querySelector("footer").append($("next")); };
small.onchange = place; place();
let wake = null;
const keepAwake = async () => { if (touch.matches && !document.hidden && (!wake || wake.released)) try { wake = await navigator.wakeLock?.request("screen"); } catch {} }; // 练习时不自动锁屏
addEventListener("click", keepAwake);
document.addEventListener("visibilitychange", () => { if (!document.hidden) keepAwake(); else if (touch.matches) { cancelRec(); stopAudio(); } });
if (["localhost", "127.0.0.1"].includes(location.hostname)) fetch("/api/phone").then(r => r.ok ? r.json() : {}).then(p => {
  if (!p.url) return;
  $("phone").hidden = false; $("phoneUrl").textContent = p.url;
  $("qr").replaceChildren(new DOMParser().parseFromString(p.svg, "image/svg+xml").documentElement);
  $("phone").onclick = () => { cancelRec(); stopAudio(); $("phoneBox").showModal(); }; $("phoneClose").onclick = () => $("phoneBox").close();
}).catch(() => {});

new ResizeObserver(() => cur && drawArcs()).observe($("sentence"));

fetch("data.json").then(r => r.json()).then(d => { items = d; $("voice").value = store.voice; $("auto").checked = !!store.auto; show(store.at, false); });
