"""
OIT 卸载程序
────────────
双击 uninstall.bat (或 python uninstall.py) 运行. 不依赖主程序能否正常打开.

按顺序:
  1. 结束正在运行的 OIT —— 否则它会马上把网断回去 (关闭程序本身就会断网, 见 NetGuard.shutdown)
  2. 还原系统代理: 按 sysproxy_backup.json 还原; 备份丢了但代理仍指向 OIT 时直接关掉
  3. 重新启用被禁用的物理网卡 (和 NetGuard.ensure_online 一样: Get-NetAdapter -Physical)
  4. 删除数据目录, 旧版本 mrsTimer 目录, 旧版本的卸载次数文件 (和 Reset 页的范围相同),
     以及设备同步加的两条防火墙规则 (firewall.py)
  5. (可选, 默认不勾) 删除程序文件夹本身: 卸载程序退出后由一个后台 PowerShell 删除

1 ~ 4 一定会做: 和 Reset 一样, 立即恢复网络的代价是全部数据. 没有"只恢复网络, 保留数据"的选项.

    python uninstall.py --selftest      自检 (不碰真实的注册表 / 网卡 / 进程)
"""

import os
import sys
import json
import time
import queue
import base64
import shutil
import threading
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import config
from config import APP_NAME, OLD_APP_DIR
import i18n
from i18n import tr
from netproxy.sysproxy import SystemProxy, parse_proxy_server
from netproxy.server import DEFAULT_PORT
import firewall
import autostart
import linkd
import appban
import browserfence
import bypassguard
import registration
import continuity
import securefile
import tempstore


CONFIRM_WORD = "UNINSTALL"
OUR_PORTS = range(DEFAULT_PORT, DEFAULT_PORT + 21)     # FilterProxy.start 端口被占用时最多往后找 20 个
NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200                     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
# 确认是 OIT 的程序文件夹才允许整个删掉 (net_guard 现在是包, 检查目录)
PROGRAM_MARKERS = ("main.py", "app.py", "uninstall.py")
PROGRAM_DIRS = ("net_guard",)


# ───────────────────────── 路径 ─────────────────────────

class Paths:
    def __init__(self, data_dir: str = None, program_dir: str = HERE):
        self.data_dir = data_dir or config.app_data_dir()
        low = os.path.dirname(self.data_dir)
        self.old_dir = os.path.join(low, OLD_APP_DIR)
        self.legacy_file = os.path.join(low, f"{APP_NAME}.uninstall.json")
        self.backup_file = os.path.join(self.data_dir, "sysproxy_backup.json")
        self.program_dir = os.path.abspath(program_dir)
        self.main_py = os.path.join(self.program_dir, "main.py")

    def data_targets(self):
        """要删除的数据: (路径, 是否目录). 只删名字对得上的, 防止环境变量异常时删错地方."""
        out = []
        if os.path.basename(self.data_dir) == APP_NAME:
            out.append((self.data_dir, True))
        if os.path.basename(self.old_dir) == OLD_APP_DIR:
            out.append((self.old_dir, True))
        out.append((self.legacy_file, False))
        return out


def dir_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} MB"


def looks_like_program_dir(path: str) -> bool:
    path = os.path.abspath(path)
    if os.path.dirname(path) == path:                  # 盘符根目录
        return False
    home = os.path.abspath(os.path.expanduser("~"))
    if os.path.normcase(path) == os.path.normcase(home):
        return False
    return (all(os.path.isfile(os.path.join(path, m)) for m in PROGRAM_MARKERS)
            and all(os.path.isdir(os.path.join(path, m)) for m in PROGRAM_DIRS))


def is_git_repo(path: str) -> bool:
    return os.path.exists(os.path.join(path, ".git"))


# ───────────────────────── PowerShell ─────────────────────────

def ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def powershell(cmd: str, timeout: float = 60):
    """运行一段 PowerShell, 返回 (退出码, 输出). 非 Windows 什么都不做.
    命令里不用双引号, 避免命令行转义的问题."""
    if sys.platform != "win32":
        return 0, ""
    full = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + cmd
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-Command", full],
            capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        out = (r.stdout or b"").decode("utf-8", "replace")
        err = (r.stderr or b"").decode("utf-8", "replace")
        return r.returncode, (out + err).strip()
    except Exception as e:
        return -1, str(e)


def _lines(text: str):
    return [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]


# ───────────────────────── 1. 进程 ─────────────────────────

