from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from engine import checkpoint, release, top_scores, torch_device

SK_T = 64
SK_DIM = 128
SK_DEPTH = 4
SK_HEADS = 4
SK_DROP = 0.2

UTD_ACTIONS = [
    "swipe_left",
    "swipe_right",
    "wave",
    "clap",
    "throw",
    "arm_cross",
    "basketball_shoot",
    "draw_x",
    "draw_circle_cw",
    "draw_circle_ccw",
    "draw_triangle",
    "bowling",
    "boxing",
    "baseball_swing",
    "tennis_swing",
    "arm_curl",
    "tennis_serve",
    "push",
    "knock",
    "catch",
    "pickup_throw",
    "jog",
    "walk",
    "sit2stand",
    "stand2sit",
    "lunge",
    "squat",
]


def normalize_skeleton(seq):
    seq = seq - seq[0, 0][None, None, :]
    torso = np.linalg.norm(seq[0, 2] - seq[0, 0]) + 1e-6
    return (seq / torso).astype(np.float32)


@lru_cache(maxsize=256)
def _interp_plan(n, T):
    t_old = np.linspace(0, 1, n)
    t_new = np.linspace(0, 1, T)
    left = np.clip(np.searchsorted(t_old, t_new, side="right") - 1, 0, n - 2)
    right = left + 1
    offset = (t_new - t_old[left])[:, None]
    span = (t_old[right] - t_old[left])[:, None]
    return left, right, offset, span


def resample_seq(seq, T):
    n = len(seq)
    if n == T:
        return seq.copy()
    if n == 1:
        return np.repeat(seq, T, axis=0).astype(np.float32)
    if n == 0:
        raise ValueError("Cannot resample an empty skeleton sequence")
    flat = seq.reshape(n, -1).astype(np.float64, copy=False)
    left, right, offset, span = _interp_plan(n, T)
    out = ((flat[right] - flat[left]) / span) * offset + flat[left]
    if T > 1:
        out[-1] = flat[-1]
    return out.reshape(T, *seq.shape[1:]).astype(np.float32)


def sk_features(x):
    return np.concatenate([x, np.diff(x, axis=0, prepend=x[:1])], -1).astype(np.float32)


class FactorizedSTBlock(nn.Module):
    def __init__(self, dim, heads, mlp_ratio=4, drop=0.1):
        super().__init__()
        self.n1 = nn.LayerNorm(dim)
        self.n2 = nn.LayerNorm(dim)
        self.n3 = nn.LayerNorm(dim)
        self.spatial = nn.MultiheadAttention(dim, heads, dropout=drop, batch_first=True)
        self.temporal = nn.MultiheadAttention(
            dim, heads, dropout=drop, batch_first=True
        )
        self.mlp = nn.Sequential(
            nn.Linear(dim, dim * mlp_ratio),
            nn.GELU(),
            nn.Dropout(drop),
            nn.Linear(dim * mlp_ratio, dim),
            nn.Dropout(drop),
        )

    def forward(self, x):
        B, T, N, D = x.shape
        h = self.n1(x).reshape(B * T, N, D)
        h, _ = self.spatial(h, h, h, need_weights=False)
        x = x + h.reshape(B, T, N, D)
        h = self.n2(x).permute(0, 2, 1, 3).reshape(B * N, T, D)
        h, _ = self.temporal(h, h, h, need_weights=False)
        x = x + h.reshape(B, N, T, D).permute(0, 2, 1, 3)
        return x + self.mlp(self.n3(x))


