

import faulthandler
import os
import sys
import threading
import time
import traceback

from config import is_admin, elevate, relaunch
from app import BreakTimerApp

_FAULT_FH = None
_CRASH_LOG_MAX_BYTES = 1024 * 1024


def _crash_log_path() -> str:
    """返回崩溃日志路径（与其它运行日志同目录）。"""
    import config
    return os.path.join(config.app_data_dir(), "crash.log")


def _write_crash(kind: str, exc_type, exc_value, exc_tb):
    """将未捕获异常追加写入 crash.log，写入失败时静默忽略。"""
    try:
        import config
        path = _crash_log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        ver = getattr(config, "APP_VERSION", "?")
        body = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        with open(path, "a", encoding="utf-8", errors="replace") as f:
            f.write(f"=== [{ts}] {kind} pid={os.getpid()} ver={ver} ===\n{body}\n")
    except Exception:
        pass


def _install_crash_log():
    """安装 faulthandler、sys.excepthook 与 threading.excepthook。"""
    global _FAULT_FH
    try:
        path = _crash_log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > _CRASH_LOG_MAX_BYTES:
            old = path + ".old"
            try:
                os.replace(path, old)
            except OSError:
                pass
        _FAULT_FH = open(path, "a", encoding="utf-8", errors="replace")
        faulthandler.enable(file=_FAULT_FH, all_threads=True)
    except Exception:
        pass

    prev_sys = sys.excepthook

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            prev_sys(exc_type, exc_value, exc_tb)
            return
        _write_crash("UNCAUGHT", exc_type, exc_value, exc_tb)
        prev_sys(exc_type, exc_value, exc_tb)

    sys.excepthook = _sys_hook

    prev_thread = threading.excepthook

    def _thread_hook(args):
        if issubclass(args.exc_type, SystemExit):
            prev_thread(args)
            return
        tname = getattr(args.thread, "name", "?")
        _write_crash(f"THREAD({tname})", args.exc_type, args.exc_value, args.exc_traceback)
        prev_thread(args)

    threading.excepthook = _thread_hook


