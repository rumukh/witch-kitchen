"""Produce one locale's grandmother whispers with a local open-weight TTS and check them offline.

python -X utf8 tools/audio/make_voice_local.py <spec.json> <work_dir> <build_dir>

Everything runs on this machine (no network, no cloud service). The spec (e.g. voice_en.json) pins
the engine, model revision, designed reference voice, style hint and seeds.
1. reference: synthesise the designed reference (fixed seed) - the timbre every line is cloned
   from - and compare it with the approved take's SHA-256;
2. takes: clone the reference for every whisper line and seed (missing takes only, so an
   interrupted run resumes);
3. checks: transcribe each take with local faster-whisper (asr_check.py) and measure how
   whispered it is (voicefx.unvoiced_share);
4. choice: per line, an acceptable take with the fewest word errors, then the most whispered;
   lines without an acceptable take get the spec's extra seeds once;
5. finish: high-pass, pause capping, edge trim, loudness with a peak limiter ->
   <build_dir>/voice-<locale>/<id>.wav plus voice_meta.json. The finished file is transcribed again; if
   processing cost a word or the whisper, the next acceptable take is finished instead. Encode the
   result with build_voice.py.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

from voicefx import LEAD, TAIL, cap_pauses, limit_peaks, unvoiced_share

import build_assets as ba

REPO = Path(__file__).resolve().parents[2]


def speakable(text):
    """Display typography -> plain text for the TTS."""
    return (text.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
            .replace(" \u2014 ", ", ").replace("\u2014", ", ").replace("\u2026", "..."))


def words(text, aliases):
    t = re.sub(r"[^a-z0-9' -]", " ", text.lower().replace("\u2019", "'")).replace("-", " ")
    return [aliases.get(w, w) for w in t.split()]


def wer(ref, hyp):
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return round(d[-1] / max(1, len(ref)), 3)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path, default):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).exists() else default


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def reports(out_dir):
    """{take id: report item} from every batch report, later runs first."""
    items = {}
    for rep in sorted(out_dir.glob("report-*.json"), key=lambda p: int(p.stem.split("-")[1])):
        r = load(rep, {})
        engine = {k: r.get(k) for k in ("engine", "engine_version", "model_id", "model_revision", "torch")}
        items.update({it["id"]: {**it, "engine": engine} for it in r["items"] if it.get("status") == "ok"})
    return items


def synth(spec, jobs, out_dir):
    """Runs the engine's batch CLI for jobs without a current WAV; returns {take id: report item}.
    A take made from other text, style, seed, reference or guidance (e.g. an edited line) is moved to stale/."""
    out_dir.mkdir(parents=True, exist_ok=True)
    made = reports(out_dir)
    same = ("text", "voice", "seed", "reference_wav")
    for j in jobs:
        wav = out_dir / f"{j['id']}.wav"
        old = made.get(j["id"], {})
        if wav.exists() and (any(old.get(k) != j.get(k) for k in same)
                             or any(old.get("params", {}).get(p) != j.get(p) for p in ("cfg_value", "inference_timesteps"))):
            (out_dir / "stale").mkdir(exist_ok=True)
            wav.replace(out_dir / "stale" / f"{j['id']}.{sha256(wav)[:8]}.wav")
    todo = [j for j in jobs if not (out_dir / f"{j['id']}.wav").exists()]
    if todo:
        n = len(list(out_dir.glob("report-*.json"))) + 1
        job_file = out_dir / f"jobs-{n}.json"
        save(job_file, todo)
        e = spec["engine"]
        subprocess.run([e["python"], "-X", "utf8", e["script"], str(job_file), str(out_dir)], check=True)
        (out_dir / "batch_report.json").replace(out_dir / f"report-{n}.json")
    current = {j["id"] for j in jobs}
    return {k: v for k, v in reports(out_dir).items() if (out_dir / f"{k}.wav").exists() or k in current}


def check(spec, wavs, cache_path):
    """Transcript and unvoiced share per file, cached by content hash."""
    cache = load(cache_path, {})
    keyed = {str(w): sha256(w) for w in wavs}
    todo = [w for w, h in keyed.items() if h not in cache]
    if todo:
        a = spec["asr"]
        tmp = Path(cache_path).with_suffix(".new.json")
        subprocess.run([a["python"], "-X", "utf8", str(REPO / "tools/audio/asr_check.py"), a["model"],
                        spec["language"], str(tmp), *todo], check=True)
        for w, res in load(tmp, {}).items():
            x, sr = sf.read(w, dtype="float32")
            cache[keyed[w]] = {"transcript": res["text"], "avg_logprob": res["avg_logprob"],
                               "unvoiced": unvoiced_share(x if x.ndim == 1 else x.mean(1), sr)}
        tmp.unlink()
        save(cache_path, cache)
    return {w: cache[h] for w, h in keyed.items()}


def main(spec_path, work, build):
    spec = load(spec_path, None)
    work, build = Path(work), Path(build)
    lines = load(REPO / spec["whispers"], {})
    aliases, params, acc = spec.get("aliases", {}), spec["engine"]["params"], spec["accept"]
    spoken = {k: spec.get("spoken", {}).get(k, speakable(v)) for k, v in lines.items()}
    line_params = {k: {**params, **spec.get("line_params", {}).get(k, {})} for k in lines}

    ref = spec["reference"]
    synth(spec, [{"id": "reference", "text": ref["text"], "voice": ref["voice"], "seed": ref["seed"], **params}],
          work / "reference")
    ref_wav = work / "reference" / "reference.wav"
    ref_sha = sha256(ref_wav)
    if ref_sha != ref["sha256"]:
        print(f"WARNING: reference {ref_sha} differs from the approved take {ref['sha256']} - listen before use")

    takes_dir = work / "takes"
    takes = {}
    pending = list(lines)
    for seeds in (spec["seeds"], spec.get("extra_seeds", [])):
        if not pending or not seeds:
            break
        items = synth(spec, [{"id": f"{k}__s{s}", "text": spoken[k], "voice": spec["style"], "seed": s,
                              "reference_wav": str(ref_wav), **line_params[k]} for k in pending for s in seeds], takes_dir)
        line_of = {i: i.split("__s")[0] for i in items}
        items = {i: it for i, it in items.items() if line_of[i] in lines and (takes_dir / f"{i}.wav").exists()
                 and (it["text"], it["voice"], it.get("reference_wav")) == (spoken[line_of[i]], spec["style"], str(ref_wav))
                 and all(it.get("params", {}).get(p) == line_params[line_of[i]].get(p) for p in ("cfg_value", "inference_timesteps"))}
        results = check(spec, [takes_dir / f"{i}.wav" for i in items], work / "checks.json")
        for take_id, it in items.items():
            k = line_of[take_id]
            res = results[str(takes_dir / f"{take_id}.wav")]
            e = wer(words(spoken[k], aliases), words(res["transcript"], aliases))
            ok = e <= acc["max_wer"] and (res["unvoiced"] or 0) >= acc["min_unvoiced"]
            takes.setdefault(k, {})[take_id] = {**it, **res, "wer": e, "ok": ok}
        pending = [k for k in lines if not any(t["ok"] for t in takes[k].values())]

    out = build / f"voice-{spec['locale']}"
    out.mkdir(parents=True, exist_ok=True)
    post = spec["post"]

    def finish(take, dest):
        x, sr = sf.read(take["file"], dtype="float32")
        assert sr == 48000, (take["file"], sr)
        x = signal.sosfiltfilt(signal.butter(4, post["highpass_hz"], "highpass", fs=sr, output="sos"), x)
        y = cap_pauses(x, sr, max_gap=post["max_gap"], floor_db=post["floor_db"])
        sf.write(dest, y.astype(np.float32), sr, subtype="FLOAT")
        # Whispers are peaky: reach the voice loudness by limiting the few transients, not by staying quiet.
        y = limit_peaks(y * 10 ** ((post["lufs"] - ba.ebur128(dest)[0]) / 20), sr, post["peak_dbfs"])
        sf.write(dest, y.astype(np.float32), sr, subtype="FLOAT")

    # Judge the finished audio: if trimming a take's pauses costs a word or the whisper, use the next acceptable take.
    ranked = {k: sorted(takes[k].values(), key=lambda t: (not t["ok"], t["wer"], -(t["unvoiced"] or 0))) for k in lines}
    pick, tried, todo = {k: 0 for k in lines}, {k: [] for k in lines}, list(lines)
    while todo:
        for k in todo:
            finish(ranked[k][pick[k]], out / f"{k}.wav")
        res = check(spec, [out / f"{k}.wav" for k in todo], work / "checks.json")
        again = []
        for k in todo:
            t, fin = ranked[k][pick[k]], dict(res[str(out / f"{k}.wav")])
            fin["wer"] = wer(words(spoken[k], aliases), words(fin["transcript"], aliases))
            tried[k].append((t, fin))
            intact = fin["wer"] <= t["wer"] and (fin["unvoiced"] or 0) >= acc["min_unvoiced"]
            if not intact and pick[k] + 1 < len(ranked[k]) and ranked[k][pick[k] + 1]["ok"]:
                pick[k] += 1
                again.append(k)
        todo = again
    chosen, final = {}, {}
    for k in lines:
        chosen[k], final[k] = min(tried[k], key=lambda tf: (tf[1]["wer"], -(tf[1]["unvoiced"] or 0)))
        if chosen[k] is not ranked[k][pick[k]]:
            finish(chosen[k], out / f"{k}.wav")

    e = spec["engine"]
    meta = {}
    for k, text in lines.items():
        b, fin = chosen[k], final[k]
        respelled = spoken[k] != speakable(text)
        meta[k] = {
            "text": text,
            "tool": (f"{e['name']} {b['engine']['engine_version']} ({e['model']} @ {e['revision'][:7]}, local CUDA inference) "
                     f"via tools/audio/make_voice_local.py; checked with local {spec['asr']['name']}"),
            "settings": {
                "engine": f"{b['engine']['engine']} {b['engine']['engine_version']}, torch {b['engine']['torch']}",
                "model": e["model"], "revision": e["revision"],
                "reference": {"voice": ref["voice"], "text": ref["text"], "seed": ref["seed"], "sha256": ref_sha},
                "style": spec["style"], "seed": b["seed"], **line_params[k],
                "spokenText": spoken[k], "modelText": b["model_text"],
                "post": (f"{post['highpass_hz']} Hz high-pass; pauses (frames {post['floor_db']} dB below the peak frame) "
                         f"capped at {post['max_gap']}s, lead {LEAD}s, tail {TAIL}s; {post['lufs']} LUFS with a look-ahead "
                         f"limiter at {post['peak_dbfs']} dBFS; encoded by build_voice.py"),
                "rawDurationSeconds": b["duration_seconds"],
                "candidates": [{"seed": t["seed"], "wer": t["wer"], "unvoicedShare": t["unvoiced"], "transcript": t["transcript"]}
                               for t in takes[k].values()],
                "finalCheck": {"transcript": fin["transcript"], "wer": fin["wer"], "unvoicedShare": fin["unvoiced"]},
            },
            "license": (f"Synthesized locally with {e['name']} ({e['model']}, {e['license']} code and weights) from a voice "
                        "designed for this project from a text description; no recording of a real person was used. "
                        "Output owned by the project; commercial use permitted (Q05). Slice-only per Q40: release voices "
                        "need PM approval."),
            "notes": ("AI-generated (synthetic) voice." + (f" Spoken text respelled for pronunciation: \"{spoken[k]}\"." if respelled else "")),
        }
    save(out / "voice_meta.json", meta)
    print(f"{'line':28} seed  wer   unvoiced  final transcript")
    for k, m in meta.items():
        s, f = m["settings"], m["settings"]["finalCheck"]
        flag = "" if f["wer"] <= acc["max_wer"] and (f["unvoicedShare"] or 0) >= acc["min_unvoiced"] else "  <- listen"
        print(f"{k:28} {s['seed']:<5} {f['wer']:<5} {f['unvoicedShare']!s:<9} {f['transcript']}{flag}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
