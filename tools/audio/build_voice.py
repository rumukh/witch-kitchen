"""Encode one locale's whisper takes and replace only those cues in assets/audio/manifest.json.

python tools/audio/build_voice.py <voice_dir> <locale> <repo_root>

<voice_dir> holds 48 kHz <id>.wav masters plus voice_meta.json, as written by make_voice.py
(Azure takes) or make_voice_local.py (local TTS takes). Files go to
assets/audio/voice/<locale>/<id>.ogg|m4a. Every other cue and file stays untouched; files of the
replaced cues that nothing references any more are deleted. Totals are recomputed.
"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

import build_assets as ba


def files_of(cue):
    f = cue.get("files")
    if isinstance(f, dict):
        return {v for v in f.values() if isinstance(v, str)}
    return {v for item in f or [] for v in (item.values() if isinstance(item, dict) else [item]) if isinstance(v, str) and "/" in v}


def main(voice_dir, locale, repo):
    repo = Path(repo)
    path = repo / "assets" / "audio" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    cues = manifest["cues"]
    is_old = [c["kind"] == "voice" and c.get("locale", "ru") == locale for c in cues]
    with tempfile.TemporaryDirectory() as td:
        new = ba.voice_entries(voice_dir, locale, repo, td)
    voice_at = [i for i, c in enumerate(cues) if c["kind"] == "voice"]
    at = is_old.index(True) if True in is_old else (voice_at[-1] + 1 if voice_at else len(cues))
    kept = [c for c, old in zip(cues, is_old) if not old]
    at -= sum(is_old[:at])
    manifest["cues"] = kept[:at] + new + kept[at:]
    stale = set().union(*[files_of(c) for c, old in zip(cues, is_old) if old]) - set().union(*map(files_of, manifest["cues"]))
    for rel in sorted(stale):
        (repo / rel).unlink(missing_ok=True)
        print("removed", rel)
    total = {k: sum(c["bytes"][k] for c in manifest["cues"]) for k in ("ogg", "m4a")}
    manifest["generated"] = dt.date.today().isoformat()
    manifest["totals"] = {"bytes": total, "megabytes": round((total["ogg"] + total["m4a"]) / 1e6, 2), "cues": len(manifest["cues"])}
    if ba.VOICE_NOTE not in manifest["notes"]:
        manifest["notes"].append(ba.VOICE_NOTE)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    for e in new:
        print(f"{e['id']:28} {e['duration']:6.2f}s  LUFS {e['lufs']}  TP {e['truePeakDbtp']}  -> {e['files']['ogg']}")
    print(f"{locale}: {len(new)} voice cues; manifest {manifest['totals']['cues']} cues, {manifest['totals']['megabytes']} MB")


if __name__ == "__main__":
    main(*sys.argv[1:4])
