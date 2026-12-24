"""发音评分:wav2vec2 音素模型 + CTC 强制对齐，逐音素计算置信度(GOP)。全部在本机运行。"""
import json, os
from pathlib import Path
import numpy as np
import onnxruntime as ort
from phonetics import phones, VOWELS

ROOT = Path(__file__).parent
SR, HOP, PAD = 16000, 320, 15  # 模型每帧 20ms

# 我们的音标 -> 模型词表里可接受的写法(模型用 espeak 记音)
ACCEPT = {
    "iː": "iː i", "i": "i iː ɪ", "ɪ": "ɪ ᵻ", "eɪ": "eɪ eː e", "ɛ": "ɛ", "æ": "æ", "ɑː": "ɑː ɑ ɔ ɔː ɒ a aː",
    "ɔː": "ɔː ɔ ɑː ɑ oː ɒ", "oʊ": "oʊ əʊ oː o", "ʊ": "ʊ", "uː": "uː u ʉ", "u": "u uː ʊ", "ʌ": "ʌ ɐ ə",
    "ə": "ə ɐ ᵻ ʌ ɪ", "ɚ": "ɚ ɜː ɜ", "ɝː": "ɜː ɚ ɜ", "aɪ": "aɪ", "aʊ": "aʊ", "ɔɪ": "ɔɪ",
    "p": "p", "b": "b", "t": "t ɾ", "d": "d ɾ", "k": "k", "ɡ": "ɡ", "f": "f", "v": "v", "θ": "θ", "ð": "ð",
    "s": "s", "z": "z", "ʃ": "ʃ", "ʒ": "ʒ", "tʃ": "tʃ", "dʒ": "dʒ", "h": "h", "m": "m", "n": "n n̩", "ŋ": "ŋ",
    "l": "l əl", "r": "ɹ r", "j": "j", "w": "w ʋ", "ɾ": "ɾ t d",
}
# 元音 + r 在模型里是一个整体符号
RHOTIC = {"ɑː": "ɑːɹ", "ɔː": "ɔːɹ oːɹ", "ɛ": "ɛɹ", "ɪ": "ɪɹ iə", "ʊ": "ʊɹ ɔːɹ oːɹ", "aɪ": "aɪɚ", "ə": "ɚ ɜː"}
SHOW = {"ɹ": "r", "ɐ": "ʌ", "ᵻ": "ɪ", "ɜː": "ɝː", "ɜ": "ɝː"}

vocab = json.loads((ROOT / "model/vocab.json").read_text())
inv = {i: t for t, i in vocab.items()}
BLANK = vocab["<pad>"]
SPECIAL = [vocab[t] for t in ("<s>", "<pad>", "</s>", "<unk>")]
# 模型支持多语种，短句容易串到别的语言;只保留英语音素再归一化
ENGLISH = sorted({BLANK} | {vocab[t] for t in ("aɪ aʊ aɪɚ aɪə eɪ oʊ ɔɪ æ ɐ ə ɚ ɛ ɜː ɪ ᵻ iː i uː ʊ ʌ ɑː ɔː ɔ ɑːɹ ɔːɹ oːɹ ɛɹ ɪɹ ʊɹ iə "
                                                "oː əl n̩ p b t d k ɡ f v θ ð s z ʃ ʒ tʃ dʒ h m n ŋ l ɹ j w ɾ").split() if t in vocab})
_opts = ort.SessionOptions()
_opts.intra_op_num_threads = min(6, os.cpu_count() or 4)
_sess = None


def session():
    global _sess
    if _sess is None:
        _sess = ort.InferenceSession(os.environ.get("EN_MODEL", str(ROOT / "model/model_int8.onnx")), _opts, providers=["CPUExecutionProvider"])
    return _sess


def posteriors(pcm):
    x = pcm.astype(np.float32)
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    x = np.pad(x, PAD * HOP)  # 前后补静音，首尾的音更稳
    s = session()
    logits = s.run(None, {s.get_inputs()[0].name: x[None]})[0][0].astype(np.float64)
    mask = np.full(logits.shape[1], -np.inf)
    mask[ENGLISH] = 0
    logits += mask
    p = np.exp(logits - logits.max(-1, keepdims=True))
    return p / p.sum(-1, keepdims=True)


