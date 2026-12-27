#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["piper-tts>=1.5,<2", "numpy>=1.24,<3"]
# ///
"""Built-in text-to-speech engine for podcast.py (Piper), used when the media-skills voiceover skill is
not installed. Works the same on Linux, Windows and macOS. Not meant to be run by hand.

  tts_worker.py jobs.json     # {"device": "cpu|cuda", "workers": N, "voices_dir": "...", "jobs": [{voice, text, out, speed}]}

One WAV per job (mono, 16 bit). The model stays loaded, so many short texts are cheap. On the CPU, several
processes with one thread each beat one process with many threads. Last line: RESULT_OK {json}.
"""
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys
import tempfile
import time
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

try:                                                        # piper-tts >= 1.9 renamed its module
    import piper_tts as piper
except ImportError:
    import piper

VOICES, CFG = {}, {}
SENTENCE_PAUSE = 0.3


def log(*a):
    print("[tts]", *a, file=sys.stderr, flush=True)


def split_sentences(t):
    parts = [s for s in re.split(r"(?<=[.!?…])\s+(?=[\"«¿¡(\w])", t) if s.strip()]
    out = []
    for s in parts:                                          # very short sentences sound choppy alone
        if out and (len(s) < 25 or len(out[-1]) < 12) and len(out[-1]) < 200:
            out[-1] += " " + s
        else:
            out.append(s)
    return out


def download(name, folder, stall=90):
    """Download to a temporary folder and move at the end: a cut download never looks like a finished voice."""
    files = [f"{name}.onnx.json", f"{name}.onnx"]
    if all((folder / f).exists() for f in files):
        return
    folder.mkdir(parents=True, exist_ok=True)
    log(f"downloading voice {name} (60-120 MB)...")
    with tempfile.TemporaryDirectory(prefix=".download-", dir=folder, ignore_cleanup_errors=True) as td:
        tmp, err = Path(td), Path(td) / "log.txt"
        with open(err, "w", encoding="utf-8") as e:
            p = subprocess.Popen([sys.executable, "-m", f"{piper.__name__}.download_voices", "--data-dir", td, name], stdout=e, stderr=e)
            size, moved, told, why = 0, time.time(), time.time(), ""
            while p.poll() is None:
                time.sleep(0.5)
                now = sum(x.stat().st_size for x in tmp.rglob("*") if x.is_file())
                if now != size:
                    size, moved = now, time.time()
                if time.time() - told > 15:
                    told = time.time()
                    log(f"{name}: {size / 1e6:.0f} MB")
                if time.time() - moved > stall:
                    p.kill()
                    p.wait()
                    why = f"the server sent nothing for {stall} s; try again later"
        if why or p.returncode or not all((tmp / f).exists() for f in files):
            log(f"ERROR: could not download the voice {name}: {why or err.read_text(encoding='utf-8', errors='replace')[-300:]}")
            raise SystemExit(1)
        for f in files:                                      # the model goes last
            os.replace(tmp / f, folder / f)


def init(cfg):
    CFG.update(cfg)
    if cfg["device"] == "cuda":
        import onnxruntime as ort
        ort.set_default_logger_severity(3)
        ort.preload_dlls()
    if cfg["device"] == "cpu" and cfg["workers"] > 1:        # one thread per process
        import onnxruntime as ort
        original = ort.InferenceSession

        def session(path, sess_options=None, **kw):
            so = sess_options or ort.SessionOptions()
            so.intra_op_num_threads = so.inter_op_num_threads = 1
            return original(path, sess_options=so, **kw)
        ort.InferenceSession = session


def voice(name):
    if name not in VOICES:
        VOICES[name] = piper.PiperVoice.load(str(Path(CFG["voices_dir"]) / f"{name}.onnx"), use_cuda=CFG["device"] == "cuda")
        if CFG["device"] == "cuda" and "CUDAExecutionProvider" not in VOICES[name].session.get_providers():
            raise RuntimeError("the GPU could not be used")
    return VOICES[name]


def speak(job):
    name, _, speaker = job["voice"].partition("#")
    v = voice(name)
    cfg = piper.SynthesisConfig(speaker_id=int(speaker) if speaker else None, length_scale=1.0 / job.get("speed", 1.0))
    chunks, rate = [], v.config.sample_rate
    for s in split_sentences(job["text"]):
        a = np.concatenate([c.audio_int16_array for c in v.synthesize(s, syn_config=cfg)] or [np.zeros(0, np.int16)])
        loud = np.nonzero(np.abs(a.astype(np.int32)) > 200)[0]
        if loud.size:
            a = a[max(loud[0] - int(0.03 * rate), 0): loud[-1] + int(0.08 * rate)]
        if chunks:
            chunks.append(np.zeros(int(SENTENCE_PAUSE * rate), np.int16))
        chunks.append(a)
    data = np.concatenate(chunks) if chunks else np.zeros(int(0.1 * rate), np.int16)
    tmp = Path(job["out"] + ".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data.tobytes())
    os.replace(tmp, job["out"])                              # never leave half a file in the cache
    return len(data) / rate


def main():
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    jobs = cfg.pop("jobs")
    for name in sorted({j["voice"].partition("#")[0] for j in jobs}):
        download(name, Path(cfg["voices_dir"]))
    if cfg["device"] == "cuda":
        import onnxruntime as ort
        try:
            ort.set_default_logger_severity(3)
            ort.preload_dlls()
        except Exception as e:  # noqa: BLE001
            log(f"WARNING: could not load the CUDA libraries: {e}")
        if "CUDAExecutionProvider" not in ort.get_available_providers():
            log("ERROR: CUDA is not available")
            raise SystemExit(4)
        cfg["workers"] = min(cfg["workers"], cfg.get("gpu_workers", 4))
    jobs.sort(key=lambda j: (j["voice"], -len(j["text"])))   # long ones first: the last worker finishes sooner
    t0, done, seconds = time.time(), 0, 0.0
    if cfg["workers"] == 1:
        init(cfg)
        results = map(speak, jobs)
        pool = None
    else:
        # spawn everywhere: fork breaks once onnxruntime is loaded
        pool = ProcessPoolExecutor(cfg["workers"], mp_context=mp.get_context("spawn"), initializer=init, initargs=(cfg,))
        results = pool.map(speak, jobs, chunksize=max(1, min(8, len(jobs) // (cfg["workers"] * 4))))
    for s in results:
        done, seconds = done + 1, seconds + s
        if done % 200 == 0:
            log(f"{done}/{len(jobs)}")
    if pool:
        pool.shutdown()
    print("RESULT_OK " + json.dumps({"jobs": len(jobs), "audio_s": round(seconds, 1), "seconds": round(time.time() - t0, 1),
                                     "device": cfg["device"], "workers": cfg["workers"]}))


if __name__ == "__main__":
    main()
