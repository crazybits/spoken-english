"""用示范音频校准评分基准,生成 data/calibration.json。改过语料或音频后重新运行。"""
import json, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def init():
    import scorer
    scorer._opts.intra_op_num_threads = 2


def one(item):
    import miniaudio, numpy as np, scorer
    best = {}
    for k in "fm":
        d = miniaudio.decode_file(str(ROOT / f"app/audio/{item['id']:03d}-{k}.mp3"), nchannels=1, sample_rate=scorer.SR,
                                  output_format=miniaudio.SampleFormat.FLOAT32)
        for key, v in scorer.raw_confidence(np.array(d.samples, np.float32), item).items():
            best[key] = round(max(v, best.get(key, 0)), 4)
    return item["id"], best


if __name__ == "__main__":
    items = json.loads((ROOT / "app/data.json").read_text())
    with ProcessPoolExecutor(6, initializer=init) as ex:
        out = dict(ex.map(one, items, chunksize=5))
    (ROOT / "data/calibration.json").write_text(json.dumps(out, ensure_ascii=False))
    v = [p for d in out.values() for p in d.values()]
    print(len(v), "个音已校准,其中", sum(p < 0.5 for p in v), "个示范置信度低于 0.5")
