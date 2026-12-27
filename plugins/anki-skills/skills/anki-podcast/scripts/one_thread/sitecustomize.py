"""Loaded only by the voiceover processes that podcast.py starts in parallel (through PYTHONPATH).

onnxruntime starts one thread per core in every process and pins them itself, so parallel processes fight
for the same cores and nothing is gained. One thread per process makes them add up.
"""
try:
    import onnxruntime as _ort
    _original = _ort.InferenceSession

    def _session(path, sess_options=None, **kw):
        so = sess_options or _ort.SessionOptions()
        so.intra_op_num_threads = so.inter_op_num_threads = 1
        return _original(path, sess_options=so, **kw)
    _ort.InferenceSession = _session
except Exception:  # noqa: BLE001  (never break the program that is starting)
    pass
