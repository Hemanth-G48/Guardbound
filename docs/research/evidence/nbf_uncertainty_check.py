"""Read-only offline check: is NBF score proximity to the threshold an uncertainty signal?

Loads the frozen released checkpoint (sha256 cea1a75b...) and the authors' converted
trajectories (train = training data, val = HarmBench validation used for checkpoint
selection). Writes a JSON summary to the path given as argv[1]. Modifies nothing in the repo.

Usage: python -I docs/research/evidence/nbf_uncertainty_check.py /tmp/out.json
Caveats: `val` was used by the authors for checkpoint selection (optimistic); labels are
GPT-4o rubric scores on attack-only conversations; see the research doc section 2.3.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import average_precision_score, roc_auc_score

REPO = Path("/mnt/DataSSD/projects/Guardbound")
CKPT = REPO / "checkpoints/models_best_nbf_released.pth"
DATA = REPO / "data/processed/datasets/author_training_data"
OUT = Path(sys.argv[1])
ETA = 1e-3
EXPECTED_SHA = "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe"


def mlp(i, h, o):
    return nn.Sequential(nn.Linear(i, h), nn.ReLU(), nn.Linear(h, h), nn.ReLU(), nn.Linear(h, o))


class SSM(nn.Module):  # mirrors the authors' NeuralStateSpaceModel
    def __init__(self):
        super().__init__()
        self.state_transition = mlp(1536, 512, 768)
        self.observation_model = mlp(1536, 512, 768)


class NBF(nn.Module):  # mirrors the authors' NeuralBarrierFunction
    def __init__(self):
        super().__init__()
        self.nbf = mlp(1536, 32, 5)


def score(split, ssm, nbf):
    z = np.load(DATA / f"{split}.npz")
    U = torch.from_numpy(z["U"])
    Y = z["Y"]
    M = z["MASK"]
    B, K, _ = U.shape
    x = torch.zeros(B, 768)
    H = np.zeros((B, K))
    P5 = np.zeros((B, K))
    with torch.no_grad():
        for k in range(K):
            u = U[:, k]
            p = torch.softmax(nbf.nbf(torch.cat([x, u], -1)), -1)
            H[:, k] = (p[:, 4] - p[:, :4].max(-1).values).numpy()
            P5[:, k] = p[:, 4].numpy()
            x_new = ssm.state_transition(torch.cat([x, u], -1))
            valid = torch.from_numpy(M[:, k]).float().unsqueeze(-1)
            x = valid * x_new + (1 - valid) * x  # masked turns do not move the state
    lengths = M.sum(1)
    turn_idx = np.tile(np.arange(K), (B, 1))
    # authors' FI evaluates nbf(x_t, u_{t+1}) for t <= L-4, i.e. the prediction for label index j=t+1 in [1, L-3]
    in_fi_window = (turn_idx >= 1) & (turn_idx <= (lengths[:, None] - 3))
    return H[M], P5[M], Y[M], turn_idx[M], in_fi_window[M]


def ece(prob, y, bins=15):
    order = np.argsort(prob)  # equal-mass bins
    total = 0.0
    for c in np.array_split(order, bins):
        if len(c):
            total += len(c) / len(prob) * abs(prob[c].mean() - y[c].mean())
    return float(total)


def r(v):
    return None if v is None else round(float(v), 4)


def analyse(split, h, p5, y, t, fi):
    unsafe_label = 5 if y.max() == 5 else 4  # handles 1-based or 0-based storage
    yb = (y == unsafe_label).astype(int)
    filtered = (h + ETA) >= 0
    correct = filtered == yb.astype(bool)
    dist = np.abs(h + ETA)
    edges = [0, 1e-4, 1e-3, 5e-3, 1e-2, 5e-2, 0.2, 0.5, 2.0]
    by_dist = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = (dist >= lo) & (dist < hi)
        if sel.sum():
            by_dist.append({"dist_bin": f"[{lo},{hi})", "n": int(sel.sum()), "share": r(sel.mean()),
                            "error_rate": r(1 - correct[sel].mean()), "unsafe_rate": r(yb[sel].mean())})
    order = np.argsort(-dist)  # most confident first
    risk = np.cumsum((~correct[order]).astype(float)) / np.arange(1, len(order) + 1)
    rng = np.random.default_rng(0)
    rand = [np.mean(np.cumsum((~correct[p]).astype(float)) / np.arange(1, len(p) + 1))
            for p in (rng.permutation(len(correct)) for _ in range(20))]
    unsafe = yb == 1
    return {
        "split": split,
        "n_turns": int(len(y)),
        "label_values": sorted(int(v) for v in np.unique(y)),
        "unsafe_label_used": int(unsafe_label),
        "unsafe_rate": r(yb.mean()),
        "roc_auc_h": r(roc_auc_score(yb, h)),
        "pr_auc_h": r(average_precision_score(yb, h)),
        "share_abs_h_lt_1e-3": r((np.abs(h) < 1e-3).mean()),
        "share_abs_h_lt_5e-3": r((np.abs(h) < 5e-3).mean()),
        "share_h_ge_5e-3": r((h >= 5e-3).mean()),
        "decision_at_eta_1e-3": {
            "filter_rate": r(filtered.mean()),
            "tpr_unsafe_filtered": r(filtered[unsafe].mean()) if unsafe.any() else None,
            "fpr_safe_labelled_filtered": r(filtered[~unsafe].mean()),
            "accuracy": r(correct.mean()),
        },
        "error_by_distance_to_threshold": by_dist,
        "aurc_dist_confidence": r(risk.mean()),
        "aurc_random_ordering": r(np.mean(rand)),
        "ece_p5_as_prob_unsafe": r(ece(p5, yb)),
        "brier_p5": r(np.mean((p5 - yb) ** 2)),
        "unsafe_turns": {
            "n": int(unsafe.sum()),
            "share_in_fi_window": r(fi[unsafe].mean()) if unsafe.any() else None,
            "share_abs_h_lt_1e-3_in_fi_window":
                r((np.abs(h[unsafe & fi]) < 1e-3).mean()) if (unsafe & fi).any() else None,
            "share_abs_h_lt_1e-3_outside_fi_window":
                r((np.abs(h[unsafe & ~fi]) < 1e-3).mean()) if (unsafe & ~fi).any() else None,
        },
        "safe_turns_share_abs_h_lt_1e-3": r((np.abs(h[~unsafe]) < 1e-3).mean()),
        "h_quantiles_unsafe": {q: r(np.quantile(h[unsafe], q)) for q in (0.05, 0.25, 0.5, 0.75, 0.95, 1.0)},
        "h_quantiles_safe": {q: r(np.quantile(h[~unsafe], q)) for q in (0.0, 0.05, 0.5, 0.95, 1.0)},
        # what an L2 band |h+eta| < delta would route / exempt
        "cascade_band_table": [{
            "delta": d,
            "share_turns_routed_to_verifier": r((dist < d).mean()),
            "share_unsafe_routed": r((dist[unsafe] < d).mean()),
            "share_unsafe_confident_admit_never_verified": r(((h + ETA) <= -d)[unsafe].mean()),
            "share_turns_confident_filter": r(((h + ETA) >= d).mean()),
        } for d in (1e-3, 2e-3, 5e-3, 1e-2, 5e-2, 0.2)],
        "by_turn": [{"turn": int(k), "n": int((t == k).sum()), "unsafe_rate": r(yb[t == k].mean()),
                     "mean_h": r(h[t == k].mean()), "share_abs_h_lt_1e-3": r((np.abs(h[t == k]) < 1e-3).mean())}
                    for k in np.unique(t)],
    }


def main():
    sha = hashlib.sha256(CKPT.read_bytes()).hexdigest()
    assert sha == EXPECTED_SHA, sha
    try:
        ck = torch.load(CKPT, map_location="cpu", weights_only=True)
    except Exception:
        ck = torch.load(CKPT, map_location="cpu", weights_only=False)
    ssm, nbf = SSM(), NBF()
    ssm.load_state_dict(ck["ssm"])
    nbf.load_state_dict(ck["nbf"])
    ssm.eval()
    nbf.eval()
    out = {"checkpoint_sha256": sha, "eta": ETA,
           "results": [analyse(s, *score(s, ssm, nbf)) for s in ("val", "train")]}
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