def main():
    if sys.platform == "win32" and not is_admin():
        elevate()
        sys.exit(0)

    _install_crash_log()

    # 单实例 (MECHANICS 3.5): 已经有 OIT 在运行就退出 (更新 / 重置后的重新打开最多等旧进程放手 15 秒); git 仓库里的开发版本不受限
    import instance
    import updater
    if not instance.acquire(enforce=not updater.is_dev_checkout()):
        try:      # 不要悄悄退出 (看起来像"打不开"): 说明是因为已经有一个 OIT 在运行 (可能是开发版本 / 另一份安装)
            import win32_dialogs
            win32_dialogs.msg_info(
                "已经有一个 OIT 在运行 (可能是在后台 / 另一份安装 / 开发版本), 这一个不再打开.\n"
                "An OIT is already running (maybe in the background, another install, or a dev checkout); this one will not start.",
                title="OIT",
            )
        except Exception:
            pass
        sys.exit(0)

    # 临时文件 (tempstore.py): OIT 自己的临时文件都放在 %TEMP%\OIT 里; 启动时把一天前没动过的清掉,
    # 顺手清掉旧版本散落在 %TEMP% 顶层的 oit* 条目, 免得越攒越多
    import tempstore
    tempstore.sweep()
    tempstore.sweep_legacy()
    tempstore.sweep_orphans()

    # 数据的连续性 (MECHANICS 9.3): 发现数据被搬走 / 倒回去时提示, 保留数据
    import config
    import continuity
    import securefile
    import closedtest
    # 开发版本 (git 仓库) 不加密不核对, 方便调试; 封闭测试 (沙盒, 锚点 / 日志也在沙盒里) 照常加密和核对, 可以在里面试"数据被搬走 / 倒回去会被清掉" (MECHANICS 3.6)
    secure = not updater.is_dev_checkout() or closedtest.active()
    if secure:
        # 运行标记 (MECHANICS 9.5): 上一次没有正常结束 (断电 / 崩溃 / 被结束) 的话, 这一次对"写了一半的文件"宽容, 不当作篡改
        continuity.begin_session(config.app_data_dir())
        securefile.configure(config.app_data_dir())
    elif os.path.exists(os.path.join(config.app_data_dir(), securefile.KEYFILE)):
        # 开发版本和装好的版本用的是同一个数据文件夹: 装好的版本已经把 .json 加密了, 开发版本也要用同一个密钥读写
        # (不然读出一堆乱码当成空数据, 存回去就把数据覆盖了, 对方又会把写进来的明文当成篡改) (MECHANICS 9.4)
        securefile.configure(config.app_data_dir())
    # 源码被"非更新"的形式改动 (srcguard.py, MECHANICS 9.7): 多一个非法信号, 清一次数据; git 仓库里的开发版本不检查
    import srcguard
    src_status, src_changes = "ok", []
    if secure and not updater.is_dev_checkout():
        try:
            src_status, src_changes = srcguard.verify(updater.program_dir(), config.app_data_dir())
        except Exception as e:
            print(f"srcguard: {type(e).__name__}: {e}", file=sys.stderr)
        if src_status == "modified":
            continuity.log_event("SOURCE modified: " + ", ".join(src_changes[:12]))
    cont, who = continuity.guard(config.app_data_dir(), enabled=secure,
                                 extra=["source-modified"] if src_status == "modified" else None)
    if secure:
        # 数据和设置的加密 (MECHANICS 9.4): 清过数据 / 第一次运行时重新读密钥; 没有密钥就生成, 现有的明文 .json 转成加密的
        securefile.configure(config.app_data_dir(), on_tamper=lambda name, why: print(f"TAMPER {name}: {why}", file=sys.stderr))
        securefile.ensure_key()
        del securefile.tampered[:]                   # 启动阶段 (清数据 / 迁移) 留下的不算
        cont.tick()                                  # 连续性记录里带上密钥的指纹
        if not updater.is_dev_checkout():
            try:
                srcguard.configure(updater.program_dir(), config.app_data_dir())
                srcguard.settle(src_status)          # 第一次 / 接受的安装 / 清过数据之后: 以现在的程序文件为基准
            except Exception as e:
                print(f"srcguard: {type(e).__name__}: {e}", file=sys.stderr)
    if who is not None:
        import win32_dialogs
        win32_dialogs.msg_warn(continuity.message(who), title="OIT")
    if sys.platform == "win32":
        try:      # 任务栏上单独成组, 用 OIT 自己的图标 (不然和别的 Python 程序混在一起, 显示 Python 的图标)
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Obliphur.OIT")
        except Exception:
            pass
    from win32_shell import Win32WebViewWindow
    root = Win32WebViewWindow(title="OIT")
    app = BreakTimerApp(root)
    # 主进程就绪后才读取偏好；未启用不加载 Java、登录或下载模块。
    app.minecraft = None
    try:
        import mc_runtime
        app.minecraft = mc_runtime.manager(app.dm.data_dir)
        app.minecraft.bind(app.net)
    except Exception:
        print('Minecraft 服务初始化失败，保留标准小屋', file=sys.stderr)
    try:
        root.run()
    finally:
        if app.minecraft is not None:
            app.minecraft.shutdown()
    if secure:
        continuity.end_session(config.app_data_dir())      # 正常退出: 删掉运行标记
    if getattr(app, "restart_requested", False):   # 重置 / 更新后: 以全新状态重新打开
        if relaunch():
            # 新的程序已经打开: 旧进程马上退出. 不等还在跑的后台线程 (过滤代理, 同步 ……),
            # 否则旧进程可能一直留在后台, 占着端口和系统代理
            os._exit(0)


if __name__ == "__main__":
    main()
