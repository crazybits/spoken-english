"""音标切分、词典原音、连读/弱读规则。build 与评分服务共用。"""
import re
from pathlib import Path

PHONES = sorted("tʃ dʒ eɪ aɪ ɔɪ aʊ oʊ iː uː ɑː ɔː ɝː ɪ ɛ æ ʊ ʌ ə ɚ i u p b t d k ɡ f v θ ð s z ʃ ʒ h m n ŋ l r j w ɾ".split(),
                key=len, reverse=True)
VOWELS = set("eɪ aɪ ɔɪ aʊ oʊ iː uː ɑː ɔː ɝː ɪ ɛ æ ʊ ʌ ə ɚ i u".split())
ARPA = dict(AA="ɑː", AE="æ", AH="ʌ", AO="ɔː", AW="aʊ", AY="aɪ", B="b", CH="tʃ", D="d", DH="ð", EH="ɛ", ER="ɝː",
            EY="eɪ", F="f", G="ɡ", HH="h", IH="ɪ", IY="iː", JH="dʒ", K="k", L="l", M="m", N="n", NG="ŋ", OW="oʊ",
            OY="ɔɪ", P="p", R="r", S="s", SH="ʃ", T="t", TH="θ", UH="ʊ", UW="uː", V="v", W="w", Y="j", Z="z", ZH="ʒ")
ONSETS = set("pr br tr dr kr ɡr fr θr ʃr pl bl kl ɡl fl sl sp st sk sm sn sw tw dw kw hw spr str skr spl skw "
             "pj bj kj fj vj hj mj nj skj".split())
# 虚词的强读式(单独念时的读音)
STRONG = dict(to="tuː", you="juː", your="jʊr", are="ɑːr", do="duː", of="ʌv", a="eɪ", the="ðiː", can="kæn", have="hæv",
              was="wʌz", at="æt", us="ʌs", me="miː", we="wiː", be="biː", an="æn", does="dʌz", will="wɪl",
              should="ʃʊd", would="wʊd", could="kʊd", he="hiː", what="wʌt", that="ðæt", it="ɪt", i="aɪ",
              did="dɪd", my="maɪ", but="bʌt", so="soʊ")
STRONG.update({"or": "ɔːr", "for": "fɔːr", "from": "frʌm", "as": "æz", "you're": "jʊr", "we're": "wɪr", "he's": "hiːz", "is": "ɪz", "excuse": "ɪkˈskjuːz",
               "going": "ˈɡoʊɪŋ", "want": "wɑːnt", "in": "ɪn", "on": "ɑːn", "with": "wɪð", "i've": "aɪv"})


STRONG.update({"and": "ænd", "him": "hɪm", "her": "hɝː", "were": "wɝː", "but": "bʌt", "some": "sʌm", "than": "ðæn", "had": "hæd",
               "has": "hæz", "them": "ðɛm", "just": "dʒʌst", "am": "æm", "been": "bɪn", "she": "ʃiː", "she's": "ʃiːz"})
# 词典首选音与本句库用法不符、或写法需要统一的词
FIX = {"live": "lɪv", "close": "kloʊz", "use": "juːz", "read": "riːd", "our": "ɑːr", "used": "juːzd", "often": "ˈɔːfən", "hour": "ˈaʊɚ",
       "house": "haʊs", "record": "ˈrɛkɚd", "wifi": "ˈwaɪˌfaɪ", "email": "ˈiːmeɪl", "perfect": "ˈpɝːfɪkt", "usually": "ˈjuːʒuəli",
       "every": "ˈɛvri", "favorite": "ˈfeɪvrɪt", "medicine": "ˈmɛdɪsən", "forever": "fɚˈɛvɚ", "coffee": "ˈkɔːfi", "tv": "tiːˈviː",
       "atm": "eɪtiːˈɛm", "monday": "ˈmʌndeɪ", "tuesday": "ˈtuːzdeɪ", "friday": "ˈfraɪdeɪ", "sundays": "ˈsʌndeɪz", "online": "ɑːnˈlaɪn",
       "subject": "ˈsʌbdʒɪkt", "refund": "ˈriːfʌnd", "discount": "ˈdɪskaʊnt", "caught": "kɔːt", "bought": "bɔːt", "practice": "ˈpræktɪs",
       "nobody's": "ˈnoʊbədiz", "humid": "ˈhjuːmɪd", "reminds": "rɪˈmaɪndz", "tickets": "ˈtɪkɪts"}


def phones(ipa):
    """'ˈɡɑːɾ' -> [(音素， 'normal'|'optional'|'unreleased'), ...]"""
    out, i, opt = [], 0, False
    while i < len(ipa):
        c = ipa[i]
        if c in "ˈˌ":
            i += 1
        elif c in "()":
            opt = c == "("
            i += 1
        elif c == "'":
            out[-1] = (out[-1][0], "unreleased")
            i += 1
        else:
            p = next((p for p in PHONES if ipa.startswith(p, i)), None)
            if not p:
                raise ValueError(f"无法识别的音标 {ipa[i:]!r}(在 {ipa!r} 中)")
            out.append((p, "optional" if opt else "normal"))
            i += len(p)
    return out


def words_of(text):
    """[(显示文本， 归一化单词， 后面是否有停顿)]"""
    return [(t, re.sub(r"[^a-z']", "", t.lower()), bool(re.search(r"[,.?!]$", t))) for t in text.split()]


