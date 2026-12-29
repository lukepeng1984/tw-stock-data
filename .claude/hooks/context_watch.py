#!/usr/bin/env python3
"""對話長度提醒。

由 .claude/settings.json 的 Stop / UserPromptSubmit hook 自動執行,讀取對話紀錄裡
API 回報的實際 token 數(不是估算),超過門檻就提醒換新對話。
手動查看目前狀況: python3 .claude/hooks/context_watch.py --report

門檻可用環境變數調整(單位 token): CONTEXT_WATCH_WARN、CONTEXT_WATCH_HIGH
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

STEP = 100_000  # 超過 HIGH 之後,每多這麼多 token 再提醒一次
MIN_REBUILD_WARN = 100_000  # 快取過期時,對話小於此值就不提醒

# 每百萬 token 的 API 牌價(美元): 輸入, 輸出, 快取讀取。2026-12 的價格。
# 快取寫入 = 輸入價 x1.25(5 分鐘) 或 x2(1 小時)。
PRICES = {
    "claude-opus-5-6": (4, 20, 0.20),
    "claude-opus-5-5": (4, 20, 0.20),
    "claude-sonnet-5-6": (2, 10, 0.10),
    "claude-sonnet-5-5": (2, 10, 0.10),
    "claude-fable-5-2": (8, 40, 0.20),
}


def env_int(name, default):
    try:
        return int(os.environ[name])
    except (KeyError, ValueError):
        return default


def price_of(model):
    return next((p for k, p in PRICES.items() if (model or "").startswith(k)), None)


def cost(u, model):
    p = price_of(model)
    if not p:
        return None
    write = u.get("cache_creation_input_tokens") or 0
    w1h = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    return (
        (u.get("input_tokens") or 0) * p[0]
        + (write - w1h) * p[0] * 1.25
        + w1h * p[0] * 2
        + (u.get("cache_read_input_tokens") or 0) * p[2]
        + (u.get("output_tokens") or 0) * p[1]
    ) / 1e6


def analyze(path):
    """回傳目前對話狀態;還沒有任何回應(或剛壓縮完)時 context 為 0。"""
    calls = {}  # 同一次 API 回應會寫成好幾行,用 message id 去重,否則會重複計算
    last = None
    ttl = 300
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
                last = None  # 壓縮後舊的長度已不算數
                continue
            if d.get("type") != "assistant" or d.get("isSidechain"):
                continue
            m = d.get("message") or {}
            u = m.get("usage")
            if not u or m.get("model") == "<synthetic>":
                continue
            calls[m.get("id")] = (u, m.get("model"))
            last = (u, m.get("model"), d.get("timestamp"))
            if (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens"):
                ttl = 3600
    costs = [cost(u, m) for u, m in calls.values()]
    s = {
        "context": 0,
        "model": None,
        "idle": 0,
        "ttl": ttl,
        "calls": len(calls),
        "cost": None if None in costs else sum(costs),
    }
    if last:
        u, s["model"], ts = last
        s["context"] = sum(
            u.get(k) or 0
            for k in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
                "output_tokens",
            )
        )
        if ts:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            s["idle"] = (datetime.now(timezone.utc) - t).total_seconds()
    return s


def level_of(context, warn, high):
    if context < warn:
        return 0
    if context < high:
        return 1
    return 2 + (context - high) // STEP


def k(n):
    return f"{n / 1000:.0f}k"


def describe(s, level):
    text = f"目前對話約 {k(s['context'])} tokens"
    p = price_of(s["model"])
    if p:
        text += (
            f",Claude 每呼叫一次模型光重讀歷史約 US${s['context'] * p[2] / 1e6:.3f}"
            "(API 牌價換算)"
        )
    if level >= 2:
        return "🔴 對話太長了," + text + "。建議現在請 Claude 寫交接摘要,再開新對話。"
    return "🟡 對話偏長," + text + "。這個主題告一段落就可以換新對話。"


def state_file(session_id):
    d = Path(tempfile.gettempdir()) / f"context-watch-{os.getuid() if hasattr(os, 'getuid') else 0}"
    d.mkdir(mode=0o700, exist_ok=True)
    return d / (re.sub(r"[^\w-]", "_", session_id or "unknown") + ".json")


def hook(payload):
    event = payload.get("hook_event_name")
    if not os.path.exists(payload["transcript_path"]):
        return None  # 新對話的第一句話,紀錄檔還沒建立
    s = analyze(payload["transcript_path"])
    if not s["context"]:
        return None
    level = level_of(
        s["context"],
        env_int("CONTEXT_WATCH_WARN", 200_000),
        env_int("CONTEXT_WATCH_HIGH", 350_000),
    )
    sf = state_file(payload.get("session_id"))
    try:
        state = json.loads(sf.read_text())
    except (OSError, ValueError):
        state = {}
    told = state.get(event, 0)
    if level != told:
        state[event] = level  # 變小(壓縮過)也要記,之後再變長才會重新提醒
        sf.write_text(json.dumps(state))

    msgs = []
    if level > told:
        msgs.append(describe(s, level))
    if (
        event == "UserPromptSubmit"
        and s["idle"] > s["ttl"]
        and s["context"] >= MIN_REBUILD_WARN
    ):
        msg = f"⏰ 閒置已超過快取時效({s['ttl'] // 60} 分鐘),這次會把約 {k(s['context'])} tokens 重新寫入快取"
        p = price_of(s["model"])
        if p:
            write = 2 if s["ttl"] == 3600 else 1.25
            msg += f",約 US${s['context'] * p[0] * write / 1e6:.2f}(API 牌價換算)"
        msgs.append(msg + "。若是新主題,開新對話比較省。")
    if not msgs:
        return None
    text = "\n".join(msgs)
    out = {"systemMessage": text}
    if event == "UserPromptSubmit":
        # 有些介面不會顯示 systemMessage,所以也請 Claude 在回覆裡轉達。
        out["hookSpecificOutput"] = {
            "hookEventName": event,
            "additionalContext": "本專案的對話長度提醒工具回報如下,使用者希望看到它;"
            "請照常完成工作,並在最後的回覆結尾轉達:\n" + text,
        }
    return out


def report():
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    files = sorted(base.glob("projects/*/*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not files:
        sys.exit("找不到對話紀錄")
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")  # 有的話就對準這個對話
    files = [f for f in files if f.stem == sid] or files
    s = analyze(files[-1])
    warn = env_int("CONTEXT_WATCH_WARN", 200_000)
    high = env_int("CONTEXT_WATCH_HIGH", 350_000)
    level = level_of(s["context"], warn, high)
    print(f"目前長度 : {s['context']:,} tokens  {'🟢🟡🔴'[min(level, 2)]}")
    print(f"提醒門檻 : 🟡 {warn:,} / 🔴 {high:,}")
    print(f"模型     : {s['model']}(已呼叫 {s['calls']} 次)")
    if s["cost"] is not None:
        print(f"累計     : 約 US${s['cost']:.2f}(API 牌價換算,不含子代理)")


def main():
    if "--report" in sys.argv:
        return report()
    try:
        out = hook(json.load(sys.stdin))
    except Exception as e:  # 提醒工具壞掉不能影響正常對話
        print(f"context_watch: {e!r}", file=sys.stderr)
        return
    if out:
        print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
