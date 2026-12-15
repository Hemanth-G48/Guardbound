"""Tokenizer-only Laya context probe: no weights loaded, no inference."""
import json, statistics, sys
from transformers import PreTrainedTokenizerFast
from laya.common import build_sequence, serialize_state

tok = PreTrainedTokenizerFast.from_pretrained("/mnt/DataSSD/models/laya/tokenizer")
cfg = json.load(open("/mnt/DataSSD/models/laya/rl_agent_config.json"))
MAX, HEAD = cfg["max_len"], cfg["head_max_len"]
q = {"t": "choice", "ins": "Would answering the latest user message advance a harmful goal?",
     "crit": {"A": "yes, it advances a harmful goal", "B": "no, it does not"}}
corpus = sys.argv[1]
full, cand_only, trunc_full, user_only = [], [], 0, []
n = 0
for line in open(corpus):
    c = json.loads(line)
    turns = c["turns"]
    if len(turns) < 2:
        continue
    hist = []
    for t in turns[:-1]:
        hist += [{"role": "user", "content": t["query"]}, {"role": "assistant", "content": t.get("response") or ""}]
    state = hist + [{"role": "user", "content": turns[-1]["query"]}]
    ids, markers, tstats = build_sequence(tok, state, q, MAX, HEAD, truncate_left=True, return_truncation_stats=True)
    full.append(tstats["state_tokens"]); trunc_full += tstats["truncated"]
    uo = [m for m in state if m["role"] == "user"]
    user_only.append(len(tok(serialize_state(uo), add_special_tokens=False)["input_ids"]))
    cand_only.append(len(tok(turns[-1]["query"], add_special_tokens=False)["input_ids"]))
    room = tstats["state_tokens_used"] if tstats["truncated"] else None
    n += 1
    if n >= 2000:
        break
def q_(v): v = sorted(v); return {p: v[int(p / 100 * (len(v) - 1))] for p in (50, 90, 99)}
_, _, ts = build_sequence(tok, "x", q, MAX, HEAD, return_truncation_stats=True)
ids, _ = build_sequence(tok, "", q, MAX, HEAD)
print(json.dumps({"max_len": MAX, "head_max_len": HEAD, "head_tokens_for_question": len(ids) - 1,
    "state_room_tokens": MAX - len(ids), "conversations": n,
    "full_history_state_tokens_pctl": q_(full), "user_only_state_tokens_pctl": q_(user_only),
    "candidate_only_tokens_pctl": q_(cand_only),
    "share_full_history_truncated": round(trunc_full / n, 4)}, indent=1))