def load_cmu():
    d = {}
    for line in (Path(__file__).parent / "data/cmudict.dict").read_text().splitlines():
        w, *ph = line.split("#")[0].split()
        if "(" not in w:
            d[w] = ph
    return d


def citation(word, cmu):
    """单词单独念时的词典音标(带重音)。"""
    if word in FIX:
        return FIX[word]
    c = _citation(word, cmu)
    if re.search(r"(ed|es|et|it|utes?|est|'s)$", word):  # wanted, minute:词尾轻音写作 ɪ
        c = re.sub(r"ə(?=(s?t|d|z|ts)$)", "ɪ", c)
    c = re.sub(r"(?<=[dzs])ənt$", "nt", c) if word.endswith("n't") else re.sub(r"ə(?=dʒ(ɪz)?$)", "ɪ", c)
    head, sep, tail = c.rpartition("ˈ")
    return head.replace("ˈ", "") + sep + tail  # downtown 等双重音词,只留最后一个主重音


def _citation(word, cmu):
    if word in STRONG:
        return STRONG[word]
    seq = []
    for a in cmu[word]:
        base, st = a.rstrip("012"), a[-1] if a[-1].isdigit() else ""
        p = ARPA[base]
        if st == "0":
            p = {"AH": "ə", "ER": "ɚ"}.get(base, p)
        seq.append((p, st))
    for i, (p, st) in enumerate(seq):
        nxt = seq[i + 1] if i + 1 < len(seq) else ("", "")
        if (p, st) == ("iː", "0"):
            seq[i] = ("i", "0")
        elif p == "iː" and nxt[0] == "r":
            seq[i] = ("ɪ", st)
        elif p == "ɚ" and nxt[1]:  # around: /ɚaʊnd/ -> /əraʊnd/
            seq[i:i + 1] = [("ə", "0"), ("r", "")]
    if sum(1 for _, s in seq if s) < 2:
        return "".join(p for p, _ in seq)
    marks = {}
    for i, (_, s) in enumerate(seq):
        if s in ("1", "2"):
            j = i
            while j > 0 and not seq[j - 1][1] and (j == i or "".join(p for p, _ in seq[j - 1:i]) in ONSETS):
                j -= 1
            if j == 1 and not seq[0][1]:
                j = 0
            marks[j] = "ˈ" if s == "1" else "ˌ"
    return "".join(marks.get(i, "") + p for i, (p, _) in enumerate(seq))


REDUCED = {("want", "to"): "wanna", ("going", "to"): "gonna", ("got", "to"): "gotta", ("have", "to"): "hafta",
           ("kind", "of"): "kinda",
           ("used", "to"): "useta", ("has", "to"): "hasta", ("supposed", "to"): "supposta"}


def link(w1, ipa1, cit1, pause, w2, ipa2):
    """两词之间的连读现象;返回 {type, ipa, tip} 或 None。"""
    if pause:
        return None
    a, b = phones(ipa1), phones(ipa2)
    sounded = [p for p in a if p[1] != "optional"]
    last, first = sounded[-1], b[0][0]
    clean = lambda s: re.sub(r"\([^)]*\)|[ˈˌ']", "", s)
    joined = f"/{clean(ipa1)}‿{clean(ipa2)}/"
    if (w1, w2) in REDUCED and b[0][0] in "ət" and b[-1][0] != "v":
        slang = REDUCED[w1, w2]
        return dict(type="reduce", ipa=joined, tip=f"{w1} {w2} 口语里常缩成 {slang}")
    if w2 in ("you", "your") and first != "j" and last[0] in ("tʃ", "dʒ", "ʃ"):
        src = phones(cit1)[-1][0]
        return dict(type="yod", ipa=joined, tip=f"/{src}/ + /j/ 语速快时融合成 /{last[0]}/")
    if a[-1][1] == "optional" and first not in VOWELS:
        return dict(type="drop", ipa=joined, tip=f"{w1} 词尾的 /{a[-1][0]}/ 很轻，常直接省掉")
    if last[1] == "unreleased":
        return dict(type="stop", ipa=joined, tip=f"{w1} 词尾的 /{last[0]}/ 只做口型、不送气，稍顿一下接 {w2}")
    if first in VOWELS:
        if last[0] == "ɾ":
            return dict(type="flap", ipa=joined, tip=f"{w1} 词尾的 t 夹在元音间，读成轻弹的 /ɾ/(像很快的 d)")
        if last[0] in ("ɚ", "r", "ɝː"):
            return dict(type="link", ipa=joined, tip=f"{w1} 词尾的 r 直接连到 {w2}")
        if last[0] in VOWELS:
            if last[0] in ("iː", "i", "ɪ", "eɪ", "aɪ", "ɔɪ"):
                return dict(type="glide", ipa=joined, tip=f"{w1} 和 {w2} 之间带出一个轻轻的 /j/")
            if last[0] in ("uː", "u", "oʊ", "aʊ", "ʊ"):
                return dict(type="glide", ipa=joined, tip=f"{w1} 和 {w2} 之间带出一个轻轻的 /w/")
            return None
        return dict(type="link", ipa=joined, tip=f"{w1} 词尾的 /{last[0]}/ 连到 {w2} 开头的元音")
    if last[0] == first:
        return dict(type="stop", ipa=joined, tip=f"两个 /{first}/ 相遇，只发一次、稍微拖长")
    return None


def is_weak(word, ipa, cit):
    if "ˈ" in ipa or word not in STRONG:
        return False
    v = lambda s: [p.rstrip("ː") for p, _ in phones(s) if p in VOWELS]
    return v(ipa) != v(cit)
