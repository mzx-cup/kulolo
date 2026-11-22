#!/usr/bin/env python3
"""批量测试剩余卡片场景，收集成功率。"""
import urllib.request, json, time, os

BASE = "http://127.0.0.1:8765"

# 待测场景列表（按推荐顺序）
SCENARIOS = [
    ("alarm_early_prompt",  {"wait_sec": 600}),
    ("alarm_early_close",   {"wait_sec": 600}),
    ("courier_parcel",      {}),
    ("cross_country_apps",    {}),   # 跨国三张轮播 · 第 1 张
    ("cross_country",         {}),   # 跨国三张轮播 · 第 2 张
    ("cross_country_translate", {}), # 跨国三张轮播 · 第 3 张
    # power_outage_* 需要 root 设备，非 root 跳过
]

def _get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read())

def _post(path, data=None):
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(BASE + path, data=body,
                                headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

def run_one(sid, params):
    print(f"\n{'='*60}")
    print(f"  {sid}")
    print(f"{'='*60}")
    try:
        r = _post(f"/api/scenario/{sid}", params)
        print(f"  启动: {r}")
    except Exception as e:
        print(f"  FAIL 启动: {e}")
        return {"sid": sid, "ok": False, "error": str(e), "elapsed": 0}

    start = time.time()
    timeout = 15 * 60  # 15 min per scenario
    while time.time() - start < timeout:
        time.sleep(15)
        try:
            s = _get("/api/status")
            run = s.get("run", {})
            if not run.get("running"):
                elapsed = int(time.time() - start)
                ok = run.get("result") is not None and not run.get("error")
                error = run.get("error", "")
                result = run.get("result")
                print(f"  {'OK' if ok else 'FAIL'} ({elapsed}s)")
                if result:
                    print(f"  result: {json.dumps(result, ensure_ascii=False)[:300]}")
                if error:
                    print(f"  error: {error[:200]}")
                return {"sid": sid, "ok": ok, "error": error, "elapsed": elapsed, "result": result}
            # 轮询进度
            elapsed = int(time.time() - start)
            if elapsed % 60 < 15:
                print(f"  ... 运行中 ({elapsed}s)")
        except Exception as e:
            print(f"  查询异常: {e}")
            time.sleep(5)

    print(f"  TIMEOUT (15min)")
    _post("/api/scenario/stop")
    return {"sid": sid, "ok": False, "error": "timeout", "elapsed": 900}

def main():
    print(f"批量卡片测试 - {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"待测: {len(SCENARIOS)} 张")

    results = []
    for sid, params in SCENARIOS:
        r = run_one(sid, params)
        results.append(r)
        time.sleep(3)  # 场景间冷却

    # 汇总
    ok = sum(1 for r in results if r["ok"])
    total = len(results)
    print(f"\n{'='*60}")
    print(f"  批量测试完成: {ok}/{total} 通过")
    print(f"{'='*60}")
    for r in results:
        status = "OK" if r["ok"] else "FAIL"
        err = (r.get("error") or "")[:80]
        print(f"  {status}  {r['sid']:30s}  {r['elapsed']:4d}s  {err}")

    # 保存结果
    report_path = os.path.join(os.path.dirname(__file__), "..", "docs", "batch_test_results.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, f,
                  ensure_ascii=False, indent=2)
    print(f"\n结果已保存: {report_path}")

if __name__ == "__main__":
    main()
