import json
import shutil
from pathlib import Path

from django.conf import settings


def context_dir(job_id):
    return Path(settings.MEDIA_ROOT) / "contexts" / str(job_id)


def save_context(job_id, ctx):
    import numpy as np

    if ctx is None or ctx.get("emb") is None:
        return False
    d = context_dir(job_id)
    d.mkdir(parents=True, exist_ok=True)
    for i, frame in enumerate(ctx["frames"]):
        np.save(d / f"frame_{i}.npy", frame, allow_pickle=False)
    np.save(d / "emb.npy", ctx["emb"], allow_pickle=False)
    payload = {
        "times": ctx["times"],
        "options": ctx["options"],
        "count": len(ctx["frames"]),
    }
    (d / "context.json").write_text(json.dumps(payload), encoding="utf-8")
    return True


def load_context(job_id):
    import numpy as np

    d = context_dir(job_id)
    x = json.loads((d / "context.json").read_text(encoding="utf-8"))
    return {
        "frames": [
            np.load(d / f"frame_{i}.npy", allow_pickle=False)
            for i in range(x["count"])
        ],
        "emb": np.load(d / "emb.npy", allow_pickle=False),
        "times": x["times"],
        "options": x["options"],
    }


def remove_context(job_id):
    shutil.rmtree(context_dir(job_id), ignore_errors=True)
