from __future__ import annotations

import base64
import gc
import importlib.util
import io
import json
import math
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CHECKPOINTS = Path(
    os.getenv("VISIONMIND_CHECKPOINT_DIR", str(ROOT / "checkpoints"))
).expanduser()
KINETICS = "MCG-NJU/videomae-base-finetuned-kinetics"
HF_MODELS = {
    "clip": "openai/clip-vit-base-patch32",
    "blip": "Salesforce/blip-image-captioning-base",
    "yolos": "hustvl/yolos-tiny",
    "qwen": "Qwen/Qwen2.5-0.5B-Instruct",
    "kinetics400": KINETICS,
}
TITLES = {
    "ucf101": "UCF101 · VideoMAE",
    "dcsass": "DCSASS · VideoMAE",
    "kinetics400": "Kinetics-400 · VideoMAE",
    "skeleton": "UTD-MHAD · ST-Transformer",
}
SCENE_LABELS = [
    "a kitchen",
    "a living room",
    "an office",
    "a street",
    "a park or forest",
    "a beach",
    "a sports field",
    "a gym",
    "a classroom",
    "a restaurant",
    "a road with vehicles",
    "an indoor room",
    "an outdoor scene",
    "a night scene",
    "a crowded place",
    "a close-up of a person",
    "a CCTV surveillance camera view",
    "a shop or store interior",
    "a parking lot",
]


def checkpoint(key):
    names = (
        [
            f"{key}_full_videomae_optimized_v2.pt",
            f"{key}_quick_videomae_optimized_v2.pt",
        ]
        if key != "skeleton"
        else ["utd_mhad_sttransformer_optimized_v2.pt"]
    )
    return next((CHECKPOINTS / n for n in names if (CHECKPOINTS / n).is_file()), None)


def readiness():
    mods = ["torch", "transformers", "cv2", "numpy", "scipy", "sklearn", "PIL"]
    return {
        "dependencies": {x: importlib.util.find_spec(x) is not None for x in mods},
        "checkpoints": {
            k: checkpoint(k).name if checkpoint(k) else None
            for k in ("ucf101", "dcsass", "skeleton")
        },
        "checkpoint_dir": str(CHECKPOINTS),
        "hf_models": HF_MODELS,
        "cpu_threads": min(2, os.cpu_count() or 2),
    }


def torch_device():
    import torch

    torch.set_num_threads(min(2, os.cpu_count() or 2))
    device = (
        "cuda"
        if torch.cuda.is_available() and os.getenv("VISIONMIND_CPU", "0") != "1"
        else "cpu"
    )
    return torch, device


def release():
    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass
    if "torch" in sys.modules:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def hfargs():
    return {"local_files_only": os.environ.get("VISIONMIND_OFFLINE", "0") == "1"}


def video_info(path):
    import cv2

    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError(
                "Cannot open this video. Try a standard MP4 (H.264) or AVI."
            )
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if n < 1 or w < 1 or h < 1 or not math.isfinite(fps) or fps <= 0:
            raise ValueError("Video metadata is missing or invalid.")
        return {"frames": n, "fps": fps, "width": w, "height": h, "duration": n / fps}
    finally:
        cap.release()


def sample_frames(path, n, info, s=0.0, e=1.0, max_side=960):
    import cv2
    import numpy as np

    n = max(1, int(n))
    total = info["frames"]
    ids = np.linspace(int(s * (total - 1)), int(e * (total - 1)), n).astype(int)
    f = []
    t = []
    cap = cv2.VideoCapture(str(path))
    try:
        for i in ids:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
            ok, bgr = cap.read()
            if not ok:
                continue
            h, w = bgr.shape[:2]
            if max(h, w) > max_side:
                sc = max_side / max(h, w)
                bgr = cv2.resize(
                    bgr,
                    (max(1, int(w * sc)), max(1, int(h * sc))),
                    interpolation=cv2.INTER_AREA,
                )
            f.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            t.append(float(i / info["fps"]))
    finally:
        cap.release()
    if not f:
        raise ValueError("No frames could be decoded.")
    return f, t