def trim(x):
    """裁掉首尾静音(各留 0.2 秒),避免静音长短影响归一化和得分。"""
    n = len(x) // HOP
    e = np.sqrt((x[:n * HOP].reshape(n, HOP) ** 2).mean(1))
    on = np.flatnonzero(e > max(0.06 * np.percentile(e, 98), 2 * np.percentile(e, 5), 1e-4))
    if not len(on):
        return x
    return x[max(0, on[0] - 10) * HOP:(on[-1] + 11) * HOP]


def ids(names):
    return [vocab[n] for n in names.split() if n in vocab]


def units(ipa_phones):
    """音素序列 -> [(显示音标， 可接受 id 列表)];元音+r 合并成一个单元。"""
    out, i = [], 0
    while i < len(ipa_phones):
        p = ipa_phones[i]
        nxt = ipa_phones[i + 1] if i + 1 < len(ipa_phones) else None
        after = ipa_phones[i + 2] if i + 2 < len(ipa_phones) else None
        if nxt == "r" and p in RHOTIC and after not in VOWELS:
            out.append((p + "r", ids(RHOTIC[p])))
            i += 2
        elif p in ("ə",) and nxt == "l" and i > 0:
            out.append(("əl", ids("əl l")))
            i += 2
        else:
            out.append((p, ids(ACCEPT[p])))
            i += 1
    return out


def variants(word):
    """一个词的合理读法:连读式(省/不省弱音)与词典式，取最贴近用户实际发音的那个。"""
    con, cit = phones(word["ipa"]), [p for p, _ in phones(word["cit"])]
    full = [p for p, _ in con]
    cands = [full, [p for p, k in con if k != "optional"], [p for p, k in con if k == "normal"], cit]
    if cit[-1] in ("t", "d") and len(cit) > 2:
        cands.append(cit[:-1])
    out = []
    for c in cands:
        if c and c not in out:
            out.append(c)
    return [units(c) for c in out]


