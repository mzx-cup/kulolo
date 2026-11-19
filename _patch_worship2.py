
import io
p = r"D:\代码\phone-remote\scenario_worship_mode.py"
src = io.open(p, encoding="utf-8").read()

start = src.index("def _tpk_service_present(dev: Device) -> bool:")
end = src.index("# ── 主入口 ─")
new = '''def _tacs_service_ids(dev: Device) -> list[str]:
    """从 logcat 里抓 TACS 的 TPK 服务清单（每次派发/开关检查都会打全量）。

    返回 serviceId 列表；抓不到就返回空列表（只用于日志诊断，不作判定）。
    """
    try:
        out = dev.shell("logcat -d -t 4000")
    except Exception:
        return []
    import re as _re
    for line in reversed(out.splitlines()):
        if "not in [" in line:
            m = _re.search(r"not in \\[([^\\]]*)\\]", line)
            if m:
                return [x.strip() for x in m.group(1).split(",") if x.strip()]
        if "tpkConfigInfoList=[" in line:
            m = _re.search(r"tpkConfigInfoList=\\[([^\\]]*)\\]", line)
            if m:
                return [x.strip() for x in m.group(1).split(",") if x.strip()]
    return []


def _ensure_tacs_ready(dev: Device, r: Runner) -> bool:
    """确保 TACS 侧本卡的意图定义行 + TPK 服务注册都在，缺了就重建。

    为什么需要（2026-11-19 X6765 实测的完整根因链）：TACS 的两张表都会被云端
    清单整表替换，而云端清单不含本卡——
      · intent_definition_info 缺 AITIPS_Worship_Mode 行 → 派发时
        "handleCreateOrUpdateIntent: filter by intentDefinition" 直接丢弃；
      · TPK 服务注册表缺 serviceId=18808（com.transsion.atomicbrain.aitips.
        worship_mode）→ 定义行补回来了也过不了下一道
        "filter by service not found, intentId="（实测 tpkConfig=null /
        pendingTpk=null / widgetService=null 三查全空，卡片永不出）。
    自愈机制：pm clear com.transsion.atomiccore 会把 MMKV 版本标记一起清掉
    （SP_KEY_ASSETS_TPK_VERSION / SP_KEY_INTENT_DEFINITION_VERSION），TACS
    下次启动的 Lwq;->r() 就从 APK assets 整表重建两张表。实测服务数
    137 → 156、18808 回归，意图定义 result=0 → result=1。
    **清的是 atomiccore（TACS 渲染层），不是 atomicbrain**——频控计数
    （ability 15 总 3 次 / 43 三十天 2 次 / 21 间隔 7 天）存在 atomicbrain，
    不会因为自愈被重置，也不需要恢复出厂。
    云端随时可能再替换删表，所以每次触发前都做（约 15 秒，保证幂等可靠）。
    """
    before = _definition_present(dev)
    ids_before = _tacs_service_ids(dev)
    r.step(f"重建 TACS 侧本卡注册（意图定义={'有' if before else '缺'}，"
           f"TPK 服务 {'有' if '18808' in ids_before else '缺失/未知'}）")
    dev.shell(f"pm clear {TACS_PKG}")
    time.sleep(3.0)
    ok = False
    # 任意 content query 都会把 provider 进程拉起来（拉起即走启动重建）
    for _ in range(15):
        dev.shell(f'content query --uri "{DEF_CHECK_URI}{INTENT}"')
        time.sleep(2.0)
        if _definition_present(dev):
            ok = True
            break
    ids_after = _tacs_service_ids(dev)
    has_tpk = "18808" in ids_after
    r.log(f"TACS 重建完成：意图定义={'有' if ok else '仍缺'}，"
          f"TPK 服务={'有' if has_tpk else '未确认'}"
          f"（serviceId {len(ids_before)} → {len(ids_after)}）")
    if not has_tpk and ids_after:
        r.log("警告：服务清单里没有 18808，" + "派发可能仍被 filter by service not found 丢弃")
    return ok


'''
src = src[:start] + new + src[end:]

# 调用点改名
src = src.replace("_ensure_intent_definition(dev, r)", "_ensure_tacs_ready(dev, r)")

io.open(p, "w", encoding="utf-8").write(src)
print("OK")