def find_oit_processes(paths: Paths, ps=powershell, own_pid: int = None):
    """[(pid, 名字)]. 两种认法:
    · 命令行里带着这个文件夹的 main.py (elevate / relaunch 都用绝对路径启动);
    · 监听着 OIT 过滤代理端口的 python 进程 (proxy 模式下, 不管它是怎么启动的)."""
    own_pid = os.getpid() if own_pid is None else own_pid
    lo, hi = OUR_PORTS[0], OUR_PORTS[-1]
    cmd = (
        f"$n = {ps_quote(paths.main_py.lower())}; "
        "$ids = @(Get-CimInstance Win32_Process -Filter 'Name like ''py%''' | "
        "Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($n) } | "
        "ForEach-Object { $_.ProcessId }); "
        f"$ids += @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.LocalPort -ge {lo} -and $_.LocalPort -le {hi} }} | "
        "ForEach-Object { $_.OwningProcess }); "
        "$ids | Sort-Object -Unique | ForEach-Object { "
        "$p = Get-Process -Id $_ -ErrorAction SilentlyContinue; "
        "if ($p -and $p.ProcessName -like 'py*') { [string]$_ + ' ' + $p.ProcessName } }"
    )
    _rc, out = ps(cmd)
    found = []
    for ln in _lines(out):
        pid, _, name = ln.partition(" ")
        if pid.isdigit() and int(pid) != own_pid:
            found.append((int(pid), name.strip() or "python"))
    return found


def kill_processes(procs, run=None):
    """连同子进程 (正在执行的 PowerShell 断网命令) 一起结束. 返回没能结束的 pid."""
    if run is None:
        def run(args):
            if sys.platform != "win32":
                return 0
            try:
                return subprocess.run(args, capture_output=True, creationflags=NO_WINDOW,
                                      timeout=30).returncode
            except Exception:
                return -1
    failed = []
    for pid, _name in procs:
        if run(["taskkill", "/PID", str(pid), "/T", "/F"]) not in (0, 128):
            failed.append(pid)
    return failed


# ───────────────────────── 2. 系统代理 ─────────────────────────

def is_our_proxy(server) -> bool:
    hp = parse_proxy_server(server)
    return bool(hp) and hp[0] in ("127.0.0.1", "localhost") and hp[1] in OUR_PORTS


def proxy_points_to_oit(state: dict) -> bool:
    return state.get("ProxyEnable") == 1 and is_our_proxy(state.get("ProxyServer"))


def restore_proxy(paths: Paths, backend=None):
    """返回 (结果, 说明). 结果: "restored" 按备份还原 / "disabled" 直接关掉 / "ok" 本来就没问题."""
    sp = SystemProxy(paths.backup_file, backend)
    before = sp.backend.read()
    had_backup = os.path.exists(paths.backup_file)
    if is_our_proxy(before.get("ProxyServer")):
        sp.ours = before.get("ProxyServer")       # 备份丢了时 restore() 靠它认出是我们的设置
    restored = sp.restore()
    after = sp.backend.read()
    if proxy_points_to_oit(after):
        # 备份里的「原设置」本身就是 OIT 的旧端口之类: 不能还原成它, 直接关掉
        sp.backend.write({"ProxyEnable": 0, "ProxyServer": None,
                          "ProxyOverride": None, "AutoConfigURL": None})
        sp.backend.notify()
        after = sp.backend.read()
        return "disabled", after
    if had_backup and restored:
        return "restored", after
    if proxy_points_to_oit(before):
        return "disabled", after
    return "ok", after


def describe_proxy(state: dict) -> str:
    if state.get("AutoConfigURL"):
        return tr("PAC 脚本 {url}", url=state.get("AutoConfigURL"))
    if state.get("ProxyEnable") == 1 and state.get("ProxyServer"):
        return str(state.get("ProxyServer"))
    return tr("未使用代理")


# ───────────────────────── 3. 网卡 ─────────────────────────

def disabled_adapters(ps=powershell):
    _rc, out = ps("Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Disabled' } | "
                  "ForEach-Object { $_.Name }")
    return _lines(out)


def enable_adapters(ps=powershell):
    """启用全部被禁用的物理网卡. 返回 (启用了的, 仍然是禁用的)."""
    before = disabled_adapters(ps)
    if before:
        ps("Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Disabled' } | "
           "Enable-NetAdapter -Confirm:$false")
    still = disabled_adapters(ps) if before else []
    return [a for a in before if a not in still], still


# ───────────────────────── 4. 数据 ─────────────────────────