def thumbnail(frame):
    from PIL import Image

    im = Image.fromarray(frame)
    im.thumbnail((480, 270))
    b = io.BytesIO()
    im.save(b, format="JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode("ascii")


def videomae_tensor(frames, device):
    import cv2
    import numpy as np
    import torch

    out = []
    for i in np.linspace(0, len(frames) - 1, 16).round().astype(int):
        f = frames[i]
        h, w = f.shape[:2]
        scale = 256 / min(h, w)
        a = cv2.resize(
            f,
            (max(256, round(w * scale)), max(256, round(h * scale))),
            interpolation=cv2.INTER_LINEAR,
        )
        y = (a.shape[0] - 224) // 2
        x = (a.shape[1] - 224) // 2
        out.append(a[y : y + 224, x : x + 224])
    t = torch.from_numpy(np.stack(out)).permute(0, 3, 1, 2).float() / 255
    mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
    return ((t - mean) / std).unsqueeze(0).to(device)


def top_scores(probs, names, k=5):
    p, i = probs.topk(min(k, len(names)))
    return [{"label": str(names[int(j)]), "score": float(v)} for j, v in zip(i, p)]


def load_videomae(key):
    from transformers import VideoMAEConfig, VideoMAEForVideoClassification

    torch, device = torch_device()
    if key == "kinetics400":
        m = VideoMAEForVideoClassification.from_pretrained(KINETICS, **hfargs())
        names = [m.config.id2label[i] for i in range(m.config.num_labels)]
    else:
        p = checkpoint(key)
        if p is None:
            raise FileNotFoundError(
                f"Missing {key} checkpoint. Copy it into {CHECKPOINTS}."
            )
        ck = torch.load(p, map_location="cpu", weights_only=True)
        names = list(ck["class_names"])
        config = VideoMAEConfig(
            num_labels=len(names),
            id2label=dict(enumerate(names)),
            label2id={c: i for i, c in enumerate(names)},
            image_size=224,
            num_frames=16,
            patch_size=16,
            tubelet_size=2,
            hidden_size=768,
            num_hidden_layers=12,
            num_attention_heads=12,
            intermediate_size=3072,
            use_mean_pooling=True,
        )
        m = VideoMAEForVideoClassification(config)

        # Compatibility with checkpoints using legacy attention bias names.
        state = ck["state"]
        expected = m.state_dict()
        renamed = 0

        for layer in range(config.num_hidden_layers):
            prefix = f"videomae.encoder.layer.{layer}.attention.attention."

            for old_suffix, new_suffix in (
                ("query.bias", "q_bias"),
                ("value.bias", "v_bias"),
            ):
                old_key = prefix + old_suffix
                new_key = prefix + new_suffix

                if old_key in state and new_key in expected:
                    if new_key in state:
                        raise RuntimeError(f"Duplicate bias key: {new_key}")

                    if state[old_key].shape != expected[new_key].shape:
                        raise RuntimeError(f"Bias shape mismatch: {old_key}")

                    state[new_key] = state.pop(old_key)
                    renamed += 1

        del expected

        if renamed:
            print(f"VideoMAE {key}: remapped {renamed} attention bias keys", flush=True)

        m.load_state_dict(state, strict=True)
        del state
        del ck
    return m.to(device).eval(), names, device


def classify_video(path, info, key, nclips, progress):
    torch, _ = torch_device()
    model, names, device = load_videomae(key)
    results = []
    normal = next(
        (
            i
            for i, n in enumerate(names)
            if re.sub("[^a-z0-9]", "", n.lower()) in ("normal", "normalvideos")
        ),
        None,
    )
    try:
        with torch.inference_mode():
            for c in range(nclips):
                frames, _ = sample_frames(path, 16, info, c / nclips, (c + 1) / nclips)
                with torch.autocast(
                    device_type=device,
                    dtype=torch.float16,
                    enabled=device == "cuda",
                ):
                    logits = model(pixel_values=videomae_tensor(frames, device)).logits
                probs = logits.float().softmax(-1)[0].cpu()
                row = {
                    "start": round(c * info["duration"] / nclips, 2),
                    "end": round((c + 1) * info["duration"] / nclips, 2),
                    "top": top_scores(probs, names),
                }
                if normal is not None:
                    row["anomaly"] = float(1 - probs[normal])
                results.append(row)
                progress(c + 1, nclips)
        return results
    finally:
        del model
        release()


def clip_analysis(frames):
    import torch.nn.functional as F
    from PIL import Image
    from transformers import CLIPModel, CLIPProcessor

    torch, device = torch_device()
    model = CLIPModel.from_pretrained(HF_MODELS["clip"], **hfargs()).to(device).eval()
    proc = CLIPProcessor.from_pretrained(HF_MODELS["clip"], **hfargs())
    try:
        with torch.inference_mode():
            emb = []
            for i in range(0, len(frames), 4):
                inputs = proc(
                    images=[Image.fromarray(x) for x in frames[i : i + 4]],
                    return_tensors="pt",
                ).to(device)
                f = model.get_image_features(**inputs)
                if not torch.is_tensor(f):
                    f = f.pooler_output
                emb.append(F.normalize(f, dim=-1).float().cpu())
            emb = torch.cat(emb)
            prompt = proc(
                text=["a photo of " + x for x in SCENE_LABELS],
                return_tensors="pt",
                padding=True,
                truncation=True,
            ).to(device)
            x = model.get_text_features(**prompt)
            if not torch.is_tensor(x):
                x = x.pooler_output
            x = F.normalize(x, dim=-1).float().cpu()
            probs = (100 * (x @ emb.mean(0))).softmax(0)
            return emb.numpy(), top_scores(probs, SCENE_LABELS, 3)
    finally:
        del model, proc
        release()


def boundary_keyframes(emb, k, method):
    import numpy as np
    from sklearn.cluster import KMeans

    e = np.asarray(emb)
    sims = np.clip((e[1:] * e[:-1]).sum(-1), -1, 1)
    threshold = float(np.clip(sims.mean() - sims.std(), -1, 1)) if len(sims) else None
    boundaries = (
        [int(i + 1) for i in np.where(sims < threshold)[0]]
        if threshold is not None
        else []
    )
    if len(e) == 1:
        keys = [0]
    else:
        km = KMeans(n_clusters=min(k, len(e)), n_init=10, random_state=0).fit(e)
        keys = sorted(
            set(
                int(np.linalg.norm(e - c, axis=1).argmin())
                for c in km.cluster_centers_
            )
        )
    return sims.tolist(), threshold, boundaries, keys


def visual_baseline(frames, k):
    import cv2
    import numpy as np

    h = []
    for f in frames:
        hsv = cv2.cvtColor(f, cv2.COLOR_RGB2HSV)
        v = cv2.calcHist([hsv], [0, 1], None, [12, 8], [0, 180, 0, 256]).flatten()
        h.append(v / (np.linalg.norm(v) + 1e-8))
    return boundary_keyframes(np.asarray(h), k, "histogram")


def caption_frames(frames):
    from PIL import Image
    from transformers import BlipForConditionalGeneration, BlipProcessor

    torch, device = torch_device()
    p = BlipProcessor.from_pretrained(HF_MODELS["blip"], **hfargs())
    m = (
        BlipForConditionalGeneration.from_pretrained(HF_MODELS["blip"], **hfargs())
        .to(device)
        .eval()
    )
    try:
        with torch.inference_mode():
            return [
                p.decode(
                    m.generate(
                        **p(Image.fromarray(f), return_tensors="pt").to(device),
                        max_new_tokens=40,
                        num_beams=3,
                    )[0],
                    skip_special_tokens=True,
                ).strip()
                for f in frames
            ]
    finally:
        del m, p
        release()


def detect_frames(frames):
    from PIL import Image
    from transformers import pipeline

    _, device = torch_device()
    detector = pipeline(
        "object-detection",
        model=HF_MODELS["yolos"],
        device=0 if device == "cuda" else -1,
        model_kwargs=hfargs(),
    )
    try:
        return [
            dict(Counter(r["label"] for r in detector(Image.fromarray(f), threshold=0.7)))
            for f in frames
        ]
    finally:
        del detector
        release()


def evidence_text(report):
    rows = [
        f"Video duration: {report['info']['duration']:.1f}s.",
        "Scenes: "
        + ", ".join(f"{s['label']} ({s['score']:.2f})" for s in report["scene"]),
    ]
    for key, segs in report["models"].items():
        rows.append(TITLES[key] + ":")
        for a in segs:
            top = ", ".join(f"{x['label']} ({x['score']:.2f})" for x in a["top"][:3])
            rows.append(f"Segment {a['start']:.1f}-{a['end']:.1f}s: {top}")
    rows.extend(
        f"Keyframe at {k['time']:.1f}s: {k.get('caption') or 'no caption'}; "
        f"detected objects: {k.get('objects', {})}"
        for k in report["keyframes"]
    )
    rows.append(
        "Potential visual transitions: "
        + ", ".join(f"{x:.1f}s" for x in report["scene_changes_sec"])
    )
    return "\n".join(rows)


def qwen_chat(system, user, max_tokens=128):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch, device = torch_device()
    m = (
        AutoModelForCausalLM.from_pretrained(
            HF_MODELS["qwen"],
            torch_dtype=torch.float16,
            low_cpu_mem_usage=True,
            **hfargs(),
        )
        .to(device)
        .eval()
    )
    tok = AutoTokenizer.from_pretrained(HF_MODELS["qwen"], **hfargs())
    try:
        text = tok.apply_chat_template(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            tokenize=False,
            add_generation_prompt=True,
        )
        inp = tok(text, return_tensors="pt", truncation=True, max_length=1536).to(
            device
        )
        with torch.inference_mode():
            out = m.generate(
                **inp,
                max_new_tokens=max_tokens,
                max_time=90.0,
                do_sample=False,
                pad_token_id=tok.eos_token_id,
            )
        return tok.decode(
            out[0, inp.input_ids.shape[1] :],
            skip_special_tokens=True,
        ).strip()
    finally:
        del m, tok
        release()


def analyze_video(path, opts, progress):
    start = time.monotonic()
    info = video_info(path)
    frames, times = sample_frames(path, opts["frames"], info)
    report = {
        "kind": "video",
        "info": info,
        "scene": [],
        "models": {},
        "warnings": [],
        "keyframes": [],
        "summary": "",
        "summary_method": "Evidence overview",
        "models_run": [],
    }

    def attempt(label, fn):
        try:
            return fn()
        except Exception as e:
            report["warnings"].append(f"{label}: {type(e).__name__}: {str(e)[:300]}")
            release()
            return None

    progress(12, "Sampled video frames")
    emb = None
    method = "Color-histogram continuity"
    if opts["clip"]:
        result = attempt("CLIP", lambda: clip_analysis(frames))
        if result is not None:
            emb, report["scene"] = result
            method = "CLIP cosine continuity"
            report["models_run"].append("CLIP")
    if emb is not None:
        sims, thr, bounds, keys = boundary_keyframes(emb, opts["keyframes"], method)
    else:
        sims, thr, bounds, keys = visual_baseline(frames, opts["keyframes"])
    report["continuity"] = {
        "method": method,
        "times": [round(x, 3) for x in times[1:]],
        "scores": sims,
        "threshold": thr,
    }
    report["scene_changes_sec"] = [round(times[i], 3) for i in bounds]
    report["keyframes"] = [
        {
            "index": i,
            "time": round(times[i], 2),
            "image": thumbnail(frames[i]),
            "caption": "",
            "objects": {},
        }
        for i in keys
    ]
    progress(25, "Keyframes and visual continuity")
    selected = [frames[i] for i in keys]
    if opts["blip"]:
        rs = attempt("BLIP", lambda: caption_frames(selected))
        if rs is not None:
            report["models_run"].append("BLIP")
            for k, v in zip(report["keyframes"], rs):
                k["caption"] = v
    progress(39, "Caption stage complete")
    if opts["yolos"]:
        rs = attempt("YOLOS", lambda: detect_frames(selected))
        if rs is not None:
            report["models_run"].append("YOLOS")
            for k, v in zip(report["keyframes"], rs):
                k["objects"] = v
    progress(50, "Object detection stage complete")
    models = opts["models"]
    for mi, key in enumerate(models):

        def p(i, n):
            progress(
                50 + int(38 * (mi + i / n) / max(1, len(models))),
                f"{TITLES[key]} · segment {i}/{n}",
            )

        rs = attempt(TITLES[key], lambda: classify_video(path, info, key, opts["clips"], p))
        if rs is not None:
            report["models"][key] = rs
            report["models_run"].append(TITLES[key])
    progress(89, "Building evidence overview")
    captions = [x["caption"] for x in report["keyframes"] if x["caption"]]
    summary = (
        f"Sampled {len(frames)} frames from a {info['duration']:.1f}-second video. "
        f"{len(keys)} representative keyframes and {len(bounds)} potential visual "
        "transitions were identified."
    )
    if report["scene"]:
        summary += f" Highest CLIP scene match: {report['scene'][0]['label']}."
    if captions:
        summary += " Keyframe captions: " + "; ".join(captions) + "."
    if opts["qwen"]:
        response = attempt(
            "Qwen",
            lambda: qwen_chat(
                "You are a precise video analyst. Use only the supplied evidence. "
                "Model predictions are uncertain. Do not invent details, identify "
                "people, or infer intent. Give a short evidence-based summary.",
                evidence_text(report),
            ),
        )
        if response:
            summary = response
            report["summary_method"] = "Qwen · evidence-grounded"
            report["models_run"].append("Qwen")
    report["summary"] = summary
    report["analysis_seconds"] = round(time.monotonic() - start, 1)
    report["sampled_frames"] = len(frames)
    context = {"frames": frames, "times": times, "emb": emb, "options": opts}
    progress(100, "Analysis complete")
    return report, context


def ask_video(report, context, question, verify, progress):
    import numpy as np
    import torch.nn.functional as F
    from transformers import CLIPModel, CLIPProcessor

    if context["emb"] is None:
        raise ValueError(
            "CLIP analysis is required for question-based retrieval. "
            "Run analysis with CLIP enabled."
        )
    torch, device = torch_device()
    progress(10, "Retrieving relevant frames")
    m = CLIPModel.from_pretrained(HF_MODELS["clip"], **hfargs()).to(device).eval()
    p = CLIPProcessor.from_pretrained(HF_MODELS["clip"], **hfargs())
    try:
        with torch.inference_mode():
            q = m.get_text_features(
                **p(
                    text=[question],
                    return_tensors="pt",
                    padding=True,
                    truncation=True,
                ).to(device)
            )
            if not torch.is_tensor(q):
                q = q.pooler_output
            q = F.normalize(q, dim=-1).float().cpu().numpy()[0]
        scores = context["emb"] @ q
        ids = sorted(np.argsort(scores)[-min(3, len(scores)) :].tolist())
    finally:
        del m, p
        release()
    retrieved = [
        {
            "time": round(context["times"][i], 2),
            "image": thumbnail(context["frames"][i]),
            "caption": "",
            "objects": {},
        }
        for i in ids
    ]
    warnings = []
    progress(35, "Inspecting retrieved frames")
    if context["options"]["blip"]:
        try:
            for r, v in zip(
                retrieved, caption_frames([context["frames"][i] for i in ids])
            ):
                r["caption"] = v
        except Exception as e:
            warnings.append("Caption inspection: " + str(e)[:200])
    if context["options"]["yolos"]:
        try:
            for r, v in zip(
                retrieved, detect_frames([context["frames"][i] for i in ids])
            ):
                r["objects"] = v
        except Exception as e:
            warnings.append("Object inspection: " + str(e)[:200])
    evidence = (
        evidence_text(report)
        + "\nRetrieved: "
        + str([{k: v for k, v in r.items() if k != "image"} for r in retrieved])
    )
    progress(65, "Generating evidence-based answer")
    answer = qwen_chat(
        "Answer only from evidence. State uncertainty or insufficient evidence. "
        "Do not claim identity, intent, or precise operational details of "
        "real-world violent attacks. Keep the answer concise.",
        evidence + "\nQuestion: " + question,
    )
    verification = None
    if verify:
        progress(88, "Verifying answer against evidence")
        try:
            verification = qwen_chat(
                "Check whether the answer is supported by the evidence. Reply "
                "SUPPORTED, PARTIAL or UNSUPPORTED with one short reason.",
                evidence + "\nQuestion: " + question + "\nAnswer: " + answer,
                max_tokens=60,
            )
        except Exception as e:
            warnings.append("Verification unavailable: " + str(e)[:200])
    return {
        "question": question,
        "answer": answer,
        "verification": verification,
        "retrieved": retrieved,
        "warnings": warnings,
    }
