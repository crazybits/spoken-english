"use strict";
/* 判断"开始说话 / 说完了"。只看人声频段(约 200~3800 Hz)，
   门限取在噪音底与人声峰值之间，所以风扇、空调、街道声等背景噪音下也能自动停止。 */
class VAD {
  constructor(rate, { hang = 1, limit = 6, wait = 8, min = 0 } = {}) {
    Object.assign(this, { rate, hang, limit, wait, min });
    this.size = Math.round(rate * .02); this.n = 0; this.sum = 0; this.levels = []; this.raw = [];
    this.f = [biquad("highpass", 200, rate), biquad("highpass", 200, rate), biquad("lowpass", 3800, rate)];
    this.start = null; this.end = null; this.level = 0;
  }
  /* 送入一段采样;返回 null 继续，"done" 说完了,"silent" 一直没说话 */
  push(data) {
    for (let v of data) {
      for (const f of this.f) v = f(v);
      this.sum += v * v;
      if (++this.n === this.size) { this.frame(Math.sqrt(this.sum / this.n)); this.n = this.sum = 0; }
    }
    const t = this.raw.length * .02;
    if (this.start == null) return t > this.wait ? "silent" : null;
    // 比这句话应有的长度短太多，多半是噪音起伏或刚开口，多等一会儿
    const hang = this.end - this.start < this.min ? this.hang * 2.5 : this.hang;
    return t - this.end > hang || t - this.start > this.limit ? "done" : null;
  }
  frame(e) {
    this.raw.push(e);
    const k = this.raw.slice(-5), lv = k.reduce((a, b) => a + b) / k.length; // 100ms 平滑
    this.levels.push(lv); this.level = lv;
    if (this.levels.length < 10) return;
    // 每帧用目前为止的全部信息重新判断，噪音底估得越来越准
    const s = [...this.levels.slice(4)].sort((a, b) => a - b), q = p => s[Math.floor(p * (s.length - 1))];
    const floor = q(.1), peak = q(.98), thr = Math.max(.002, floor * 1.8, Math.min(Math.sqrt(floor * peak) * 1.15, peak * .5), peak * .07);
    this.start = this.end = null;
    if (peak < Math.max(.004, floor * 2.2)) return; // 起伏太小:只有噪音
    let run = 0, first = null;
    for (let i = 4; i < this.levels.length; i++) {
      if (this.levels[i] > thr) { if (++run === 1) first = i; if (run >= 5) { this.start ??= Math.max(0, first - 4) * .02; this.end = (i + 1) * .02; } }
      else run = 0;
    }
  }
  /* 裁剪范围(秒):人声前后各留一点 */
  range(pad = .45) { return [Math.max(0, this.start - pad), this.end + pad]; }
}
function biquad(type, freq, rate) {
  const w = 2 * Math.PI * freq / rate, c = Math.cos(w), al = Math.sin(w) / 1.414, hp = type === "highpass", k = hp ? 1 + c : 1 - c;
  const a0 = 1 + al, b0 = k / 2 / a0, b1 = (hp ? -k : k) / a0, a1 = -2 * c / a0, a2 = (1 - al) / a0;
  let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
  return x => { const y = b0 * x + b1 * x1 + b0 * x2 - a1 * y1 - a2 * y2; x2 = x1; x1 = x; y2 = y1; y1 = y; return y; };
}
if (typeof module !== "undefined") module.exports = { VAD };
