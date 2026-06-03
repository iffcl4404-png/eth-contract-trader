import urllib.request, json
p = urllib.request.ProxyHandler({"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"})
o = urllib.request.build_opener(p)
r = urllib.request.Request("https://www.okx.com/api/v5/market/books?instId=ETH-USDT-SWAP&sz=10", headers={"User-Agent": "Mozilla/5.0"})
d = json.loads(o.open(r, timeout=10).read())
asks = d["data"][0]["asks"][:10]
bids = d["data"][0]["bids"][:10]

# Calculate totals for depth
ask_total = 0
bid_total = 0

print("=== 卖盘 (SELL WALL) ===")
for a in reversed(asks):
    amt = float(a[1])
    ask_total += amt
    bar = "|" * int(amt / 50)
    print(f"  ${float(a[0]):,.2f}   {amt:>8,.0f}   {bar}")

print(f"  总卖: {ask_total:,.0f}")

print("\n=== 买盘 (BUY WALL) ===")
for b in bids:
    amt = float(b[1])
    bid_total += amt
    bar = "|" * int(amt / 50)
    print(f"  ${float(b[0]):,.2f}   {amt:>8,.0f}   {bar}")

print(f"  总买: {bid_total:,.0f}")
print(f"\n买/卖: {bid_total/ask_total:.1f}x" if ask_total > 0 else f"\n买: {bid_total:,.0f} | 卖: 0")
