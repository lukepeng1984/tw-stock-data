"""從期交所官方資料記錄三大法人未平倉,存進 data/oi_hist.json。
主要來源:期交所「資料開放」CSV 下載(盤後約數小時內就有當天資料)
備援來源:期交所 OpenAPI(次日清晨才更新)
兩者都是期交所官方公開資料,不需要任何金鑰。"""
import csv, io, json, os, urllib.request

CSV_BASE = "https://www.taifex.com.tw/data_gov/taifex_open_data.asp?data_name=MarketDataOfMajorInstitutionalTraders"
API_BASE = "https://openapi.taifex.com.tw/v1/MarketDataOfMajorInstitutionalTraders"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "oi_hist.json")
NAME = {"外資及陸資": "foreign", "投信": "trust", "自營商": "dealer"}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "tw-stock-data"})  # 誠實的程式身分,不假裝成瀏覽器
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8-sig")


def num(v):
    return int(str(v).replace(",", ""))


def from_csv():
    rows = {}
    for key in ("DetailsOfFuturesContractsBytheDate", "DetailsOfCallsAndPutsBytheDate"):
        t = list(csv.reader(io.StringIO(fetch(CSV_BASE + key))))
        h = t[0]
        rows[key] = [dict(zip(h, r)) for r in t[1:] if len(r) == len(h)]
    f = [dict(Date=r["日期"], ContractCode=r["商品名稱"], Item=r["身份別"], L=r["多方未平倉口數"], S=r["空方未平倉口數"],
              N=r["多空未平倉口數淨額"]) for r in rows["DetailsOfFuturesContractsBytheDate"]]
    o = [dict(ContractCode=r["商品名稱"], Item=r["身份別"], CallPut=r["買賣權別"], N=r["未平倉口數買賣淨額"])
         for r in rows["DetailsOfCallsAndPutsBytheDate"]]
    return f, o


def from_api():
    f = json.loads(fetch(API_BASE + "DetailsOfFuturesContractsBytheDate"))
    o = json.loads(fetch(API_BASE + "DetailsOfCallsAndPutsBytheDate"))
    f = [dict(Date=r["Date"], ContractCode=r["ContractCode"], Item=r["Item"], L=r["OpenInterest(Long)"], S=r["OpenInterest(Short)"],
              N=r["OpenInterest(Net)"]) for r in f]
    o = [dict(ContractCode=r["ContractCode"], Item=r["Item"], CallPut=r["CallPut"], N=r["OpenInterest(Net)"]) for r in o]
    return f, o


def build(f, o):
    rec = {"fut": {}, "fut_ls": {}}
    for r in f:
        if r["ContractCode"] == "臺股期貨" and r["Item"] in NAME:
            k = NAME[r["Item"]]
            rec["d"] = str(r["Date"])
            rec["fut"][k] = num(r["N"])
            rec["fut_ls"][k] = [num(r["L"]), num(r["S"])]
    for r in o:
        if r["ContractCode"] == "臺指選擇權" and r["Item"] == "外資及陸資":
            cp = str(r["CallPut"]).lower()
            if cp in ("call", "put"):
                rec[cp] = num(r["N"])
    if len(rec["fut"]) < 3 or "call" not in rec or "put" not in rec or "d" not in rec:
        raise ValueError("資料不完整")
    return rec


def main():
    rec, errs = None, []
    for name, fn in (("CSV", from_csv), ("OpenAPI", from_api)):
        try:
            rec = build(*fn())
            print("來源:", name)
            break
        except Exception as e:
            errs.append(f"{name}: {type(e).__name__} {str(e)[:80]}")
    if rec is None:
        raise SystemExit("兩個來源都失敗,這次不寫入:" + "; ".join(errs))
    try:
        with open(OUT, encoding="utf-8") as fh:
            hist = json.load(fh)
    except FileNotFoundError:
        hist = []
    if any(h.get("d") == rec["d"] and h == rec for h in hist):
        print("沒有新資料", rec["d"])
        return
    hist = [h for h in hist if h.get("d") != rec["d"]] + [rec]
    hist.sort(key=lambda h: h["d"])
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(h, ensure_ascii=False) for h in hist) + "\n]\n")  # 一天一行
    print("已記錄", rec["d"], rec)


if __name__ == "__main__":
    main()
