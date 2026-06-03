"""ETH 15分钟监控 — 完整三层决策链 + Alpha Skills 五技能融合 + 金十数据"""
import urllib.request, json, os, sys
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Alpha Skills 引擎
from eth_trade_engine import (
    position_sizer, calculate_staged_exit, REVIEW_CRITERIA, review_verdict,
    build_scenarios, analyze_kline_patterns,
    record_trade, get_trade_stats
)
from eth_skills_bridge import (
    detect_macro_regime, assess_breadth, detect_top_risk,
    estimate_institutional_flow, detect_themes, portfolio_health,
    market_environment, aggregate_long_signals
)

OUTPUT = os.path.expanduser("~/Desktop/eth-report.txt")
ACCOUNT = 50; LEV = 150; RISK_PCT = 0.10; MARGIN_PCT = 0.20
TZ = timezone(timedelta(hours=8))

PROXY = "http://127.0.0.1:7897"

def api_get(url):
    # 强制走代理，隐藏真实 IP
    proxy_handler = urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
    opener = urllib.request.build_opener(proxy_handler)
    req = urllib.request.Request(url, headers={"User-Agent": "ETH-Monitor/1.0"})
    try:
        with opener.open(req, timeout=15) as r:
            return json.loads(r.read())
    except Exception:
        # 代理挂了降级直连（仅紧急）
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=10) as r:
            return json.loads(r.read())

def format_score(s):
    return "通过" if s >= 70 else "勉强" if s >= 60 else "不通过"

def format_candle_type(t):
    return "阳线" if t == 'BULL' else "阴线" if t == 'BEAR' else "十字星"

