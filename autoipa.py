"""没有手写音标的句子,按词典 + 美式连读规则自动生成连读音标。"""
import re
from phonetics import VOWELS, citation, phones, words_of

WEAK = {"to": "tə", "the": "ðə", "a": "ə", "an": "ən", "of": "əv", "for": "fɚ", "and": "ən(d)", "at": "ət", "from": "frəm",
        "as": "əz", "or": "ɚ", "but": "bət", "than": "ðən", "are": "ər", "was": "wəz", "were": "wɚ", "am": "əm", "be": "bi",
        "been": "bɪn", "do": "də", "does": "dəz", "have": "həv", "has": "həz", "had": "həd", "can": "kən", "could": "kʊd",
        "would": "wʊd", "should": "ʃʊd", "will": "wəl", "you": "jə", "your": "jɚ", "you're": "jɚ", "we're": "wɚ", "me": "mi",
        "we": "wi", "he": "hi", "she": "ʃi", "him": "ɪm", "her": "hɚ", "them": "ðəm", "us": "əs", "he's": "hiz", "she's": "ʃiz",
        "some": "səm", "just": "dʒəst"}
# 句尾和停顿前必须用强读的词
STRONG_END = set("to of for at from as are was were am be do does have has had can could would should will you your some".split())
# 默认不重读
UNSTRESSED = set(WEAK) | set("""i it it's is i'm i'll i've i'd you'll you've you'd he'll we'll we've she'll they they're they'll my his our their its
    in on by with if that this that's there there's let's what what's who who's how how's where where's when did isn't may might must about into
    so because then these until while there'll anyone something someone""".split())
CONTENT_END = set("this that there here in on about so it's what who how where when something someone anyone these did is".split())
NO_REDUCE = set("the a an my your his her our their this that it work bed school".split())
PRON = set("i you we they he she it".split())


def flap(ipa):
    """词内:元音(或元音+r)后的 t、元音后的 d,在非重读元音前变闪音。"""
    v = "|".join(sorted(VOWELS, key=len, reverse=True))
    ipa = re.sub(rf"((?:{v})r?)t(?=ə|ɚ|ɪ|i(?!ː)|oʊ)(?!ən)", r"\1ɾ", ipa)
    return re.sub(rf"((?:{v}))d(?=ə|ɚ|ɪ|i(?!ː))(?!ən)", r"\1ɾ", ipa)


def generate(text, cmu):
    """text 里可用 *word 强制重读、-word 强制弱读。返回 (干净文本, 音标列表, 示范拼写或 None)。"""
    marks = [re.match(r"[*-]?", t)[0] for t in text.split()]
    text = " ".join(t.lstrip("*-") for t in text.split())
    ws = words_of(text)
    n, w = len(ws), [x[1] for x in ws]
    end = lambda i: i == n - 1 or ws[i][2]
    out, say = [], [x[0] for x in ws]
    starts = lambda i: None if end(i) else phones(citation(w[i + 1], cmu))[0][0]
    for i, x in enumerate(w):
        stressed = marks[i] == "*" or (marks[i] != "-" and (x not in UNSTRESSED or (n > 1 and end(i) and x in CONTENT_END and n < 4)))
        c = citation(x, cmu)
        nx1 = w[i + 1] if i + 1 < n else ""
        # have/do 作实义动词时要重读:have a cold / do the dishes(区别于 have you / do you)
        if marks[i] != "-" and ((x in ("have", "has", "had") and nx1 not in PRON | {"been", "told"})
                                or (x == "do" and not (nx1 in PRON - {"it"}))):
            stressed = True
        if stressed:
            p = c.replace("ˌ", "")
            p = p if "ˈ" in p else "ˈ" + p
        elif x in WEAK and not (end(i) and x in STRONG_END):
            p = WEAK[x]
        else:
            p = re.sub("[ˈˌ]", "", c)
        out.append(flap(p))
    vowel_next = lambda i: starts(i) in VOWELS
    for i, x in enumerate(w):          # 与后词的关系
        if end(i):
            continue
        nx, p, first = w[i + 1], out[i], starts(i)
        if nx == "to" and not end(i + 1):
            after = w[i + 2]
            if x == "want" or (x == "going" and after not in NO_REDUCE):
                out[i], out[i + 1] = ("ˈwɑːn", "ə") if x == "want" else ("ˈɡʌn", "ə")
                say[i] = {"want": "wanna", "going": "gonna"}[x]
                say[i + 1] = ""
                continue
            if x in ("have", "has", "used", "supposed"):
                out[i] = {"have": "ˈhæf", "has": "ˈhæs", "used": "ˈjuːs", "supposed": "səˈpoʊs"}[x]
                continue
        if x == "to" and vowel_next(i) and out[i] == "tə":
            out[i] = "tu"
        elif x == "the" and vowel_next(i):
            out[i] = "ði"
        elif x in ("let", "give") and nx == "me":
            out[i] = p[:-1] + f"({p[-1]})"
        elif x == "kind" and nx == "of" and first in VOWELS and not end(i + 1) and w[i - 1] != "what":
            if phones(citation(w[i + 2], cmu))[0][0] not in VOWELS:
                out[i + 1] = "ə"
                say[i], say[i + 1] = "kinda", ""
        elif x == "of" and out[i] == "əv" and nx in ("the",):
            out[i] = "ə(v)"
        elif nx in ("you", "your", "you're") and p[-1] in "td" and x not in ("and",) and out[i + 1].startswith("j"):
            q = re.sub(r"\((.)\)$", r"\1", p)
            out[i] = q[:-1] + ("tʃ" if q[-1] == "t" else "dʒ")
            out[i + 1] = out[i + 1][1:]
            if nx == "you" and x in ("could", "would") and out[i + 1] == "ə":
                say[i], say[i + 1] = say[i] + "ja", ""
        elif p.endswith("nt") and (x.endswith("n't") or "ˈ" not in p) and not vowel_next(i):
            out[i] = p[:-1] + "(t)"
        elif re.search(r"(st|ft|kt)$", p) and not vowel_next(i) and first not in ("h", "j", "w", "r"):
            out[i] = p[:-1] + "(t)"
        elif p.endswith("nd") and not vowel_next(i) and first not in ("h", "j", "w", "r"):
            out[i] = p[:-1] + "(d)"
        elif x in ("should", "could", "would", "good", "did") and not vowel_next(i) and first not in ("h", "w", "j"):
            out[i] = p[:-1] + "(d)"
        elif p[-1] == "t" and x != "at" and phones(p)[-2][0] in VOWELS | {"r"}:
            out[i] = p[:-1] + "ɾ" if vowel_next(i) else p + "'"
        elif x == "at" and not vowel_next(i):
            out[i] = p + "'"
        elif x == "and" and vowel_next(i):
            out[i] = "ənd"
    spoken = " ".join(s for s in say if s)
    if spoken != text:
        # 合写时保留被并掉那个词后面的标点
        return text, out, spoken[0].upper() + spoken[1:]
    return text, out, None