def delete_data(paths: Paths, tries: int = 6):
    """返回删不掉的路径. 刚结束的进程可能还占着文件, 所以多试几次."""
    left = []
    tempstore.clean()                  # 临时文件夹 (%TEMP%\OIT) 一起删掉: 录了一半的 mp4 / 更新包 / 自检目录
    for path, is_dir in paths.data_targets():
        for i in range(tries):
            if not os.path.exists(path):
                break
            try:
                if is_dir and sys.version_info >= (3, 12):
                    shutil.rmtree(path, onexc=_force_remove)
                elif is_dir:
                    shutil.rmtree(path, onerror=_force_remove)
                else:
                    os.remove(path)
            except OSError:
                pass
            if os.path.exists(path):
                time.sleep(0.5)
        if os.path.exists(path):
            left.append(path)
    return left


def _force_remove(func, path, _exc):
    import stat
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


# ───────────────────────── 5. 程序文件夹 ─────────────────────────

def folder_removal_script(folder: str, pid: int) -> str:
    """等卸载程序 (pid) 退出后删除整个文件夹. 只读文件 (.git 里很多) 用 -Force 一并删."""
    return (
        f"$p = {int(pid)}; $t = 0; "
        "while ((Get-Process -Id $p -ErrorAction SilentlyContinue) -and $t -lt 120) "
        "{ Start-Sleep -Milliseconds 500; $t++ }; "
        "Start-Sleep -Seconds 1; "
        f"for ($i = 0; $i -lt 5; $i++) {{ "
        f"Remove-Item -LiteralPath {ps_quote(folder)} -Recurse -Force -ErrorAction SilentlyContinue; "
        f"if (-not (Test-Path -LiteralPath {ps_quote(folder)})) {{ break }}; "
        "Start-Sleep -Seconds 2 }"
    )


def schedule_folder_removal(folder: str, pid: int = None, spawn=None) -> bool:
    folder = os.path.abspath(folder)
    if not looks_like_program_dir(folder):
        return False
    script = folder_removal_script(folder, os.getpid() if pid is None else pid)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    args = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-WindowStyle", "Hidden", "-EncodedCommand", encoded]
    if spawn is not None:
        spawn(args)
        return True
    if sys.platform != "win32":
        return False
    try:
        subprocess.Popen(args, cwd=os.environ.get("TEMP") or os.path.expanduser("~"),
                         creationflags=DETACHED | NO_WINDOW, close_fds=True)
        return True
    except OSError:
        return False


# ───────────────────────── 检测 / 执行 ─────────────────────────

def detect_state(paths: Paths, ps=powershell, backend=None) -> dict:
    sp = SystemProxy(paths.backup_file, backend)
    proxy = sp.backend.read()
    return {
        "procs": find_oit_processes(paths, ps),
        "proxy": proxy,
        "proxy_oit": proxy_points_to_oit(proxy),
        "backup": os.path.exists(paths.backup_file),
        "adapters": disabled_adapters(ps),
        "data": os.path.isdir(paths.data_dir),
        "data_size": dir_size(paths.data_dir) if os.path.isdir(paths.data_dir) else 0,
        "old": os.path.isdir(paths.old_dir) or os.path.isfile(paths.legacy_file),
        "git": is_git_repo(paths.program_dir),
    }


def _wipe_and_unpair(my_id: str, peer: dict) -> bool:
    """请一台绑定的设备清空 OIT 的数据, 并解除和本机的绑定 (MECHANICS 9.1); 对方是不认识清空请求的旧版本时,
    退回旧的做法: 只让它解除绑定, 删掉它保留的本机数据."""
    import devsync
    st = devsync.send_wipe_to(my_id, peer, devsync.SyncService.new_wipe_id(), True)
    if st == 404:
        return devsync.send_forget(my_id, peer)
    return st == 200


def forget_peers(paths: Paths, send=None) -> int:
    """读 sync_state.json, 请每台绑定的设备清空数据并解除和本机的绑定. 返回成功通知了几台."""
    try:
        with securefile.open(os.path.join(paths.data_dir, "sync_state.json"), "r", encoding="utf-8") as f:
            st = json.load(f)
        my_id = st["device"]["id"]
        peers = [p for p in (st.get("peers") or {}).values() if isinstance(p, dict) and p.get("key")]
    except Exception:
        return 0
    if send is None:
        send = _wipe_and_unpair
    return sum(1 for p in peers if send(my_id, p))


