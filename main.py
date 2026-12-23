"""手机遥控台入口：python main.py

薄入口：只负责裁切子进程的早退分支（避免加载服务/设备/更新逻辑），
再委托给 app.server.cli()。后端已按职责拆分为 app/ 下的多个模块：

    app/runtime/registry.py   场景注册表 SCENARIOS 与参数声明
    app/runtime/context.py    Session / 设备发现 / 事件缓存
    app/runtime/confirm.py    确认、截图裁切、卡片入库
    app/runtime/runner.py     场景运行器（重试、取消、语言/时区还原）
    app/server.py             HTTP 路由与静态资源
    app/devices|cards|domain|infra|scenarios/  领域模块与场景

启动后自动打开浏览器（零配置），页面上点「一键运行」即可自动操控手机。
只绑定 127.0.0.1 —— 绑 0.0.0.0 会让同局域网任何人控制插着的手机，绝不能那么做。

可选参数：
    python main.py              默认 127.0.0.1:8765 并自动开浏览器
    python main.py --port 9000  换端口
    python main.py --no-open    不自动开浏览器
"""
from __future__ import annotations

import sys

# 打包后用同一个 exe 启动裁切进程，避免初始化服务、设备和更新逻辑。
if __name__ == "__main__" and sys.argv[1:2] == ["--card-art-worker"]:
    from app.cards import card_art_worker

    card_art_worker.run()
    raise SystemExit(0)

from app.server import (  # noqa: E402
    FALLBACK_PORT,
    HOST,
    MIME,
    PORT,
    Handler,
    Server,
    cli,
    main,
)

# 兼容旧的 `import main` 用法（工具脚本/外部脚本可能读取这些名字）。
# 新代码请直接从属主模块导入；monkeypatch 也必须打在真正使用该名字的模块上。
from app.runtime import confirm as _confirm_mod  # noqa: E402
from app.runtime import context as _context_mod  # noqa: E402
from app.runtime import registry as _registry_mod  # noqa: E402
from app.runtime import runner as _runner_mod  # noqa: E402
from app.runtime.registry import (  # noqa: E402
    SCENARIOS, SCENARIOS_BY_ID, SCRPCY_CANDIDATES, SCRPCY_SEARCH_ROOTS,
    SCENARIO_MAX_SEC, _ENV_TEST_IDS, _scenario_env,
)
from app.runtime.context import (  # noqa: E402
    Session, _SESSIONS, _all_sessions, _any_running, _caps_for,
    _adb_devs, _all_sessions as _all_sessions_dup, _allowed_params,
    _device_country, _device_entries, _device_fans, _device_model_info,
    _device_root, _err_name, _find_scrcpy, _find_scrcpy_async, _last_devs_seen,
    _peek_session, _resolve_serial, _running_serials, _scenarios_json, _selected,
    _serial_pending, _session, _split_devices, _warm_caps_async, get_device,
)
from app.runtime.confirm import (  # noqa: E402
    _ask_impl, _confirm_impl, _module_takes, _save_hit_card_art,
)
from app.runtime.runner import (  # noqa: E402
    _pause_sec, _restore_locale_after_run, _run_scenario,
)
from app.cards import card_gallery, card_probe, freq_control  # noqa: E402
from app.devices import fast_clock  # noqa: E402
from app.devices.phone_ctl import Device, UiError, ScenarioStopped  # noqa: E402
from app.domain import run_history  # noqa: E402
from app.infra import app_log, app_version, github_update, runtime_paths, updater  # noqa: E402
from app.scenarios import scenario_birthday, scenario_power_outage  # noqa: E402

if __name__ == "__main__":
    cli()