def viterbi(P, seq):
    """CTC 强制对齐。返回 (总对数概率， 每个音素占用的帧列表)。"""
    T, L = len(P), len(seq)
    em = np.empty((T, 2 * L + 1))
    em[:, 0::2] = P[:, [BLANK]]
    for j, (_, acc) in enumerate(seq):
        em[:, 2 * j + 1] = P[:, acc].sum(1)
    em = np.log(em + 1e-6)
    S = 2 * L + 1
    d = np.full(S, -np.inf)
    d[:2] = em[0, :2]
    bp = np.zeros((T, S), np.int8)
    # 相邻两个音素若共享符号，中间必须隔一个空白帧
    skip = np.zeros(S, bool)
    for j in range(1, L):
        skip[2 * j + 1] = not set(seq[j][1]) & set(seq[j - 1][1])
    for t in range(1, T):
        c0 = d
        c1 = np.concatenate(([-np.inf], d[:-1]))
        c2 = np.where(skip, np.concatenate(([-np.inf] * 2, d[:-2])), -np.inf)
        c = np.stack((c0, c1, c2))
        bp[t] = c.argmax(0)
        d = c.max(0) + em[t]
    s = S - 1 if d[S - 1] >= d[S - 2] else S - 2
    total, frames = d[s], [[] for _ in seq]
    for t in range(T - 1, -1, -1):
        if s % 2:
            frames[s // 2].append(t)
        s -= bp[t, s]
    return total, [f[::-1] for f in frames]


def locate(P, words):
    """在整段录音里找出与目标句子最贴合的一段，返回 (起始帧， 结束帧)。
    与 viterbi 相同，但首尾允许有任意无关内容(旁人说话、电视声):无关帧按该帧最可能的音计 0 分，目标帧按差距扣分。"""
    seq = [u for w in words for u in variants(w)[0]]
    S = 2 * len(seq) - 1  # 音素与其间的空白交替，首尾都是音素
    em = np.empty((len(P), S))
    em[:, 1::2] = P[:, [BLANK]]
    for j, (_, acc) in enumerate(seq):
        em[:, 2 * j] = P[:, acc].sum(1)
    em = np.log(em + 1e-6) - np.log(P.max(1, keepdims=True) + 1e-6)
    skip = np.zeros(S, bool)
    for j in range(1, len(seq)):
        skip[2 * j] = not set(seq[j][1]) & set(seq[j - 1][1])
    d, st = np.full(S, -np.inf), np.zeros(S, int)
    best, span, cols = -np.inf, (0, len(P) - 1), np.arange(S)
    for t in range(len(P)):
        c = np.stack((d, np.concatenate(([0.0], d[:-1])), np.where(skip, np.concatenate(([-np.inf] * 2, d))[:S], -np.inf)))
        b = np.stack((st, np.concatenate(([t], st[:-1])), np.concatenate(([0, 0], st))[:S]))
        k = c.argmax(0)
        d, st = c[k, cols] + em[t], b[k, cols]
        if d[-1] > best:
            best, span = d[-1], (int(st[-1]), t)
    return span


def focus(x, P, words, pad=0.3):
    """只留读目标句子的那一段(前后各留 pad 秒)。多余部分很短时原样返回。"""
    a, b = locate(P, words)
    a, b = (a - PAD) * HOP - int(pad * SR), (b + 1 - PAD) * HOP + int(pad * SR)
    a, b = max(0, a), min(len(x), b)
    return x[a:b] if len(x) - (b - a) > 0.2 * SR and b - a > 0.3 * SR else x


def align(P, words):
    vs = [variants(w) for w in words]
    pick = [0] * len(words)
    flat = lambda pk: [u for v, k in zip(vs, pk) for u in v[k]]
    best, frames = viterbi(P, flat(pick))
    for _ in range(2):
        changed = False
        for i, v in enumerate(vs):
            for k in range(len(v)):
                if k == pick[i]:
                    continue
                trial = pick[:i] + [k] + pick[i + 1:]
                tot, fr = viterbi(P, flat(trial))
                if tot > best + 1e-9:
                    best, frames, pick, changed = tot, fr, trial, True
        if not changed:
            break
    out, n = [], 0
    for v, k in zip(vs, pick):
        out.append([(u, frames[n + j]) for j, u in enumerate(v[k])])
        n += len(v[k])
    return out


def curve(p):
    """后验概率 -> 0~100 分。"""
    return float(np.interp(np.log10(max(p, 1e-6)), [-4, -2.5, -1.5, -0.7, -0.3, -0.05], [0, 15, 45, 75, 92, 100]))


def judge(P, item):
    """对一次模型输出逐词逐音打分。"""
    words, spans = [], []
    ref = reference(item["id"])
    for i, (w, ph) in enumerate(zip(item["words"], align(P, item["words"]))):
        plist = []
        for (name, acc), fr in ph:
            a, b = max(0, fr[0] - 1), min(len(P), fr[-1] + 2)
            base = min(1.0, max(0.05, ref.get(f"{i}:{name}", 1.0)))
            sc = curve(min(1.0, P[a:b, acc].sum(1).max() / base))
            # 同一时刻若另一个音明显更像,说明读成了别的音,封顶扣分
            t = a + int(P[a:b, acc].sum(1).argmax())
            rival = P[t].copy()
            rival[acc + SPECIAL] = 0
            if base >= 0.5 and rival.max() > 1.5 * P[t, acc].sum() and rival.max() > 0.4:
                sc = min(sc, 50.0)
            heard = None
            if sc < 60:
                # 该位置模型实际听到的音
                q = P[a:b].copy()
                q[:, SPECIAL] = 0
                t, k = np.unravel_index(q.argmax(), q.shape)
                heard = SHOW.get(inv[k], inv[k]) if q[t, k] > 0.35 and k not in acc else ""
            plist.append(dict(p=name, s=round(sc), heard=heard))
        ss = [x["s"] for x in plist]
        k = 0.2 if w["weak"] else 0.45  # 弱读词本来就含糊,放宽一些
        s = (1 - k) * float(np.mean(ss)) + k * min(ss)  # 一个音错了，整个词就该明显扣分
        f0, f1 = ph[0][1][0], ph[-1][1][-1]
        spans.append((f0, f1))
        words.append(dict(t=w["t"], s=round(s), phones=plist))
    return words, spans


def score(pcm, item, ref_dur=None):
    if len(pcm) < SR * 0.3 or np.sqrt((pcm ** 2).mean()) < 1e-4 or np.abs(pcm).max() < 0.005:
        return dict(ok=False, error="没有听到声音，请检查麦克风后重录。")
    x = trim(pcm)
    P = posteriors(x)
    speech = 1 - P[:, SPECIAL].sum(1)
    if speech.max() < 0.3:
        return dict(ok=False, error="没有识别到说话声，请靠近麦克风再读一遍。")
    # 背景里的人声不参与评分
    y = focus(x, P, item["words"])
    if len(y) < len(x):
        x, P = y, posteriors(y)
    # 同一段录音取三个微小偏移(几毫秒)分别评分,逐词取中位数,消除帧边界造成的抖动
    runs = [judge(P, item)] + [judge(posteriors(x[k:]), item) for k in (107, 213)]
    words = [sorted(c, key=lambda w: w["s"])[1] for c in zip(*(r[0] for r in runs))]
    spans = runs[0][1]
    n = np.array([len(w["phones"]) for w in words])
    ws = np.array([w["s"] for w in words])
    acc = 0.75 * float((ws * n).sum() / n.sum()) + 0.25 * float(ws.min())
    comp = 100 * float(np.mean([w["s"] >= 40 for w in words]))
    # 流利度:与示范时长之比 + 词间停顿
    dur = (spans[-1][1] - spans[0][0] + 1) * HOP / SR
    ratio = dur / ref_dur if ref_dur else 1.0
    flu = float(np.interp(ratio, [0.35, 0.6, 1.35, 2.0, 3.0], [50, 100, 100, 70, 30]))
    pauses = [i for i in range(len(spans) - 1) if (spans[i + 1][0] - spans[i][1]) * HOP / SR > 0.45]
    flu = max(0.0, flu - 10 * len(pauses))
    # 发音没对上时，流利度不应拉高总分
    total = 0.7 * acc + 0.15 * comp + 0.15 * min(flu, acc + 15)
    # 实际读出的音远多于这句话应有的:读了别的内容
    spoken = len(heard_text(P).split())
    fit = min(1.0, (1.35 * n.sum() + 1) / max(1, spoken))
    total *= fit ** 1.5
    return dict(ok=True, total=round(total), extra=bool(fit < 0.9), accuracy=round(acc), completeness=round(comp), fluency=round(flu),
                ratio=round(ratio, 2), pauses=pauses, words=words)


_calib, _calib_stamp = {}, None


def reference(item_id):
    """示范音频在每个音上的置信度 {"词序号:音标": p}。连示范都拿不到高置信度的位置,不按绝对值苛责。"""
    global _calib, _calib_stamp
    f = ROOT / "data/calibration.json"
    m = f.stat().st_mtime_ns if f.exists() else None
    if m != _calib_stamp:
        _calib, _calib_stamp = json.loads(f.read_text()) if m else {}, m
    return _calib.get(str(item_id), {})


def raw_confidence(pcm, item):
    """校准用:返回一段示范音频在每个音上的原始置信度。"""
    P, out = posteriors(trim(pcm)), {}
    for i, ph in enumerate(align(P, item["words"])):
        for (name, acc), fr in ph:
            v = float(P[max(0, fr[0] - 1):fr[-1] + 2, acc].sum(1).max())
            out[f"{i}:{name}"] = max(v, out.get(f"{i}:{name}", 0))
    return out


def heard_text(P):
    """贪心解码，调试用。"""
    k, out, prev = P.argmax(1), [], None
    for i in k:
        if i != prev and i not in SPECIAL:
            out.append(inv[i])
        prev = i
    return " ".join(out)