class SkeletonSTTransformer(nn.Module):
    def __init__(
        self,
        joints=20,
        frames=SK_T,
        in_ch=6,
        dim=SK_DIM,
        depth=SK_DEPTH,
        heads=SK_HEADS,
        n_classes=27,
        drop=SK_DROP,
    ):
        super().__init__()
        self.embed = nn.Linear(in_ch, dim)
        self.pos_s = nn.Parameter(torch.zeros(1, 1, joints, dim))
        self.pos_t = nn.Parameter(torch.zeros(1, frames, 1, dim))
        nn.init.trunc_normal_(self.pos_s, std=0.02)
        nn.init.trunc_normal_(self.pos_t, std=0.02)
        self.blocks = nn.ModuleList(
            [FactorizedSTBlock(dim, heads, drop=drop) for _ in range(depth)]
        )
        self.norm = nn.LayerNorm(dim)
        self.drop = nn.Dropout(drop)
        self.head = nn.Linear(dim, n_classes)

    def forward(self, x):
        T = x.shape[1]
        x = self.drop(self.embed(x) + self.pos_s + self.pos_t[:, :T])
        for blk in self.blocks:
            x = blk(x)
        return self.head(self.norm(x).mean(dim=(1, 2)))


def load_sequence(path):
    if Path(path).suffix.lower() == ".mat":
        from scipy.io import loadmat

        mat = loadmat(str(path))
        a = mat.get("d_skel")
        if a is None:
            a = next(
                (
                    v
                    for k, v in mat.items()
                    if not k.startswith("__")
                    and isinstance(v, np.ndarray)
                    and v.ndim == 3
                ),
                None,
            )
        if a is None:
            raise ValueError("No 3D skeleton array was found in the MAT file.")
        a = np.asarray(a, dtype=np.float32)
        if a.ndim == 3 and a.shape[:2] == (20, 3):
            a = a.transpose(2, 0, 1)
    else:
        a = np.load(path, allow_pickle=False)
    if a.ndim != 3 or a.shape[1:] != (20, 3) or len(a) == 0:
        raise ValueError(
            "Expected a Kinect sequence shaped (frames,20,3) or a MAT d_skel "
            "shaped (20,3,frames)."
        )
    if not np.isfinite(a).all():
        raise ValueError("Skeleton contains nonfinite values.")
    if np.linalg.norm(a[0, 2] - a[0, 0]) < 1e-6:
        raise ValueError("Invalid first-frame torso scale.")
    return np.asarray(a, dtype=np.float32)


def run(path, progress):
    file = checkpoint("skeleton")
    if file is None:
        raise FileNotFoundError(
            "Copy utd_mhad_sttransformer_optimized_v2.pt into checkpoints."
        )
    a = load_sequence(path)
    progress(20, "Normalizing and resampling 20-joint sequence")
    torch_mod, device = torch_device()
    from numpy.core.multiarray import _reconstruct

    safe = [
        _reconstruct,
        (_reconstruct, "numpy.core.multiarray._reconstruct"),
        (_reconstruct, "numpy._core.multiarray._reconstruct"),
        np.ndarray,
        np.dtype,
        type(np.dtype(np.float32)),
        type(np.dtype(np.float64)),
    ]
    with torch_mod.serialization.safe_globals(safe):
        ck = torch_mod.load(file, map_location="cpu", weights_only=True)
    names = list(ck.get("actions", UTD_ACTIONS))
    x = sk_features(resample_seq(normalize_skeleton(a), 64))
    x = (x - np.asarray(ck["mu"])) / np.asarray(ck["sd"])
    model = SkeletonSTTransformer(n_classes=len(names))
    model.load_state_dict(ck["state"], strict=True)
    del ck
    model = model.to(device).eval()
    progress(65, "Running factorized spatiotemporal transformer")
    try:
        with torch_mod.inference_mode():
            tensor = torch_mod.from_numpy(x.astype(np.float32)).unsqueeze(0).to(device)
            p = model(tensor).softmax(-1)[0].cpu()
        top = top_scores(p, names)
        return {
            "kind": "skeleton",
            "info": {
                "frames": len(a),
                "joints": 20,
                "coordinates": 3,
                "resampled_frames": 64,
            },
            "top": top,
            "summary": "Highest model prediction: "
            + top[0]["label"].replace("_", " ")
            + ".",
            "models_run": ["UTD-MHAD · ST-Transformer"],
            "warnings": [],
        }
    finally:
        del model
        release()
