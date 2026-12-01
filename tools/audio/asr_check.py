"""Transcribe many short takes with a single local faster-whisper model load (offline, CUDA).

Run with a Python environment that has faster-whisper, e.g. the local Whisper runtime:
  C:\\AI\\Whisper\\.venv\\Scripts\\python.exe tools/audio/asr_check.py <model_dir> <language> <out.json> <wav>...

Writes {wav: {text, avg_logprob, no_speech_prob, words: [[word, start, end, probability]]}}.
Voice activity detection stays off: it tends to drop whispered speech.
"""
import json
import os
import sys
from pathlib import Path


def cuda_dll_dirs():
    """pip-installed NVIDIA wheels keep cuBLAS/cuDNN under site-packages/nvidia/*/bin on Windows."""
    if os.name != "nt":
        return []
    base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    dirs = [base / p / "bin" for p in ("cublas", "cudnn") if (base / p / "bin").is_dir()]
    os.environ["PATH"] = os.pathsep.join(map(str, dirs)) + os.pathsep + os.environ["PATH"]
    return [os.add_dll_directory(str(d)) for d in dirs]


def main(model_dir, language, out, *wavs):
    handles = cuda_dll_dirs()  # keep the handles alive while the model runs
    os.environ["HF_HUB_OFFLINE"] = "1"
    from faster_whisper import WhisperModel

    model = WhisperModel(model_dir, device="cuda", compute_type="float16", local_files_only=True)
    results = {}
    for wav in wavs:
        segments, _ = model.transcribe(wav, language=language, beam_size=5, temperature=0.0,
                                       condition_on_previous_text=False, vad_filter=False, word_timestamps=True)
        segments = list(segments)
        results[wav] = {
            "text": " ".join(s.text.strip() for s in segments).strip(),
            "avg_logprob": min((round(s.avg_logprob, 3) for s in segments), default=None),
            "no_speech_prob": max((round(s.no_speech_prob, 3) for s in segments), default=None),
            "words": [[w.word.strip(), round(w.start, 2), round(w.end, 2), round(w.probability, 3)]
                      for s in segments for w in (s.words or [])],
        }
        print(f"{Path(wav).name} | {results[wav]['text']}", flush=True)
    Path(out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    del handles


if __name__ == "__main__":
    main(*sys.argv[1:])
