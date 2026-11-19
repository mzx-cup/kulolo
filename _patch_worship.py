
import io
p = r"D:\代码\phone-remote\scenario_worship_mode.py"
src = io.open(p, encoding="utf-8").read()

old_start = src.index("def _ensure_intent_definition(dev: Device, r: Runner) -> bool:")
old_end = src.index("# ── 主入口 ─")
old = src[old_start:old_end]

new = '''def _ensure_intent_definition(dev: Device, r: Runner) -> bool:
    """确保 TACS 侧意图定义 + TPK 服务注册都有本卡，缺了就从 assets 重建。

    为什么需要（2026-11-19 X6765 实测的完整根因链）：TACS 的两张表都会被云端
    清单整表替换，而云端清单不含本卡——
      · intent_definition_info 缺 AITIPS_Worship_Mode 行 → 派发时
        "handleCreateOrUpdateIntent: filter by intentDefinition" 直接丢弃；
      · TPK 服务注册表缺 serviceId=18808（com.transsion.atomicbrain.aitips.
        worship_mode）→ 定义行补回来了也过不了下一道
        "filter by service not found, intentId="（实测 tpkConfig=null /
        pendingTpk=null / widgetService=null 三查全空）。
    自愈机制：pm clear com.transsion.atomiccore 会把 MMKV 版本标记一起清掉
    （SP_KEY_ASSETS_TPK_VERSION / SP_KEY_INTENT_DEFINITION_VERSION），TACS
    下次启动的 Lwq;->r() 就会从 APK assets 整表重建两张表（实测服务数
    137 → 156，18808 回归；意图定义 result=0 → result=1）。
    注意：清的是 atomiccore（TACS 渲染层），不是 atomicbrain——频控计数
    （ability 15/43/21）存 atomicbrain，不会因为自愈被重置。
    云端随时可能再替换删表，所以每次触发前都做（幂等，都在就直接返回）。
    """
    need_def = not _definition_present(dev)
    need_tpk = not _tpk_service_present(dev)
    if not need_def and not need_tpk:
        return True
    r.step("TACS 侧缺本卡（意图定义缺行" if need_def else "TACS 侧缺本卡（TPK 服务缺注册")
    r.log(f"缺项：意图定义={'缺' if need_def else '有'}，"
          f"TPK 服务={'缺' if need_tpk else '有'} → pm clear {TACS_PKG} 重建")
    dev.shell(f"pm clear {TACS_PKG}")
    time.sleep(3.0)
    # 任意 content query 都会把 provider 进程拉起来（拉起即走启动重建）
    for _ in range(15):
        dev.shell(f'content query --uri "{DEF_CHECK_URI}{INTENT}"')
        time.sleep(2.0)
        if _definition_present(dev) and _tpk_service_present(dev):
            r.log("TACS 重建完成：意图定义与 TPK 服务都已恢复")
            return True
    ok_def = _definition_present(dev)
    ok_tpk = _tpk_service_present(dev)
    r.log(f"TACS 重建结果：意图定义={'有' if ok_def else '仍缺'}，"
          f"TPK 服务={'有' if ok_tpk else '仍缺'}")
    return ok_def and ok_tpk


'''
src = src[:old_start] + new + src[old_end:]

# 插入 _tpk_service_present 辅助函数（放在 _restart_tacs 之后）
anchor = "def _ensure_intent_definition(dev: Device, r: Runner) -> bool:"
helper = '''def _tpk_service_present(dev: Device) -> bool:
    """TPK 服务注册表里有没有本卡的 serviceId（18808）。

    TACS 每个派发都会打 "TACS-SwitchUtils: checkSwitch ... [svc] not in
    [全部 serviceId]" 或 tpkConfigInfoList 清单，两种都带全量 serviceId。
    这里起一次 intent 派发太重，改用日志侧探测：只要最近的清单里出现
    serviceId 18808 就算有。取不到清单时返回 True（不阻塞主流程）。
    """
    try:
        out = dev.shell("logcat -d -t 4000")
    except Exception:
        return True
    keys = ("tpkConfigInfoList", "not in [", "getTpkConfigByIntentId")
    for line in reversed(out.splitlines()):
        if any(k in line for k in keys) and "18808" in line:
            return True
    return False


'''
src = src.replace(anchor, helper + anchor, 1)

io.open(p, "w", encoding="utf-8").write(src)
print("OK written")