def run_uninstall(paths: Paths, remove_program: bool, log,
                  ps=powershell, backend=None, kill_run=None, spawn=None, fw_run=None, forget=None,
                  task_run=None, reg_root=None, reg_path=None) -> bool:
    """按顺序执行; log(文本, 级别) 级别为 info / ok / warn. 返回网络是否已完全恢复."""
    ok = True

    log(tr("① 结束正在运行的 OIT…"), "info")
    procs = find_oit_processes(paths, ps)
    if procs:
        failed = kill_processes(procs, kill_run)
        for pid, name in procs:
            if pid in failed:
                ok = False
                log(tr("   结束失败: {name} (PID {pid})", name=name, pid=pid), "warn")
            else:
                log(tr("   已结束: {name} (PID {pid})", name=name, pid=pid), "ok")
        time.sleep(1.0 if kill_run is None else 0)
    else:
        log(tr("   没有正在运行的 OIT."), "ok")

    log(tr("② 还原系统代理…"), "info")
    try:
        result, state = restore_proxy(paths, backend)
        msg = {"restored": tr("   已按备份还原: {s}"),
               "disabled": tr("   代理指向 OIT 但没有可用的备份,已关闭代理: {s}"),
               "ok": tr("   系统代理没有被 OIT 占用: {s}")}[result]
        log(msg.format(s=describe_proxy(state)), "ok")
        if proxy_points_to_oit(state):
            ok = False
            log(tr("   系统代理仍指向 OIT."), "warn")
    except Exception as e:
        ok = False
        log(tr("   还原失败: {e}", e=e), "warn")

    log(tr("③ 启用物理网卡…"), "info")
    enabled, still = enable_adapters(ps)
    for name in enabled:
        log(tr("   已启用: {name}", name=name), "ok")
    for name in still:
        ok = False
        log(tr("   启用失败: {name}", name=name), "warn")
    if not enabled and not still:
        log(tr("   没有被禁用的物理网卡."), "ok")

    # 联动程序 (linkd.py): 先关掉进程, 免得它在数据删掉之后又写日志 / 替别的设备把 OIT 启动起来
    # (它的计划任务每分钟会把它再打开, 所以任务先删, 进程关掉后再删一遍)
    (autostart.link_remove(task_run) if task_run else autostart.link_remove())
    if not linkd.stop():
        log(tr("联动程序关不掉, 请在任务管理器里结束 oitlink.exe (linkd.py)."), "warn")
    (autostart.link_remove(task_run) if task_run else autostart.link_remove())
    linkd.remove_exe()
    log(tr("④ 删除数据…"), "info")
    # 先请绑定的设备清空数据, 并解除和本机的绑定 (网络这时已经恢复)
    told = forget_peers(paths, forget)
    if told:
        log(tr("   已请 {n} 台绑定的设备清空数据并解除绑定.", n=told), "ok")
    try:
        continuity.Continuity(paths.data_dir).reset()          # 数据的连续性的锚点 (注册表 / ProgramData / LocalAppData) 也清掉
    except Exception:
        pass
    left = delete_data(paths)
    for p in left:
        log(tr("   删不掉 (可能被占用): {p}", p=p), "warn")
    if not left:
        log(tr("   数据已全部删除."), "ok")
    # 设备同步的防火墙规则 (firewall.py) 也是 OIT 留下的
    fw_left = firewall.remove(fw_run) if fw_run else firewall.remove()
    for name in fw_left:
        log(tr("   防火墙规则删不掉: {name}", name=name), "warn")
    # 合约网络禁令的防火墙出站规则 (appban.py; 合约中关掉程序时会留着)
    (appban.AppBan(fw_run) if fw_run else appban.AppBan()).clear_all()
    # 浏览器围栏 (browserfence.py, Proxy 断网方式下给浏览器加的防火墙出站规则)
    (browserfence.BrowserFence(fw_run) if fw_run else browserfence.BrowserFence()).clear_all()
    # 不走系统代理的程序的封锁规则 (bypassguard.py)
    (bypassguard.BypassGuard(fw_run) if fw_run else bypassguard.BypassGuard()).clear_all()
    # 开机自启动的计划任务 (autostart.py)
    if not (autostart.remove(task_run) if task_run else autostart.remove()):
        log(tr("   开机自启动的计划任务删不掉: {name}", name=autostart.TASK_NAME), "warn")
    # 联动程序 (linkd.py) 的计划任务 (进程在上面删数据之前已经关掉了)
    if not (autostart.link_remove(task_run) if task_run else autostart.link_remove()):
        log(tr("   联动程序的计划任务删不掉: {name}", name=autostart.LINK_TASK), "warn")

    # setup.exe 装的 (程序文件夹里有 install.json, registration.py): 把系统里的"软件"注册和它建的快捷方式也清掉
    marker = registration.read_marker(paths.program_dir)
    if marker:
        for lnk in marker.get("shortcuts") or []:
            try:
                if os.path.basename(lnk).lower().endswith(".lnk") and os.path.exists(lnk):
                    os.remove(lnk)
            except OSError:
                log(tr("   快捷方式删不掉: {p}", p=lnk), "warn")
        kw = {} if reg_root is None else {"root": reg_root, "path": reg_path}
        if not registration.unregister(**kw):
            log(tr("   系统里的软件注册信息删不掉 (设置 → 应用): {name}", name=registration.KEY), "warn")
        else:
            log(tr("   已从\"已安装的应用\"中移除."), "ok")

    if remove_program:
        log(tr("⑤ 删除程序文件夹…"), "info")
        if schedule_folder_removal(paths.program_dir, spawn=spawn):
            log(tr("   关闭本窗口后自动删除: {p}", p=paths.program_dir), "ok")
            log(tr("   如果文件夹没有完全消失,关掉所有打开着它的窗口 (资源管理器 / 终端 / 编辑器) 后手动删除."),
                "info")
        else:
            log(tr("   这里看起来不是 OIT 的程序文件夹,没有删除: {p}", p=paths.program_dir), "warn")

    log("", "info")
    if ok:
        log(tr("✔ 网络限制已全部解除."), "ok")
    else:
        log(tr("⚠ 有几项没能完成,见上方.可以再运行一次卸载程序."), "warn")
    return ok


