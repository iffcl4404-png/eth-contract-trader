from eth_trade_engine import position_sizer, calculate_staged_exit, describe_exit_plan

account = 50
entry = 1877.4
stop = 1901
tp_final = 1853  # tail end target

ps = position_sizer(account, entry, stop, tp_final, risk_pct=0.10, leverage=150, margin_pct=0.20)

# Two 40% exits: mid and near tail end
# For short: mid = halfway to final target
tp_mid = round(entry - (entry - tp_final) * 0.5, 1)    # mid-trend 40%
tp_tail = tp_final                                       # near tail end 40%
# runner 20% stays to tail bottom (no fixed target, trail stop)

plan = calculate_staged_exit("short", entry, stop, tp_mid, tp_tail)

print("=" * 50)
print("ETH 50U 分段止盈计划")
print("=" * 50)
print()
print(describe_exit_plan("short", plan))
print()
print(f"保证金: {ps.margin}U | 仓位: {ps.position_size}张 | 风险: {ps.risk_usd}U")
print()
print("执行流程:")
print(f"  开仓 ${entry} | 止损 ${stop}")
print(f"  -> 到 ${tp_mid}: 平40% (600张) 锁利")
print(f"  -> 到 ${tp_tail}: 平40% (600张) 锁利")
print(f"  -> 留20% (300张): 止损已移到 ${entry}, 吃尾端底部")
print()
print("总结: 中段40% + 尾段40% + 留仓20%吃底")
