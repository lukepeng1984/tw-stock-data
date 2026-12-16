"""每天從期交所 OpenAPI(官方開放資料)抓三大法人未平倉,存進 data/oi_hist.json。
OpenAPI 只提供最近一個交易日,所以要每天記錄,儀表板才能算「增減」。"""
import json, os, urllib.request

BASE = "https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTraders"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "oi_hist.json")
NAME = {"外資及陸資": "foreign", "投信": "trust", "自營商": "dealer"}


def jget(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "tw-stock-data", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def num(v):
    return int(str(v).replace(",", ""))


def main():
    f = jget("DetailsOfFuturesContractsBytheDate")
    o = jget("DetailsOfCallsAndPutsBytheDate")
    rec = {"fut": {}, "fut_ls": {}}
    for r in f:
        if r.get("ContractCode") == "臺股期貨" and r.get("Item") in NAME:
            k = NAME[r["Item"]]
            rec["d"] = str(r["Date"])
            rec["fut"][k] = num(r["OpenInterest(Net)"])
            rec["fut_ls"][k] = [num(r["OpenInterest(Long)"]), num(r["OpenInterest(Short)"])]
    for r in o:
        if r.get("ContractCode") == "臺指選擇權" and r.get("Item") == "外資及陸資":
            cp = str(r.get("CallPut", "")).lower()
            if cp in ("call", "put"):
                rec[cp] = num(r["OpenInterest(Net)"])
    if len(rec["fut"]) < 3 or "call" not in rec or "put" not in rec or "d" not in rec:
        raise SystemExit("OpenAPI 資料不完整,這次不寫入")
    try:
        with open(OUT, encoding="utf-8") as fh:
            hist = json.load(fh)
    except FileNotFoundError:
        hist = []
    hist = [h for h in hist if h.get("d") != rec["d"]] + [rec]
    hist.sort(key=lambda h: h["d"])
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(h, ensure_ascii=False) for h in hist) + "\n]\n")  # 一天一行,方便看差異
    print("已記錄", rec["d"], rec)


if __name__ == "__main__":
    main()