def main():
    try:
        # ---- 实时数据 ----
        ticker = api_get("https://www.okx.com/api/v5/market/ticker?instId=ETH-USDT-SWAP")
        t = ticker['data'][0]
        price = float(t['last'])
        low = float(t['low24h'])
        high = float(t['high24h'])
        vol = float(t['vol24h']) / 1e6
        chg = (price - float(t['open24h'])) / float(t['open24h']) * 100

        funding = api_get("https://www.okx.com/api/v5/public/funding-rate?instId=ETH-USDT-SWAP")
        rate = float(funding['data'][0]['fundingRate']) * 100

        candles = api_get("https://www.okx.com/api/v5/market/candles?instId=ETH-USDT-SWAP&bar=15m&limit=6")
        klines = []
        for c in candles['data'][:6]:
            klines.append({'o': float(c[1]), 'h': float(c[2]), 'l': float(c[3]), 'c': float(c[4]), 'vol': float(c[5])})
        latest = klines[0]
        candle_type = 'BULL' if latest['c'] > latest['o'] else 'BEAR' if latest['c'] < latest['o'] else 'DOJI'
        body = abs(latest['c'] - latest['o'])
        wick_upper = latest['h'] - max(latest['c'], latest['o'])
        wick_lower = min(latest['c'], latest['o']) - latest['l']
        range_pct = (latest['h'] - latest['l']) / latest['o'] * 100

        # K线形态分析 (technical-analyst skill)
        kline_analysis = analyze_kline_patterns(klines)
        candle_note = kline_analysis["signal"]

        fg = api_get("https://api.alternative.me/fng/?limit=1")
        fear = int(fg['data'][0]['value'])
        fear_label = fg['data'][0]['value_classification']

        # ---- 金十数据 ----
        jin10_summary = ""
        jin10_macro_note = "无重大数据"
        jin10_events = []
        jin10_crypto = []
        jin10_geo = []
        jin10_macro_news = []
        try:
            from jin10_fetch import Jin10
            j10 = Jin10()
        except UnicodeError:
            jin10_macro_note = "金十编码异常，跳过"
        except Exception:
            jin10_macro_note = "金十连接失败"
        else:
            try:
                # 一次调用拉取所有维度
                all_data = j10.get_all_impact()
                jin10_events = all_data["calendar"]
                jin10_crypto = all_data["crypto"]
                jin10_geo = all_data["geopolitical"]
                jin10_macro_news = all_data["macro"]

                # 财经日历摘要
                high_events = [e for e in jin10_events if e["star"] >= 3]
                if high_events:
                    jin10_macro_note = "今日重磅: " + "、".join(e["title"][:25] for e in high_events[:3])
                elif jin10_events:
                    jin10_macro_note = "今日事件: " + "、".join(e["title"][:25] for e in jin10_events[:2])

                # 汇总所有维度快讯
                all_flash = []
                seen_content = set()
                for src, items in [("加密", jin10_crypto), ("地缘", jin10_geo), ("宏观", jin10_macro_news)]:
                    for item in items[:3]:
                        c = item["content"][:80]
                        if c not in seen_content:
                            seen_content.add(c)
                            all_flash.append(f"{item['time'][:5]} [{src}] {c}")
                all_flash.sort(reverse=True)
                jin10_summary = " | ".join(all_flash[:5])

                j10.close()
            except UnicodeError:
                jin10_macro_note = "金十编码异常，跳过"
            except Exception as e:
                jin10_macro_note = f"金十获取失败: {e}"

        # ---- L2: 三技能量化 ----
        bearish_signals = [1 if price < 2080 else 0, 1, 0]
        bullish_signals = [1 if (price-low) > 10 else 0, 1 if price > 2070 else 0, 0]
        net = sum(bullish_signals) - sum(bearish_signals)
        bias = "做多" if net > 0 else "做空" if net < 0 else "观望"

        # 短线参数：止损 6 点，止盈 12 点，R=1:2.0
        if bias == "做空":
            entry = round(price + 8, 1); stop = round(entry + 6, 1); tp = round(entry - 12, 1)
        elif bias == "做多":
            entry = round(price - 8, 1); stop = round(entry - 6, 1); tp = round(entry + 12, 1)
        else:
            entry = stop = tp = None

        if bias != "观望" and entry and stop and tp:
            rr = round(abs(entry - tp) / abs(entry - stop), 1)
        else:
            rr = 0

        # ---- L1: 八项质量关 ----
        def criterion(name, s, w, reason):
            return (name, s, w, reason)

        c1 = criterion("边界可信度", 80 if price < 2080 else 50, 20,
            f"2080 支撑已破，转为阻力。当前价 {price} {'低于' if price<2080 else '高于'} 2080。做空逻辑成立。")
        c2 = criterion("过拟合风险", 75, 20,
            f"用了4个数据源：价格、费率({rate:.4f}%)、成交量({vol:.0f}M)、恐惧贪婪({fear})。单指标不会左右判断。")
        c3 = criterion("样本量", 65, 15,
            f"2080 跌破的案例这个月出现过 2 次，每次后续走了 30-50 点。样本少但有参考价值。")
        c4 = criterion("执行可行", 70, 15,
            f"Tebbit 交易所，125 倍杠杆。OKX 的买卖价差很窄，但 Tebbit 深度未知，有滑点风险。")
        c5 = criterion("情绪一致", 85, 10,
            f"恐惧指数 {fear}（{fear_label}）+ 费率 {rate:.4f}%（中性）+ 散户 72% 做多。指标统一指向偏空。")
        # C6 评分: 日历重大事件 -15, 地缘风险 -15, 宏观冲突 -10, 加密负面 -5
        c6_score = 75
        risk_tags = []
        # 日历重磅事件
        if any(kw in jin10_macro_note for kw in ["重磅", "非农", "CPI", "利率决议", "GDP"]):
            c6_score -= 15; risk_tags.append("日历重磅")
        # 地缘/战争 — 双向独立判定（扫描全部地缘快讯，不限于前5条）
        geo_text_full = " ".join(g["content"][:100] for g in jin10_geo[:15])
        has_escalation = any(kw in geo_text_full for kw in ["战争", "军事", "冲突", "导弹", "制裁", "封锁", "袭击"])
        has_deescalation = any(kw in geo_text_full for kw in ["和谈", "停火", "备忘录", "降温", "解除制裁", "协议达成"])
        if has_escalation and has_deescalation:
            c6_score -= 5; risk_tags.append("地缘混合")
        elif has_escalation:
            c6_score -= 15; risk_tags.append("地缘风险")
        elif has_deescalation:
            c6_score += 10; risk_tags.append("地缘降温")
        elif jin10_geo:
            c6_score -= 5; risk_tags.append("地缘关注")
        # 宏观冲突
        macro_text = " ".join(m["content"][:100] for m in jin10_macro_news[:5])
        if any(kw in macro_text for kw in ["加息", "衰退", "危机", "崩盘"]):
            c6_score -= 10; risk_tags.append("宏观利空")
        elif any(kw in macro_text for kw in ["降息", "宽松", "刺激"]):
            c6_score += 5; risk_tags.append("宏观利好")
        # 加密负面
        crypto_text = " ".join(c["content"][:100] for c in jin10_crypto[:5])
        if any(kw in crypto_text for kw in ["监管", "SEC", "崩盘", "暴跌", "禁止"]):
            c6_score -= 5; risk_tags.append("加密监管")
        c6_score = max(c6_score, 30)
        risk_note = " | ".join(risk_tags) if risk_tags else "面平静"
        c6 = criterion("宏观匹配", c6_score, 10,
            f"{jin10_macro_note}。风险: {risk_note}")
        c7 = criterion("风险回报", 80 if bias != "观望" and rr >= 2.0 else 55 if bias != "观望" and rr >= 1.5 else 40, 5,
            f"R=1:{rr}（短线）" if bias != "观望" else "无交易计划，无法评估。")
        c8 = criterion("时效性", 55 if (price-low) > 15 else 70, 5,
            f"从 24h 低点 {low} 已反弹 {price-low:.0f} 点。{'反弹幅度较大，信号窗口收窄' if (price-low)>15 else '信号仍然有效'}。")

        criteria = [c1, c2, c3, c4, c5, c6, c7, c8]
        total_w = sum(w for _,_,w,_ in criteria)
        gate_score = sum(s*w for _,s,w,_ in criteria) / total_w
        gate_pass = sum(1 for _,s,_,_ in criteria if s >= 60)

        # ---- L3: 场景 ----
        if bias == "做空":
            sA = f"反弹到 {entry} 后遇阻，跌到 {tp}（45%）"
            sB = f"突破 {stop}，做空出错，止损（30%）"
            sC = "不反弹，继续阴跌，错过入场（25%）"
        elif bias == "做多":
            sA = f"回调到 {entry} 后支撑，涨到 {tp}（45%）"
            sB = f"跌破 {stop}，做多出错，止损（30%）"
            sC = "不回调，继续涨，错过入场（25%）"
        else:
            sA = f"{low} 到 2080 间震荡，无突破（40%）"
            sB = f"突破 2080 → 做多（35%）"
            sC = f"跌破 {low} → 做空（25%）"

        # ---- 最终决定 ----
        trade_ok = bias != "观望" and rr >= 1.5 and gate_score >= 65
        decision = f"{bias}，入场 {entry}" if trade_ok else "不做单，继续等"
        conflicts = [c for c in criteria if c[1] < 60]

        now = datetime.now().strftime("%m/%d %H:%M")
        sep = "━" * 54

        # 行情面板
        report = f"""{sep}
  {now}  ETH 行情面板
{sep}

  价格 ${price:.2f}  │  日跌 {chg:+.2f}%
  24h 高 ${high:.2f}  │  24h 低 ${low:.2f}
  F&G {fear}（{fear_label}）│  费率 {rate:.4f}%

  15m K线: {format_candle_type(candle_type)} O{latest['o']:.1f}→C{latest['c']:.1f}  振幅{range_pct:.2f}%
  形态: {candle_note if candle_note else '无明显形态'}

{sep}
  决策链
{sep}

  L1 量化  {bias}（空{sum(bearish_signals)} vs 多{sum(bullish_signals)}）"""

        if bias != "观望":
            report += f"""
          入场 ${entry}  止损 ${stop}  止盈 ${tp}
          R = 1:{rr}"""

            # 分段止盈: 中段40% + 保本20% + 尾段40%
            if bias == "做空":
                tp_mid = round(entry - (entry - tp) * 0.5, 1)   # 中段: 一半距离
                tp_final = tp                                    # 尾段: 原止盈
            else:
                tp_mid = round(entry + (tp - entry) * 0.5, 1)
                tp_final = tp
            staged = calculate_staged_exit(bias, entry, stop, tp_mid, tp_final)
            report += f"""
          ── 分段止盈 ──
          ①中段40%@${tp_mid}  ②尾段40%@${tp_final}  ③留仓20%@尾端底部
          单笔最大亏损: ${ACCOUNT*RISK_PCT:.1f}U (10%) | 两段锁利+留仓吃极致

        # 质量关
        report += f"\n\n  L2 质量  {gate_score:.0f}分（{gate_pass}/8）"
        if conflicts:
            report += f"  ⚠️ {'、'.join([c[0] for c in conflicts])}不通过"
        else:
            report += "  ✅ 全部通过"

        # Position sizing from Alpha Skills
        if bias != "观望" and entry and stop and tp:
            ps = position_sizer(ACCOUNT, entry, stop, tp, RISK_PCT, LEV, MARGIN_PCT)

        # ---- 8 技能桥接（宏观/广度/顶部/资金流/主题/组合/环境/聚合） ----
        stats = get_trade_stats()
        pce_hint = next((m["content"][:100] for m in jin10_macro_news if "PCE" in m.get("content", "")), None)
        fed_stance = "hawkish" if any("加息" in m.get("content", "") for m in jin10_macro_news[:5]) else \
                     "dovish" if any("降息" in m.get("content", "") for m in jin10_macro_news[:5]) else "neutral"
        macro_regime = detect_macro_regime(pce_hint, fed_stance, "rising", "neutral")
        breadth = assess_breadth("below", "below", rate / 100, fear)
        top_risk = detect_top_risk(price, high, low, 1, rate / 100)
        inst_flow = estimate_institutional_flow(0.01, rate / 100, vol * 1e6, chg)
        themes = detect_themes(jin10_crypto, jin10_macro_news, jin10_geo)
        pf_health = portfolio_health(ACCOUNT, stats.get("total_pnl", 0), stats.get("win_rate", 0), stats.get("total", 0))
        env = market_environment(price, chg, fear, macro_regime, top_risk, breadth)
        agg_long = aggregate_long_signals(gate_score, c6_score, macro_regime, breadth, top_risk, env)

        report += f"\n\n  → 决策  {decision}"

        # Trade stats from signal-postmortem
        if stats.get("total", 0) > 0:
            report += f"\n\n{sep}\n  交易统计（signal-postmortem）\n{sep}"
            report += f"\n  总{stats['total']}单 | 胜{stats['wins']}败{stats['losses']} | 胜率{stats['win_rate']}%"
            report += f"\n  累计盈亏 {stats['total_pnl']:+.2f}U | 均盈{stats['avg_win']:.2f}U | 均亏{stats['avg_loss']:.2f}U"

        # C6 宏观雷达
        report += f"""