# ───────────────────────── 界面 ─────────────────────────

def _dpi_aware():
    if sys.platform != "win32":
        return
    try:
        from ctypes import windll
    except Exception:
        return
    for f in (lambda: windll.user32.SetProcessDpiAwarenessContext(-4),
              lambda: windll.shcore.SetProcessDpiAwareness(2),
              lambda: windll.user32.SetProcessDPIAware()):
        try:
            f()
            return
        except Exception:
            continue


def _load_ui_settings():
    """沿用主程序的主题 / 字号; 读不到就用默认值."""
    raw = config.load_json_file(config.settings_file(), {})
    eff = raw.get("effective") if isinstance(raw, dict) and isinstance(raw.get("effective"), dict) else {}
    config.apply_theme(eff.get("THEME"))
    try:
        scale = max(0.75, min(2.0, float(eff.get("FONT_SCALE") or 1.0)))
    except (TypeError, ValueError):
        scale = 1.0
    config.UI_SCALE = config.detect_ui_scale() * scale


def _run_gui(paths: Paths):
    """零 Tkinter 卸载界面（基于 Win32WebViewWindow + LocalWebServer）。"""
    import json
    from pages.webview2_host import LocalWebServer
    from win32_shell import Win32WebViewWindow

    has_marker = bool(registration.read_marker(paths.program_dir))
    state = {
        "prog": has_marker,
        "has_marker": has_marker,
        "status": tr("正在检测…"),
        "confirm": "",
        "busy": False,
        "done": False,
        "logs": [],
        "word": CONFIRM_WORD,
    }
    lock = threading.Lock()
    win_ref = {"win": None}
    srv = None

    def _detect():
        try:
            st_obj = detect(paths)
            lines = []
            if st_obj.running:
                lines.append(tr("OIT 正在运行，卸载时会先结束它。"))
            if st_obj.has_net:
                lines.append(tr("检测到网络限制，卸载时会恢复网络。"))
            if st_obj.has_data:
                lines.append(tr("检测到本机数据目录。"))
            if not lines:
                lines.append(tr("未检测到残留的运行进程或网络限制。"))
            with lock:
                state["status"] = " ".join(lines)
        except Exception as e:
            with lock:
                state["status"] = str(e)
        if srv is not None:
            srv.notify("update")

    html = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>OIT 卸载</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{height:100%;background:#f5f4ed;color:#1f302b;font-family:"Microsoft YaHei UI","Segoe UI",sans-serif;font-size:13.5px}
  body{display:flex;flex-direction:column;padding:18px 20px;gap:10px}
  .h1{font-size:18px;font-weight:700}
  .card{background:#fffef9;border:1px solid #d8ded0;border-radius:10px;padding:12px}
  label{display:flex;gap:8px;align-items:center;cursor:pointer}
  input[type=text]{border:1px solid #d8ded0;background:#fffef9;border-radius:8px;padding:7px 10px;font:inherit;width:180px}
  pre{flex:1;overflow:auto;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;padding:10px;font-family:Consolas,monospace;font-size:12px;white-space:pre-wrap}
  .foot{display:flex;justify-content:flex-end;gap:8px}
  button{border:1px solid #d8ded0;background:#fffef9;border-radius:8px;padding:7px 16px;font:inherit;cursor:pointer}
  button.danger{background:#dc2626;border-color:#dc2626;color:#fff;font-weight:600}
  button.primary{background:#243d33;border-color:#243d33;color:#fffdf3;font-weight:600}
  button:disabled{opacity:.45;cursor:not-allowed}
</style></head><body>
  <div class="h1">卸载 OIT</div>
  <div class="card" id="status"></div>
  <div class="card" style="display:flex;flex-direction:column;gap:6px">
    <label><input type="checkbox" checked disabled /> 解除网络限制并恢复系统代理</label>
    <label><input type="checkbox" checked disabled /> 清除本机数据目录</label>
    <label><input id="progCb" type="checkbox" /> 删除程序文件夹</label>
  </div>
  <div style="display:flex;gap:8px;align-items:center">
    <span id="confirmHint">输入确认词：</span>
    <input id="confirmIn" type="text" />
  </div>
  <pre id="log"></pre>
  <div class="foot"><button class="danger" id="goBtn" disabled>卸载</button></div>
<script>
const TOKEN=__TOKEN__;
let word='';
async function post(b){return (await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})).json();}
function syncBtn(s){
  const btn=document.getElementById('goBtn');
  if(s.done){btn.textContent='关闭';btn.className='primary';btn.disabled=false;return;}
  const v=document.getElementById('confirmIn').value.trim().toUpperCase();
  btn.disabled=!!s.busy||v!==word;
}
function render(s){
  word=String(s.word||'').toUpperCase();
  document.getElementById('status').textContent=s.status||'';
  document.getElementById('progCb').checked=!!s.prog;
  document.getElementById('confirmHint').textContent='输入 '+s.word+' 以确认：';
  const log=document.getElementById('log'); log.textContent=(s.logs||[]).join('\n'); log.scrollTop=log.scrollHeight;
  syncBtn(s);
}
async function load(){const j=await (await fetch('/api/state?token='+encodeURIComponent(TOKEN))).json();if(j&&j.ok)render(j.state);}
document.getElementById('progCb').onchange=(e)=>post({type:'prog',val:e.target.checked});
document.getElementById('confirmIn').oninput=()=>load();
document.getElementById('goBtn').onclick=async()=>{await post({type:'go',confirm:document.getElementById('confirmIn').value,prog:document.getElementById('progCb').checked});load();};
load(); setInterval(load, 250);
</script></body></html>"""

    def _state():
        with lock:
            return dict(state, logs=list(state["logs"]))

    def _action(body):
        act = str(body.get("type") or "")
        if act == "prog":
            with lock:
                state["prog"] = bool(body.get("val"))
            return {"ok": True}
        if act == "go":
            with lock:
                if state["done"]:
                    if win_ref["win"] is not None:
                        win_ref["win"].destroy()
                    return {"ok": True}
                if state["busy"]:
                    return {"ok": True}
                if str(body.get("confirm") or "").strip().upper() != CONFIRM_WORD.upper():
                    return {"ok": True}
                state["busy"] = True
                prog = bool(body.get("prog"))
            def log(text, _level="info"):
                with lock:
                    state["logs"].append(str(text))
                if srv is not None:
                    srv.notify("update")
            def work():
                try:
                    run_uninstall(paths, prog, log)
                except Exception as e:
                    log(tr("出错了: {e}", e=e))
                with lock:
                    state["busy"] = False
                    state["done"] = True
                if srv is not None:
                    srv.notify("update")
            threading.Thread(target=work, daemon=True).start()
            return {"ok": True}
        return {"ok": False}

    srv = LocalWebServer(
        html_provider=lambda tok: html.replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        thread_name="oit-uninstall-web",
    )
    url = srv.start()
    win = Win32WebViewWindow(title=tr("卸载 {app}", app=APP_NAME), width=620, height=580, on_close=srv.stop)
    win_ref["win"] = win
    threading.Thread(target=_detect, daemon=True).start()
    win.navigate(url)
    win.run()


def main():
    if "--selftest" in sys.argv:
        print(_selftest())
        return
    if sys.platform == "win32" and not config.is_admin():
        config.elevate()          # 启用网卡, 结束以管理员身份运行的 OIT 都需要管理员权限
        sys.exit(0)
    securefile.configure(config.app_data_dir())      # 设置和绑定是加密的 (MECHANICS 9.4)
    _dpi_aware()
    _load_ui_settings()
    _run_gui(Paths())


# ───────────────────────── 自检 ─────────────────────────

def _selftest():
    import tempfile
    from netproxy.sysproxy import MemoryBackend

    assert is_our_proxy("127.0.0.1:17890") and is_our_proxy("localhost:17910")
    assert not is_our_proxy("127.0.0.1:7890") and not is_our_proxy("127.0.0.1:17911")
    assert not is_our_proxy("10.0.0.1:17890") and not is_our_proxy("")
    assert ps_quote("a'b") == "'a''b'"

    # 假的程序文件夹不能放在 %TEMP%\OIT 里: run_uninstall 会调 tempstore.clean() 把它整个删掉
    tmp = tempfile.mkdtemp(dir=os.path.dirname(tempstore.root()))
    low = os.path.join(tmp, "LocalLow")
    prog = os.path.join(tmp, "prog")
    os.makedirs(prog)
    for m in PROGRAM_MARKERS:
        open(os.path.join(prog, m), "w").close()
    for m in PROGRAM_DIRS:
        os.makedirs(os.path.join(prog, m))

    def fresh():
        d = os.path.join(low, APP_NAME)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "study_log.json"), "w") as f:
            f.write("{}")
        os.makedirs(os.path.join(low, OLD_APP_DIR), exist_ok=True)
        open(os.path.join(low, f"{APP_NAME}.uninstall.json"), "w").close()
        return Paths(d, prog)

    # ── 代理: 按备份还原 (原来是 Clash)
    p = fresh()
    be = MemoryBackend({"ProxyEnable": 1, "ProxyServer": "127.0.0.1:7890", "ProxyOverride": "<local>"})
    SystemProxy(p.backup_file, be).install("127.0.0.1", 17890)
    assert proxy_points_to_oit(be.read())
    res, st = restore_proxy(p, be)
    assert res == "restored" and st["ProxyServer"] == "127.0.0.1:7890", (res, st)
    assert not os.path.exists(p.backup_file)

    # ── 代理: 备份丢了, 仍指向 OIT (端口回退到 17893) → 关掉
    be = MemoryBackend({"ProxyEnable": 1, "ProxyServer": "127.0.0.1:17893",
                        "ProxyOverride": "localhost;127.*;[::1]"})
    res, st = restore_proxy(p, be)
    assert res == "disabled" and not proxy_points_to_oit(st), (res, st)

    # ── 代理: 备份里的「原设置」是 OIT 的旧端口 → 不能还原成它
    be = MemoryBackend({"ProxyEnable": 1, "ProxyServer": "127.0.0.1:17891"})
    with open(p.backup_file, "w") as f:
        json.dump({"ours": "127.0.0.1:17891",
                   "orig": {"ProxyEnable": 1, "ProxyServer": "127.0.0.1:17890"}}, f)
    res, st = restore_proxy(p, be)
    assert res == "disabled" and not proxy_points_to_oit(st), (res, st)

    # ── 代理: 本来就没问题 → 什么都不改
    be = MemoryBackend({"ProxyEnable": 1, "ProxyServer": "127.0.0.1:7890"})
    res, st = restore_proxy(p, be)
    assert res == "ok" and st["ProxyServer"] == "127.0.0.1:7890"

    # ── 假的 PowerShell: 进程 + 网卡
    nic = {"以太网": True, "WLAN": False}       # True = 被禁用
    ran = []

    def fake_ps(cmd, timeout=60):
        ran.append(cmd)
        if "Win32_Process" in cmd:
            assert p.main_py.lower() in cmd
            return 0, f"4321 pythonw\n{os.getpid()} python\n"
        if "Enable-NetAdapter" in cmd:
            for k in nic:
                nic[k] = False
            return 0, ""
        if "Get-NetAdapter" in cmd:
            return 0, "\n".join(k for k, v in nic.items() if v)
        return 0, ""

    assert find_oit_processes(p, fake_ps) == [(4321, "pythonw")], "要排除自己"
    assert disabled_adapters(fake_ps) == ["以太网"]
    killed = []
    spawned = []
    logs = []
    fw_calls = []

    def fw_fake(args, timeout=30):              # 不碰真的防火墙: 规则都不在
        fw_calls.append(args)
        return 1, ""
    be = MemoryBackend({"ProxyEnable": 1, "ProxyServer": "127.0.0.1:17890"})
    ok = run_uninstall(p, True, lambda t, lv: logs.append((lv, t)), ps=fake_ps,
                       backend=be, kill_run=lambda a: killed.append(a) or 0,
                       spawn=spawned.append, fw_run=fw_fake, task_run=lambda a, timeout=30: (1, ""))
    assert ok, logs
    assert fw_calls and all(c[:3] == ["netsh", "advfirewall", "firewall"] for c in fw_calls)
    assert killed and killed[0][:3] == ["taskkill", "/PID", "4321"] and "/T" in killed[0]
    assert not proxy_points_to_oit(be.read())
    assert nic == {"以太网": False, "WLAN": False}
    assert not os.path.exists(p.data_dir) and not os.path.exists(p.old_dir)
    assert not os.path.exists(p.legacy_file)
    assert spawned and "-EncodedCommand" in spawned[0]
    script = base64.b64decode(spawned[0][-1]).decode("utf-16-le")
    assert ps_quote(prog) in script and str(os.getpid()) in script
    assert os.path.isdir(prog), "程序文件夹要等卸载程序退出后才删"

    # ── 数据一定会删 (没有保留数据的选项)
    p = fresh()
    ok = run_uninstall(p, False, lambda t, lv: None, ps=fake_ps,
                       backend=MemoryBackend({"ProxyEnable": 0}), kill_run=lambda a: 0, fw_run=fw_fake, task_run=lambda a, timeout=30: (1, ""))
    assert ok and not os.path.exists(p.data_dir) and os.path.isdir(prog)
    p = fresh()

    # ── setup.exe 装的 (install.json): 快捷方式和系统里的"软件"注册一起清掉
    if sys.platform == "win32":
        import winreg
        reg_path = r"Software\OIT-uninstall-selftest"
        lnk = os.path.join(tmp, "OIT.lnk")
        open(lnk, "w").close()
        registration.write_marker(prog, {"version": "1", "python": sys.executable, "shortcuts": [lnk]})
        assert registration.register(prog, "1", sys.executable, 1, winreg.HKEY_CURRENT_USER, reg_path)
        try:
            ok = run_uninstall(p, False, lambda t, lv: None, ps=fake_ps, backend=MemoryBackend({"ProxyEnable": 0}),
                               kill_run=lambda a: 0, fw_run=fw_fake, task_run=lambda a, timeout=30: (1, ""),
                               reg_root=winreg.HKEY_CURRENT_USER, reg_path=reg_path)
            assert ok and not os.path.exists(lnk)
            assert registration.registered_version(winreg.HKEY_CURRENT_USER, reg_path) == ""
        finally:
            os.remove(registration.marker_path(prog))
            registration.unregister(winreg.HKEY_CURRENT_USER, reg_path)
            try:
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, reg_path, 0, 0)
            except OSError:
                pass
        p = fresh()

    # ── 网卡启用失败 / 进程结束失败 → 报告未完成
    def stuck_ps(cmd, timeout=60):
        if "Win32_Process" in cmd:
            return 0, "99 python"
        if "Get-NetAdapter" in cmd and "Enable" not in cmd:
            return 0, "以太网"
        return 1, "denied"
    ok = run_uninstall(p, False, lambda t, lv: None, ps=stuck_ps,
                       backend=MemoryBackend({}), kill_run=lambda a: 1, fw_run=fw_fake, task_run=lambda a, timeout=30: (1, ""))
    assert not ok

    # ── 数据目录名字不对时不删 (环境变量异常的保护)
    weird = Paths(os.path.join(tmp, "Users"), prog)
    assert all(t[0] != weird.data_dir for t in weird.data_targets())

    # ── 不像程序文件夹的地方不删
    assert looks_like_program_dir(prog)
    assert not looks_like_program_dir(tmp)
    assert not looks_like_program_dir(os.path.abspath(os.sep))
    assert not schedule_folder_removal(tmp, spawn=lambda a: None)

    # ── 卸载前请绑定的设备清空数据并解除绑定 (读 sync_state.json)
    p = fresh()
    with open(os.path.join(p.data_dir, "sync_state.json"), "w", encoding="utf-8") as f:
        json.dump({"device": {"id": "me"}, "peers": {"a": {"key": "00", "addr": "x", "port": 1},
                                                     "b": {"key": "01", "addr": "y", "port": 2}}}, f)
    sent = []
    assert forget_peers(p, lambda mid, peer: sent.append((mid, peer["addr"])) or peer["addr"] == "x") == 1
    assert sent == [("me", "x"), ("me", "y")]
    assert forget_peers(Paths(os.path.join(tmp, "none"), prog), lambda *a: True) == 0

    shutil.rmtree(tmp, ignore_errors=True)
    return "uninstall selftest OK"


if __name__ == "__main__":
    main()
