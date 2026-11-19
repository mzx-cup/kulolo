
import io
p = r"D:\代码\phone-remote\scenario_worship_mode.py"
src = io.open(p, encoding="utf-8").read()

# 1) 删掉不再使用的 _restart_tacs
old = '''def _restart_tacs(dev: Device, r: Runner | None = None) -> None:
    """重启 TACS（atomiccore）进程——它的启动流程会跑意图定义自愈检查。"""
    dev.shell(f"am force-stop {TACS_PKG}")
    time.sleep(1.0)
    # 任意 content query 都会把 provider 进程拉起来（拉起即走启动自愈）
    dev.shell(f'content query --uri "{DEF_CHECK_URI}{INTENT}"')
    time.sleep(2.0)


'''
assert old in src
src = src.replace(old, "", 1)

# 2) 修正调用点注释与字段名
old2 = '''        # 7) 断网 + TACS 意图定义自愈 + 拨时间息屏亮屏判定
        #    云端清单会整表替换 intent_definition_info 并删掉 Worship 行，
        #    触发窗口先断网防再次替换；行缺失就语言翻转触发 assets 重建。
        disconnect_network(dev, r)
        try:
            result["definition_healed"] = _ensure_tacs_ready(dev, r)'''
assert old2 in src
new2 = '''        # 7) 断网 + 重建 TACS 侧本卡注册 + 拨时间息屏亮屏判定
        #    云端清单会整表替换 TACS 的意图定义表和 TPK 服务注册表，两张表
        #    都会丢掉本卡（前者 filter by intentDefinition、后者 filter by
        #    service not found）；触发窗口先断网防再次替换，再 pm clear
        #    atomiccore 让 TACS 启动时从 APK assets 整表重建（不动
        #    atomicbrain 的频控计数）。
        disconnect_network(dev, r)
        try:
            result["tacs_ready"] = _ensure_tacs_ready(dev, r)'''
src = src.replace(old2, new2, 1)

io.open(p, "w", encoding="utf-8").write(src)
print("OK")
