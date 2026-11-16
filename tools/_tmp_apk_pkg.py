"""解析 DemoHost APK 的 AndroidManifest 拿真实包名 + RuleMockService 全名。"""
import struct, zipfile, sys

APK = sys.argv[1] if len(sys.argv) > 1 else r"D:\代码\phone-remote\_tmp_demohost.apk"

# AndroidManifest.xml 是二进制 XML，用 androguard 解析最稳
import logging
logging.disable(logging.CRITICAL)
from androguard.core.apk import APK as ApkReader

a = ApkReader(APK)
print("package:", a.get_package())
print("activities:", a.get_activities()[:10])
svcs = a.get_services()
print("services:", [s for s in svcs if "Mock" in s or "mock" in s or "Rule" in s] or svcs[:10])
print("all services:", svcs)