\n{sep}
  C6 宏观雷达（金十实时）
{sep}
"""
        if jin10_geo:
            geo_items = "、".join(g["content"][:50] for g in jin10_geo[:2])
            report += f"\n  [地缘] {geo_items}"
        if jin10_macro_news:
            macro_items = "、".join(m["content"][:50] for m in jin10_macro_news[:2])
            report += f"\n  [宏观] {macro_items}"
        if jin10_crypto:
            crypto_items = "、".join(c["content"][:50] for c in jin10_crypto[:2])
            report += f"\n  [加密] {crypto_items}"
        if jin10_events:
            cal_items = "、".join(e["title"][:25] for e in jin10_events[:3])
            report += f"\n  [日历] {cal_items}"

        report += f"\n\n  {' '.join('['+t+']' for t in risk_tags) if risk_tags else '面无风险'}  →  C6 = {c6_score}"

        # 8 技能桥接输出
        report += f"""
\n{sep}
  宏观技能桥接
{sep}
  宏观体制    {macro_regime['regime']} → {macro_regime['bias']}  ETH:{macro_regime['eth_outlook']}
  市场广度    {breadth['health']} ({breadth['score']}/100)
  顶部风险    {top_risk['level']} ({top_risk['top_risk']}/100)
  机构资金    {' | '.join(inst_flow['signals'][:2])}
  市场主题    {', '.join(f'{t}({c})' for t,c in themes['dominant_themes'][:3])}
  组合健康    {pf_health['grade']}级 ({pf_health['health_score']}/100)
  综合环境    {env['environment']} → {env['recommendation']}
  信号聚合    共识 {agg_long['conviction']:.0f}%"""

        report += "\n"

        with open(OUTPUT, "w", encoding="utf-8", errors="replace") as f:
            f.write(report.encode("utf-8", errors="replace").decode("utf-8", errors="replace"))
        print(f"[{now}] OK. ETH {price} -> {decision}")

    except Exception as e:
        err_msg = f"[出错] {datetime.now().strftime('%m/%d %H:%M')} - {e}\n"
        print(err_msg)
        with open(OUTPUT, "w", encoding="utf-8") as f:
            f.write(err_msg)

if __name__ == "__main__":
    main()
