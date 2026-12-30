// License: GPLv3 + additional terms under section 7 - see LICENSE and ADDITIONAL_TERMS.md
// 拍 ⇔ 秒（automap/nlmf.py の TempoMap と同じ決まり・秒は曲頭＝拍 0 から＝無音追加を含まない）。テンポの変わる曲（.nlmf の tempoParts）も。
// 画面で拍と秒を直す所は store.js の beatOf・timeOf・bpmAt（中はこれ）を通す＝S.D.bpm で直に割らない・掛けない。

export class TempoMap {
  /** bpm＝曲の BPM・tp＝[[拍, BPM]…]（一定の曲は無し） */
  constructor(bpm, tp) {
    this.bpm = bpm; this.b = [0]; this.t = [0]; this.v = [bpm];
    for (const [b, v] of (tp || []).map(([b, v]) => [+b, +v]).sort((x, y) => x[0] - y[0])) {
      const i = this.b.length - 1;
      this.t.push(this.t[i] + (b - this.b[i]) * 60 / this.v[i]); this.b.push(b); this.v.push(v);
    }
    this.flat = this.v.every(v => v === bpm);
  }
  _at(a, x, strict) {   // x のいる区分（strict＝区分の頭ちょうどは前の区分）
    let lo = 0, hi = a.length - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (strict ? a[m] < x : a[m] <= x) lo = m; else hi = m - 1; }
    return lo;
  }
  sec(b) { if (this.flat) return b * 60 / this.bpm; const i = this._at(this.b, b, true); return this.t[i] + (b - this.b[i]) * 60 / this.v[i]; }
  beat(t) { if (this.flat) return t * this.bpm / 60; const i = this._at(this.t, t, false); return this.b[i] + (t - this.t[i]) * this.v[i] / 60; }
  bpmAt(b) { return this.flat ? this.bpm : this.v[this._at(this.b, b, false)]; }
}
/** .nlmf の中身から */
export const tempoOf = proj => new TempoMap(proj.bpm || 120, (proj.tempoParts || []).map(p => [p.beat, p.bpm]));
