"""由 data/sentences.txt 生成 app/data.json 和带读音频。
用法: .venv/bin/python tools/build.py [--no-audio]
已存在且文本未变的音频不会重新生成。"""
import asyncio, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from autoipa import generate
from phonetics import citation, is_weak, link, load_cmu, words_of, phones

VOICES = {"f": "en-US-AvaNeural", "m": "en-US-AndrewNeural"}
AUDIO = ROOT / "app/audio"


def parse():
    cmu, group, items = load_cmu(), "", []
    for n, line in enumerate((ROOT / "data/sentences.txt").read_text().splitlines(), 1):
        if line.startswith("## "):
            group = line[3:].strip()
        elif line.strip() and not line.startswith("#"):
            en, zh, *rest = (x.strip() for x in line.split("|"))
            if rest:
                ipa, *say = rest
            else:  # 没写音标的句子自动生成
                en, auto, spoken = generate(en, cmu)
                ipa, say = " ".join(auto), [spoken] if spoken else []
            ws, ips = words_of(en), ipa.split()
            if len(ws) != len(ips):
                raise SystemExit(f"第 {n} 行:{len(ws)} 个单词，但有 {len(ips)} 个音标")
            words, links = [], []
            for (show, w, _), p in zip(ws, ips):
                phones(p)
                c = citation(w, cmu)
                words.append(dict(t=show, w=w, ipa=p, cit=c, stress="ˈ" in p, weak=is_weak(w, p, c)))
            for i in range(len(ws) - 1):
                l = link(ws[i][1], ips[i], words[i]["cit"], ws[i][2], ws[i + 1][1], ips[i + 1])
                if l:
                    if l["type"] in ("yod", "reduce") and not say:
                        l["tip"] += "。示范读得较规整，两种读法都算对"
                    links.append(dict(at=i, **l))
            items.append(dict(id=len(items) + 1, group=group, en=en, zh=zh, words=words, links=links, say=say[0] if say else en))
    if len({x["en"] for x in items}) != len(items):
        raise SystemExit("有重复的句子")
    return items


async def tts(item, key, voice, sem, manifest):
    import edge_tts
    name = f"{item['id']:03d}-{key}"
    mp3, sig = AUDIO / f"{name}.mp3", [item["say"], voice]
    if mp3.exists() and manifest.get(name, {}).get("sig") == sig:
        return
    async with sem:
        for attempt in range(5):
            try:
                buf, marks = b"", []
                async for c in edge_tts.Communicate(item["say"], voice, boundary="WordBoundary").stream():
                    if c["type"] == "audio":
                        buf += c["data"]
                    elif c["type"] == "WordBoundary":
                        marks.append([round(c["offset"] / 1e7, 3), round((c["offset"] + c["duration"]) / 1e7, 3), c["text"]])
                if not buf or not marks:
                    raise RuntimeError("empty")
                mp3.write_bytes(buf)
                manifest[name] = dict(sig=sig, marks=marks)
                return
            except Exception as e:
                if attempt == 4:
                    raise SystemExit(f"{name} 音频生成失败:{e}")
                await asyncio.sleep(1.5 * 2 ** attempt)


def word_marks(item, marks):
    """把合成引擎的词时间对应到每个单词;wanna 这类合写的词按音素数拆成两份。"""
    out, i, ws = [], 0, item["words"]
    for a, b, text in marks:
        if i < len(ws) and words_of(text)[0][1] != ws[i]["w"] and len(marks) < len(ws) and i + 1 < len(ws):
            n1, n2 = len(phones(ws[i]["ipa"])), len(phones(ws[i + 1]["ipa"]))
            mid = round(a + (b - a) * n1 / (n1 + n2), 3)
            out += [[a, mid], [mid, b]]
            i += 2
        else:
            out.append([a, b])
            i += 1
    return out if len(out) == len(ws) else None


async def main():
    items = parse()
    mf = ROOT / "data/audio-manifest.json"
    manifest = json.loads(mf.read_text()) if mf.exists() else {}
    if "--no-audio" not in sys.argv:
        sem = asyncio.Semaphore(10)
        try:
            await asyncio.gather(*(tts(i, k, v, sem, manifest) for i in items for k, v in VOICES.items()))
        finally:
            mf.write_text(json.dumps(manifest, ensure_ascii=False))
    for i in items:
        i["marks"] = {}
        for k in VOICES:
            m = manifest.get(f"{i['id']:03d}-{k}", {}).get("marks", [])
            fixed = word_marks(i, m)
            if fixed:
                i["marks"][k] = fixed
            elif m:
                print("词边界数不符:", i["id"], i["en"], [x[2] for x in m])
    (ROOT / "app/data.json").write_text(json.dumps(items, ensure_ascii=False))
    print(len(items), "句;连读", sum(len(i["links"]) for i in items), "处;弱读", sum(w["weak"] for i in items for w in i["words"]), "处")

asyncio.run(main())
