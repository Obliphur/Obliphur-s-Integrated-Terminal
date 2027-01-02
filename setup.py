"""
OIT 安装程序 (MECHANICS.md 16.4)
──────────────────────────────────────────────────────
release 里的 setup.exe 就是这个文件用 PyInstaller 打包出来的 (release.py 做, 程序文件打成 payload.zip 一起放进 exe).
运行 setup.exe:
  1. 要管理员权限 (写 Program Files 和注册表; OIT 本身也要管理员);
  2. 检查依赖: OIT 需要 Python 3.10+. 电脑上没有就从 python.org 下载官方安装包 (核对数字签名是 Python Software Foundation 才运行),
     静默装一份 (所有用户, 不改 PATH, 不抢 .py 的关联); pywin32 和蓝牙 MIDI 支持用 pip 按需安装;
  3. 把程序文件复制到安装位置 (默认 C:\\Program Files\\OIT; 同一个位置再装一遍 = 升级, 数据不动) 并预编译;
  4. 注册成系统里的软件 (registration.py): 设置 → 应用 里有 OIT, 卸载按钮运行 uninstall.py; 可选桌面 / 开始菜单快捷方式;
  5. 可选: 装完直接打开 OIT.
OIT 正在运行时不装 (关闭 OIT 会断网又恢复, 升级请用 OIT 自带的更新; 见 MECHANICS 16).

    setup.exe                        图形界面
    setup.exe /S [/D=安装位置]       静默安装 (没有界面, 日志在 %TEMP%\\oit-setup.log)
      选项  /nodesktop /nostart 不建桌面 / 开始菜单快捷方式   /nopython 没有 Python 也不去下载   /nopip 不装可选依赖
             /nobluetoothmidi 不装蓝牙 MIDI 支持   /run 装完打开 OIT
    python setup.py --version-index  生成 build/setup/version-index.md
    python setup.py --selftest       自检 (不真的安装)
    python setup.py --payload 文件   用 git 里跟踪的文件打出 payload.zip (release.py 用)
"""

import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import tempstore
import threading
import time
import urllib.request
import zipfile

import registration

HERE = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "Obliphur's Integrated Terminal"
DEFAULT_DIR = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "OIT")
PYTHON_VERSION = "3.13.17"
BLUETOOTH_MIDI_PACKAGES = (
    "winrt-runtime==4.2.0",
    "winrt-Windows.Devices.Midi==4!10.0.28000.2957",
    "winrt-Windows.Devices.Enumeration==4!10.0.28000.2957",
)
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-amd64.exe"
PYTHON_SIGNER = "Python Software Foundation"
MIN_PYTHON = (3, 10)
MAX_PYTHON_DOWNLOAD = 80 * 1024 * 1024
NO_WINDOW = 0x08000000
LOG_FILE = os.path.join(tempstore.root(), "setup", "oit-setup.log")      # 日志放在 OIT 的临时文件夹里
# 不进安装包的东西 (和 updater.SKIP_DIRS 一致, 再加上只在开发时用的)
SKIP_TOP = {"mc_bridge", "Android version", "personas", ".git", ".github", "__pycache__", ".vscode", ".idea", "_review", "build", "dist"}
SKIP_FILES = {".gitignore", ".gitattributes", "setup.py", "make_icon.py", "closed_test.bat"}
PYTHON_CHECK = ("import sys, sqlite3, ssl, ctypes, winreg, json, socket, http.server; "
                "print(sys.version_info[0], sys.version_info[1], sys.executable)")

TEXT = {
    "title": ("OIT 安装程序", "OIT Setup"),
    "dir": ("安装位置", "Install location"),
    "browse": ("浏览…", "Browse…"),
    "desktop": ("桌面快捷方式", "Desktop shortcut"),
    "start": ("开始菜单快捷方式", "Start menu shortcut"),
    "pywin32": ("安装可选依赖库 pywin32 (需要联网, 装不上不影响使用)", "Install optional library pywin32 (needs internet; OK if it fails)"),
    "bluetooth_midi": ("安装蓝牙 MIDI 支持 (需要 Python 3.11+, 可稍后重装启用)", "Install Bluetooth MIDI support (requires Python 3.11+; can be enabled later)"),
    "run": ("安装完成后打开 OIT", "Launch OIT when finished"),
    "install": ("安装", "Install"),
    "close": ("关闭", "Close"),
    "cancel": ("取消", "Cancel"),
    "intro": ("将安装 Obliphur's Integrated Terminal {v}.\n需要 Python {p}+ ; 电脑上没有的话会从 python.org 下载安装官方版本.",
              "This installs Obliphur's Integrated Terminal {v}.\nIt needs Python {p}+; if missing, the official build is downloaded from python.org."),
    "running": ("OIT 正在运行. 关闭 OIT 会断开 / 恢复网络, 请先在 OIT 里退出 (升级可以用设置里的\"检查更新\"), 再运行安装程序.",
                "OIT is running. Closing it toggles the network, so exit OIT first (to upgrade, use Check for updates in its settings), then run setup again."),
    "git": ("这个文件夹是 git 仓库 (开发版本), 不能装在这里.", "This folder is a git repository (a development checkout); cannot install here."),
    "step_check": ("检查 Python …", "Checking Python …"),
    "py_found": ("Python {v}: {p}", "Python {v}: {p}"),
    "py_missing": ("没有找到 Python {p}+ , 从 python.org 下载 {v} …", "Python {p}+ not found; downloading {v} from python.org …"),
    "py_download": ("下载 Python 安装包 {n}%", "Downloading the Python installer {n}%"),
    "py_sig": ("核对安装包的数字签名 …", "Verifying the installer's signature …"),
    "py_badsig": ("安装包的数字签名不是 Python Software Foundation, 已放弃.", "The installer is not signed by Python Software Foundation; aborted."),
    "py_install": ("安装 Python (几分钟) …", "Installing Python (a few minutes) …"),
    "py_fail": ("没能安装 Python ({e}). 请手动安装 Python {p}+ 后再运行安装程序.", "Could not install Python ({e}). Install Python {p}+ yourself and run setup again."),
    "step_pip": ("安装可选依赖库 pywin32 …", "Installing optional library pywin32 …"),
    "step_bluetooth_midi": ("安装 Windows 蓝牙 MIDI 支持 …", "Installing Windows Bluetooth MIDI support …"),
    "bluetooth_midi_fail": ("蓝牙 MIDI 支持没装上 (普通 MIDI 输入仍可用).", "Bluetooth MIDI support was not installed; other MIDI inputs remain available."),
    "bluetooth_midi_python": ("蓝牙 MIDI 支持需要 Python 3.11+; 当前版本不安装.", "Bluetooth MIDI support requires Python 3.11+; skipped for this Python version."),
    "token_fail": ("没能留下\"这是安装\"的令牌: 第一次启动时 OIT 会把这次安装当成源码被改过, 清掉数据! 请先备份数据文件夹, 或把这条日志发给开发者.",
                   "Could not leave the \"this is an install\" token: on first start OIT will treat this install as modified source and wipe its data! Back up the data folder first, or send this log to the developer."),
    "pip_fail": ("pywin32 没装上 (不影响使用).", "pywin32 was not installed (OIT works without it)."),
    "step_copy": ("复制程序文件到 {d} …", "Copying program files to {d} …"),
    "step_compile": ("预编译 …", "Precompiling …"),
    "step_reg": ("注册到系统 (设置 → 应用) …", "Registering with Windows (Settings → Apps) …"),
    "reg_fail": ("注册失败: 需要管理员权限.", "Registration failed: administrator rights are required."),
    "step_lnk": ("建快捷方式 …", "Creating shortcuts …"),
    "run_fail": ("没能自动打开 OIT ({e}); 用开始菜单 / 桌面上的 OIT 打开.", "Could not launch OIT automatically ({e}); use the Start menu / desktop shortcut."),
    "done": ("安装完成.", "Installation complete."),
    "failed": ("安装失败: {e}", "Installation failed: {e}"),
}


def lang() -> int:
    """0 = 中文, 1 = English (跟随系统界面语言)."""
    try:
        return 0 if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0xFF) == 0x04 else 1
    except Exception:
        return 1


def t(key: str, **kw) -> str:
    s = TEXT[key][lang()]
    return s.format(**kw) if kw else s


class SetupError(Exception):
    pass


# ---------- 发布时的本地版本索引 ----------

VERSION_NOTES = {
    "1.0.1167": "课程模块增加可选检验模型：完整独立解题、生成解析并修正题目；所有工具配图生成后截图核对，必要时改用绘图工具或生图模型。",
    "1.0.1117": "按天分摊跨日学习时长，固定小屋自检日程，生成版本索引",
    "1.0.1116": "合并重复的检验证据，保留分项答案和统计",
    "1.0.1115": "同步双端的课程进度和独立检验记录",
    "1.0.1114": "修复延迟复习冲突、判分一致性和争议记录保留",
}


def version_index(root: str = HERE) -> str:
    """从已提交的版本号和相邻版本的文件差异生成索引，保留合并分支上的中间版本。"""
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, timeout=30,
                                       encoding="utf-8", errors="replace", stderr=subprocess.PIPE)

    log = git("log", "-60", "--full-history", "--diff-merges=first-parent", "--format=%x00%H",
              "-U0", "-G^APP_VERSION", "--", "config.py")
    versions = {}
    for entry in log.split("\0")[1:]:
        commit, _, patch = entry.partition("\n")
        match = re.search(r'^\+APP_VERSION\s*=\s*"(\d+\.\d+\.\d+)"', patch, re.M)
        if match:
            versions.setdefault(match[1], commit)
    if not versions:
        raise SetupError("Git 历史中未找到版本号")

    lines = ["# OIT 版本索引", "", "| 版本 | 提交 | 涉及模块 | 主要修改或文件 |", "|---|---|---|---|"]
    entries = list(versions.items())
    for i, (version, commit) in enumerate(entries[:20]):
        if i + 1 < len(entries):
            changes = git("diff", "--name-only", "-z", entries[i + 1][1], commit)
        else:
            changes = git("diff-tree", "--root", "--no-commit-id", "-r", "--name-only", "-z", commit)
        paths = [p for p in changes.split("\0") if p and p not in ("config.py", "Android version/app/build.gradle.kts")]
        modules = sorted({"安卓" if p.startswith("Android version/") else p.split("/")[0] for p in paths})
        names = list(dict.fromkeys(os.path.basename(p) for p in paths))
        summary = VERSION_NOTES.get(version) or "、".join(names[:6]) or "版本配置"
        if version not in VERSION_NOTES and len(names) > 6:
            summary += f" 等，共 {len(paths)} 个文件"
        lines.append(f"| {version} | {commit[:10]} | {'、'.join(modules) or '配置'} | {summary} |")
    return "\n".join(lines) + "\n"


def write_version_index(directory: str, root: str = HERE):
    text = version_index(root)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "version-index.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"版本索引已写入 {path}")


# ---------- 安装包里的程序文件 ----------

# 房间页直接依赖视口适配器。仅自检允许从工作树补齐这组固定文件，正式打包仍须全部受 Git 管理。
MC_MODULES = frozenset({
    'mc_catalog.py', 'mc_download.py', 'mc_host.py', 'mc_identity.py', 'mc_process.py',
    'mc_resources.py', 'mc_runtime.py', 'mc_session.py', 'pages/room_mc.py',
    'pages/settings_page/web_mc.py',
})


def _check_mc_payload(root, files):
    # 仅源码打包阶段使用。未启用可照常分发二维版，候选件和半套正式件均不入包。
    from pathlib import Path
    import mc_catalog as catalog
    base = Path(root).resolve()
    if base != catalog.BASE:
        raise SetupError('打包目录与受管组件校验器不一致')
    manifest = 'mc_manifest.lock.json'
    required = {manifest, catalog.BRIDGE}
    artifacts = {p for p in files if os.path.basename(p).lower().startswith(
        ('oit-bridge-', 'mc_manifest.', 'fabric-sha256.'))}
    if artifacts != (required if catalog.LOCK_SHA256 else set()):
        raise SetupError('资源锁与桥必须配套纳入版本管理，且不得包含候选件')
    if not catalog.LOCK_SHA256:
        return
    try:
        raw = catalog._local(base / manifest).read_bytes()
        lock = catalog._validated(raw, catalog.LOCK_SHA256)
        catalog._verified_bridge(base / catalog.BRIDGE, lock['bridge_sha256'])
    except (OSError, ValueError, TypeError, KeyError, AttributeError, catalog.Missing) as exc:
        raise SetupError('受管资源锁或桥校验失败') from exc


def tracked_files(root: str = HERE, *, preview=False):
    """要装的程序文件 (git 跟踪的, 去掉安卓版和开发用的). 相对路径, 用 / 分隔."""
    r = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, timeout=60)
    if r.returncode != 0:
        raise SetupError("git ls-files failed")
    out = []
    for p in r.stdout.decode("utf-8").split("\0"):
        if not p or p.split("/")[0] in SKIP_TOP or p in SKIP_FILES or p.endswith((".pyc", ".pyo")):
            continue
        out.append(p)
    for name in sorted(MC_MODULES):
        path = os.path.join(root, name)
        if not os.path.isfile(path) or os.path.realpath(path) != os.path.join(os.path.realpath(root), name.replace('/', os.sep)):
            raise SetupError('受管模块缺失或路径异常：' + name)
        if name not in out:
            if not preview:
                raise SetupError('受管模块尚未纳入版本管理：' + name)
            out.append(name)
    _check_mc_payload(root, out)
    return out


def build_payload(zip_path: str, root: str = HERE, *, preview=False) -> int:
    """把程序文件打成 payload.zip. 返回文件数."""
    files = tracked_files(root, preview=preview)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(os.path.join(root, p), p)
    # 发布用的索引留在构建目录，不随安装包分发，也不因历史缺失阻断打包。
    output = os.path.dirname(os.path.abspath(zip_path))
    release_dir = os.path.abspath(os.path.join(root, "build", "setup"))
    if os.path.normcase(output) == os.path.normcase(release_dir):
        try:
            write_version_index(output, root)
        except (OSError, subprocess.SubprocessError, SetupError) as exc:
            print(f"未生成版本索引，{exc}")
    return len(files)


def payload_path() -> str:
    base = getattr(sys, "_MEIPASS", None)
    return os.path.join(base, "payload.zip") if base else os.path.join(HERE, "payload.zip")


def payload_version(zip_path: str) -> str:
    with zipfile.ZipFile(zip_path) as z:
        text = z.read("config.py").decode("utf-8", "replace")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else "?"


def extract(zip_path: str, dest: str, log=lambda s: None) -> int:
    """解压到 dest (覆盖同名文件, 不删多出来的). 返回文件数."""
    os.makedirs(dest, exist_ok=True)
    n = 0
    root = os.path.abspath(dest)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            target = os.path.abspath(os.path.join(dest, info.filename))
            if os.path.commonpath([root, target]) != root:
                raise SetupError("unsafe path in the package: " + info.filename)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            n += 1
    return n


_TOKEN_CODE = ("import sys; sys.path.insert(0, sys.argv[1]); import srcguard; sys.exit(0 if srcguard.issue_token(sys.argv[1]) else 1)")


def issue_source_token(dest: str, python: str = "", run=subprocess.run) -> bool:
    """装好 / 修复之后: 用 DPAPI 封一个"现在这些程序文件是安装程序装的"的令牌, OIT 下次启动时据此知道程序文件的变化是安装, 不是被人改的 (srcguard.py).
    1.0.374 的坑: setup.exe 是 PyInstaller 打的, 只带了它自己 import 的标准库, srcguard / continuity 需要的 secrets / hmac 不在里面,
    在 exe 里 import 失败, 异常被吞掉, 令牌没发出去 → OIT 以为源码被改了, 清了数据. 所以优先让装好的那个 Python (有完整标准库) 来发令牌; 发不出去才在本进程里试, 都不行返回 False (调用方要告诉用户)."""
    if python:
        try:
            r = run([python, "-c", _TOKEN_CODE, dest], capture_output=True, timeout=120, creationflags=NO_WINDOW)
            if r.returncode == 0:
                return True
        except Exception:
            pass
    sys.path.insert(0, dest)
    try:
        import importlib
        return bool(importlib.import_module("srcguard").issue_token(dest))
    except Exception:
        return False
    finally:
        try:
            sys.path.remove(dest)
        except ValueError:
            pass
        for m in ("srcguard", "continuity"):
            sys.modules.pop(m, None)


def dir_size_kb(path: str) -> int:
    total = 0
    for r, _d, fs in os.walk(path):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return total // 1024


# ---------- Python ----------

def python_info(python: str, run=subprocess.run):
    """能用就返回 (主版本, 次版本, 真实路径), 否则 None (版本太低 / 是个 Microsoft Store 的空壳 ……)."""
    if not python or not os.path.isfile(python):
        return None
    try:
        r = run([python, "-c", PYTHON_CHECK], capture_output=True, timeout=30, creationflags=NO_WINDOW)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    m = re.match(r"(\d+) (\d+) (.+)", (r.stdout or b"").decode("utf-8", "replace").strip())
    if not m or (int(m.group(1)), int(m.group(2))) < MIN_PYTHON:
        return None
    return int(m.group(1)), int(m.group(2)), m.group(3).strip()


def python_candidates():
    """可能的 python.exe: 注册表 (PEP 514, 所有用户 + 当前用户), py 启动器, PATH."""
    out = []
    if sys.platform == "win32":
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(root, r"Software\Python\PythonCore", 0, winreg.KEY_READ | view) as core:
                        i = 0
                        while True:
                            try:
                                ver = winreg.EnumKey(core, i)
                            except OSError:
                                break
                            i += 1
                            try:
                                with winreg.OpenKey(core, ver + r"\InstallPath", 0, winreg.KEY_READ | view) as k:
                                    try:
                                        exe = winreg.QueryValueEx(k, "ExecutablePath")[0]
                                    except OSError:
                                        exe = os.path.join(winreg.QueryValueEx(k, "")[0], "python.exe")
                                    out.append(exe)
                            except OSError:
                                pass
                except OSError:
                    pass
        try:
            r = subprocess.run(["py", "-0p"], capture_output=True, timeout=20, creationflags=NO_WINDOW)
            for line in (r.stdout or b"").decode("utf-8", "replace").splitlines():
                m = re.search(r"([A-Za-z]:\\.*?python\.exe)\s*$", line.strip(), re.I)
                if m:
                    out.append(m.group(1))
        except Exception:
            pass
    w = shutil.which("python")
    if w:
        out.append(w)
    seen, res = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            res.append(p)
    return res


def find_python(candidates=None, run=subprocess.run):
    """最合适的 Python: (python.exe, (主, 次)), 没有 None. 版本高的优先; 要求同目录有 pythonw.exe."""
    best = None
    for c in (python_candidates() if candidates is None else candidates):
        info = python_info(c, run)
        if not info:
            continue
        exe = info[2]
        if not os.path.exists(os.path.join(os.path.dirname(exe), "pythonw.exe")) and not os.path.exists(os.path.join(os.path.dirname(c), "pythonw.exe")):
            continue
        if best is None or info[:2] > best[1]:
            best = (registration.launchable_python(c if os.path.isfile(c) else exe), info[:2])
    return best


def download(url: str, dest: str, progress=lambda n: None):
    req = urllib.request.Request(url, headers={"User-Agent": "OIT-setup"})
    total = done = 0
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            done += len(chunk)
            if done > MAX_PYTHON_DOWNLOAD:
                raise SetupError("download too large")
            f.write(chunk)
            if total:
                progress(done * 100 // total)


def signature_ok(path: str, run=subprocess.run) -> bool:
    """安装包的 Authenticode 签名有效, 而且签名人是 Python Software Foundation."""
    script = ("$s = Get-AuthenticodeSignature -LiteralPath '" + path.replace("'", "''") + "'; "
              "[Console]::OutputEncoding=[Text.Encoding]::UTF8; \"$($s.Status)|$($s.SignerCertificate.Subject)\"")
    r = run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=60, creationflags=NO_WINDOW)
    out = (r.stdout or b"").decode("utf-8", "replace").strip()
    return out.startswith("Valid|") and PYTHON_SIGNER in out


def install_python(log, progress, tmp: str) -> None:
    os.makedirs(tmp, exist_ok=True)
    exe = os.path.join(tmp, f"python-{PYTHON_VERSION}-amd64.exe")
    download(PYTHON_URL, exe, progress)
    log(t("py_sig"))
    if not signature_ok(exe):
        os.remove(exe)
        raise SetupError(t("py_badsig"))
    log(t("py_install"))
    r = subprocess.run([exe, "/quiet", "InstallAllUsers=1", "PrependPath=0", "Include_launcher=0", "Include_test=0",
                        "Include_doc=0", "Shortcuts=0", "Include_tcltk=1", "Include_pip=1", "AssociateFiles=0"],
                       timeout=1800, creationflags=NO_WINDOW)
    if r.returncode not in (0, 3010):
        raise SetupError(f"exit code {r.returncode}")


def ensure_python(opts: dict, log, progress, tmp: str):
    """(python.exe, 是不是这次装的)."""
    log(t("step_check"))
    found = find_python()
    if found:
        log(t("py_found", v="%d.%d" % found[1], p=found[0]))
        return found[0], False
    if not opts.get("python", True):
        raise SetupError(t("py_fail", e="--nopython", p="%d.%d" % MIN_PYTHON))
    log(t("py_missing", p="%d.%d" % MIN_PYTHON, v=PYTHON_VERSION))
    try:
        install_python(log, progress, tmp)
    except SetupError as e:
        raise SetupError(t("py_fail", e=e, p="%d.%d" % MIN_PYTHON))
    except Exception as e:
        raise SetupError(t("py_fail", e=f"{type(e).__name__}: {e}", p="%d.%d" % MIN_PYTHON))
    found = find_python()
    if not found:
        raise SetupError(t("py_fail", e="not found after installing", p="%d.%d" % MIN_PYTHON))
    log(t("py_found", v="%d.%d" % found[1], p=found[0]))
    return found[0], True


def install_bluetooth_midi(python: str, log, run=subprocess.run) -> bool:
    """PyWinRT 仅支持 Python 3.11+，安装失败不影响其他 MIDI 输入。"""
    info = python_info(python)
    if not info or info[:2] < (3, 11):
        log(t("bluetooth_midi_python"))
        return False
    log(t("step_bluetooth_midi"))
    try:
        result = run([python, "-m", "pip", "install", "--disable-pip-version-check",
                      *BLUETOOTH_MIDI_PACKAGES], capture_output=True, timeout=600, creationflags=NO_WINDOW)
        if result.returncode == 0:
            return True
    except Exception:
        pass
    log(t("bluetooth_midi_fail"))
    return False


# ---------- 注册 / 快捷方式 ----------

def oit_running() -> bool:
    try:
        import instance
        return instance.exists()
    except Exception:
        return False


def make_shortcut(lnk: str, python: str, program_dir: str) -> bool:
    import shortcut
    os.makedirs(os.path.dirname(lnk), exist_ok=True)
    ico = os.path.join(program_dir, "oit.ico")
    script = shortcut.build_script(lnk, registration.pythonw_of(python), f'"{os.path.join(program_dir, "main.py")}"',
                                   program_dir, APP_NAME, ico if os.path.exists(ico) else "")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=60, creationflags=NO_WINDOW)
    return os.path.exists(lnk)


def launch_oit(python: str, program_dir: str):
    subprocess.Popen([registration.pythonw_of(python), os.path.join(program_dir, "main.py")], cwd=program_dir,
                     close_fds=True, creationflags=NO_WINDOW | 0x00000008)


# ---------- 安装 ----------

def install(opts: dict, log=print, progress=lambda n: None, zip_path: str = None) -> dict:
    """opts: dir, desktop, start, pip, python, run. 返回 install.json 的内容. 失败抛 SetupError."""
    dest = os.path.abspath(opts.get("dir") or DEFAULT_DIR)
    zip_path = zip_path or payload_path()
    if oit_running():
        raise SetupError(t("running"))
    if os.path.isdir(os.path.join(dest, ".git")):
        raise SetupError(t("git"))
    version = payload_version(zip_path)
    tmp = tempstore.path("setup", "download")          # 下载的 Python 安装包放在 OIT 的临时文件夹里
    try:
        python, installed_python = ensure_python(opts, log, progress, tmp) if opts.get("python_exe") is None else (opts["python_exe"], False)
        if opts.get("pip", True) and opts.get("python_exe") is None:
            log(t("step_pip"))
            try:
                r = subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", "pywin32"],
                                   capture_output=True, timeout=600, creationflags=NO_WINDOW)
                if r.returncode != 0:
                    log(t("pip_fail"))
            except Exception:
                log(t("pip_fail"))
            if opts.get("bluetooth_midi", True):
                install_bluetooth_midi(python, log)
        log(t("step_copy", d=dest))
        n = extract(zip_path, dest, log)
        log(f"{n} files")
        if not issue_source_token(dest, python):
            log(t("token_fail"))
        if opts.get("compile", True):
            log(t("step_compile"))
            try:
                subprocess.run([python, "-m", "compileall", "-q", dest], capture_output=True, timeout=300, creationflags=NO_WINDOW)
            except Exception:
                pass
        links = []
        if opts.get("desktop") or opts.get("start"):
            log(t("step_lnk"))
            import shortcut
            for want, folder in ((opts.get("desktop"), shortcut.desktop_dir), (opts.get("start"), shortcut.start_menu_dir)):
                if want:
                    lnk = os.path.join(folder(), shortcut.SHORTCUT_NAME)
                    if make_shortcut(lnk, python, dest):
                        links.append(lnk)
        size = dir_size_kb(dest)
        marker = {"version": version, "python": python, "installed_python": installed_python, "shortcuts": links,
                  "size_kb": size, "installed_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        registration.write_marker(dest, marker)
        if opts.get("register", True):
            log(t("step_reg"))
            if not registration.register(dest, version, python, size):
                raise SetupError(t("reg_fail"))
        if opts.get("run"):
            try:
                launch_oit(python, dest)
            except OSError as e:               # 打不开不算安装失败: 已经装好了
                log(t("run_fail", e=e))
        log(t("done"))
        return marker
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------- 命令行 / 界面 ----------

def parse_args(argv) -> dict:
    o = {"silent": False, "dir": None, "desktop": True, "start": True, "pip": True,
         "bluetooth_midi": True, "python": True, "run": False}
    for a in argv:
        low = a.lower()
        if low in ("/s", "/silent", "/quiet", "-s"):
            o["silent"] = True
        elif low.startswith("/d="):
            o["dir"] = a[3:].strip('"')
        elif low == "/nodesktop":
            o["desktop"] = False
        elif low == "/nostart":
            o["start"] = False
        elif low == "/nopip":
            o["pip"] = False
        elif low == "/nobluetoothmidi":
            o["bluetooth_midi"] = False
        elif low == "/nopython":
            o["python"] = False
        elif low == "/run":
            o["run"] = True
    return o


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_self():
    """没打包成 exe 直接 python setup.py 运行时: 以管理员身份重新打开 (打包后的 exe 清单里已经要求管理员)."""
    exe = sys.executable
    ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, " ".join(f'"{a}"' for a in sys.argv), None, 1)


def run_silent(opts: dict) -> int:
    tempstore.path("setup")                       # 静默安装的日志目录 (setup.py 不开界面时用它看失败原因)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        def log(s):
            f.write(s + "\n")
            f.flush()
        try:
            install(opts, log)
            return 0
        except Exception as e:
            log(t("failed", e=e))
            return 1


def run_gui(opts: dict):
    """零 Tkinter 安装向导（基于 Win32WebViewWindow + LocalWebServer）。"""
    import json
    from pages.webview2_host import LocalWebServer
    from win32_shell import Win32WebViewWindow
    import win32_dialogs

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        version = payload_version(payload_path())
    except Exception:
        version = "?"

    state = {
        "dir": opts.get("dir") or DEFAULT_DIR,
        "desktop": bool(opts.get("desktop", True)),
        "start": bool(opts.get("start", True)),
        "pip": bool(opts.get("pip", True)),
        "bluetooth_midi": bool(opts.get("bluetooth_midi", False)),
        "run": True,
        "busy": False,
        "done": False,
        "ok": None,
        "logs": [],
        "intro": t("intro", v=version, p="%d.%d" % MIN_PYTHON),
    }
    lock = threading.Lock()
    html = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>OIT Setup</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  html,body{height:100%;background:#f5f4ed;color:#1f302b;font-family:"Microsoft YaHei UI","Segoe UI",sans-serif;font-size:13.5px}
  body{display:flex;flex-direction:column;padding:18px 20px;gap:10px}
  .intro{line-height:1.5;white-space:pre-wrap}
  .row{display:flex;gap:8px;align-items:center}
  input[type=text]{flex:1;border:1px solid #d8ded0;background:#fffef9;border-radius:8px;padding:7px 10px;font:inherit}
  .opts{display:flex;flex-direction:column;gap:5px}
  label{display:flex;gap:8px;align-items:center;cursor:pointer}
  pre{flex:1;overflow:auto;background:#fffef9;border:1px solid #d8ded0;border-radius:8px;padding:10px;font-family:Consolas,monospace;font-size:12px;white-space:pre-wrap}
  .foot{display:flex;justify-content:flex-end;gap:8px}
  button{border:1px solid #d8ded0;background:#fffef9;color:#1f302b;border-radius:8px;padding:7px 16px;font:inherit;cursor:pointer}
  button.primary{background:#243d33;border-color:#243d33;color:#fffdf3;font-weight:600}
  button:disabled{opacity:.45;cursor:not-allowed}
</style></head><body>
  <div id="intro" class="intro"></div>
  <div class="row"><input id="dir" type="text" /><button id="browseBtn">浏览…</button></div>
  <div class="opts">
    <label><input id="desktop" type="checkbox" /> 桌面快捷方式</label>
    <label><input id="start" type="checkbox" /> 开始菜单快捷方式</label>
    <label><input id="pip" type="checkbox" /> 安装可选依赖库 pywin32</label>
    <label><input id="bt" type="checkbox" /> 安装蓝牙 MIDI 支持</label>
    <label><input id="run" type="checkbox" /> 安装完成后打开 OIT</label>
  </div>
  <pre id="log"></pre>
  <div class="foot"><button id="cancelBtn">取消</button><button class="primary" id="goBtn">安装</button></div>
<script>
const TOKEN=__TOKEN__;
async function post(b){return (await fetch('/api/action?token='+encodeURIComponent(TOKEN),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)})).json();}
function render(s){
  document.getElementById('intro').textContent=s.intro||'';
  const dir=document.getElementById('dir'); if(document.activeElement!==dir) dir.value=s.dir||'';
  document.getElementById('desktop').checked=!!s.desktop;
  document.getElementById('start').checked=!!s.start;
  document.getElementById('pip').checked=!!s.pip;
  document.getElementById('bt').checked=!!s.bluetooth_midi;
  document.getElementById('run').checked=!!s.run;
  const log=document.getElementById('log'); log.textContent=(s.logs||[]).join('\n'); log.scrollTop=log.scrollHeight;
  const go=document.getElementById('goBtn');
  go.disabled=!!s.busy;
  go.textContent=s.done?'关闭':'安装';
}
async function load(){const j=await (await fetch('/api/state?token='+encodeURIComponent(TOKEN))).json();if(j&&j.ok)render(j.state);}
document.getElementById('browseBtn').onclick=async()=>{await post({type:'browse',dir:document.getElementById('dir').value});load();};
document.getElementById('cancelBtn').onclick=()=>post({type:'close'});
document.getElementById('goBtn').onclick=async()=>{
  await post({type:'go',dir:document.getElementById('dir').value,desktop:document.getElementById('desktop').checked,start:document.getElementById('start').checked,pip:document.getElementById('pip').checked,bluetooth_midi:document.getElementById('bt').checked,run:document.getElementById('run').checked});
  load();
};
load(); setInterval(load, 250);
</script></body></html>"""

    win_ref = {"win": None}
    srv = None

    def _state():
        with lock:
            return dict(state, logs=list(state["logs"]))

    def _action(body):
        act = str(body.get("type") or "")
        if act == "browse":
            picked = win32_dialogs.pick_directory(title=t("dir"), initialdir=str(body.get("dir") or state["dir"]))
            if picked:
                with lock:
                    state["dir"] = os.path.normpath(picked)
            return {"ok": True}
        if act == "close":
            if win_ref["win"] is not None:
                win_ref["win"].destroy()
            return {"ok": True}
        if act == "go":
            with lock:
                if state["done"]:
                    if win_ref["win"] is not None:
                        win_ref["win"].destroy()
                    return {"ok": True}
                if state["busy"]:
                    return {"ok": True}
                state.update(
                    busy=True,
                    dir=str(body.get("dir") or DEFAULT_DIR),
                    desktop=bool(body.get("desktop")),
                    start=bool(body.get("start")),
                    pip=bool(body.get("pip")),
                    bluetooth_midi=bool(body.get("bluetooth_midi")),
                    run=bool(body.get("run")),
                )
                o = dict(opts, dir=state["dir"], desktop=state["desktop"], start=state["start"],
                         pip=state["pip"], bluetooth_midi=state["bluetooth_midi"], run=state["run"])
            last = {"n": -1}
            def log(s):
                with lock:
                    state["logs"].append(str(s))
                if srv is not None:
                    srv.notify("update")
            def progress(n):
                if n // 10 != last["n"]:
                    last["n"] = n // 10
                    log(t("py_download", n=n))
            def work():
                ok = True
                try:
                    install(o, log, progress)
                except Exception as e:
                    ok = False
                    log(t("failed", e=e))
                with lock:
                    state.update(busy=False, done=True, ok=ok)
                if srv is not None:
                    srv.notify("update")
            threading.Thread(target=work, daemon=True).start()
            return {"ok": True}
        return {"ok": False}

    srv = LocalWebServer(
        html_provider=lambda tok: html.replace("__TOKEN__", json.dumps(tok)),
        get_state=_state,
        handle_action=_action,
        thread_name="oit-setup-web",
    )
    url = srv.start()
    win = Win32WebViewWindow(title=t("title"), width=640, height=500, resizable=False, on_close=srv.stop)
    win_ref["win"] = win
    ico = os.path.join(getattr(sys, "_MEIPASS", HERE), "oit.ico")
    if os.path.isfile(ico):
        win.set_icon(ico)
    win.navigate(url)
    win.run()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        print(_selftest())
        return 0
    if "--version-index" in argv:
        write_version_index(os.path.join(HERE, "build", "setup"))
        return 0
    if "--payload" in argv:
        print(build_payload(argv[argv.index("--payload") + 1]), "files")
        return 0
    opts = parse_args(argv)
    if sys.platform == "win32" and not is_admin():
        if opts["silent"]:
            return 1
        elevate_self()
        return 0
    if opts["silent"]:
        return run_silent(opts)
    run_gui(opts)
    return 0


# ---------- 自检 ----------

def _selftest():
    real_lad = os.environ.get("LOCALAPPDATA")
    global oit_running
    real_running = oit_running
    d = tempfile.mkdtemp()
    try:
        files = tracked_files(preview=True)
        assert "main.py" in files and "app.py" in files and "uninstall.py" in files and "registration.py" in files
        assert not any(f.startswith("Android version/") or f in ("setup.py", ".gitignore") for f in files)
        assert not any(f in ("config_local.py", "release.py", "release_token.txt") for f in files)
        assert not any(f.startswith(("personas/", "mc_bridge/")) for f in files)
        for candidate in ('mc_manifest.candidate.json', 'oit-bridge-1.0.0-intermediary-r2.jar'):
            try:
                _check_mc_payload(HERE, files + [candidate])
                raise AssertionError('候选资源不应入包')
            except SetupError:
                pass
        z = os.path.join(d, "payload.zip")
        assert build_payload(z, preview=True) == len(files)
        with zipfile.ZipFile(z) as archive:
            assert MC_MODULES.issubset(archive.namelist())
            for name in MC_MODULES:
                compile(archive.read(name), name, 'exec')
        index = version_index()
        rows = [row for row in index.splitlines() if row.startswith("| ")][1:]
        versions = [row.split("|")[1].strip() for row in rows]
        assert versions and len(versions) == len(set(versions))
        v = payload_version(z)
        assert re.match(r"\d+\.\d+\.\d+$", v), v
        # 解压: 文件都在, 路径穿越被拒绝
        dest = os.path.join(d, "prog")
        assert extract(z, dest) == len(files)
        assert os.path.isfile(os.path.join(dest, "main.py")) and os.path.isfile(os.path.join(dest, "config.py"))
        bad = os.path.join(d, "bad.zip")
        with zipfile.ZipFile(bad, "w") as zz:
            zz.writestr("../evil.txt", "x")
        try:
            extract(bad, os.path.join(d, "prog2"))
            raise AssertionError("路径穿越应该被拒绝")
        except SetupError:
            pass
        # 命令行
        o = parse_args(["/S", "/D=C:\\x y\\OIT", "/nodesktop", "/nopip", "/nobluetoothmidi", "/run"])
        assert o["silent"] and o["dir"] == "C:\\x y\\OIT" and not o["desktop"] and o["start"] and not o["pip"]
        assert not o["bluetooth_midi"] and o["run"]
        # Python 检测: 当前解释器可用; 假的不可用
        found = find_python([sys.executable])
        assert found is None or found[1] >= MIN_PYTHON
        assert python_info(os.path.join(d, "nope.exe")) is None
        fake_py = os.path.join(d, "python.exe")
        open(fake_py, "w").close()

        def run_old(*a, **k):
            return subprocess.CompletedProcess(a, 0, b"3 8 C:\\Py\\python.exe\n", b"")

        def run_ok(*a, **k):
            return subprocess.CompletedProcess(a, 0, b"3 12 " + fake_py.encode() + b"\n", b"")

        def run_stub(*a, **k):
            return subprocess.CompletedProcess(a, 9009, b"", b"Python was not found")
        assert python_info(fake_py, run_old) is None and python_info(fake_py, run_stub) is None
        assert python_info(fake_py, run_ok) == (3, 12, fake_py)
        install_logs = []
        pip_command = []

        def pip_run(args, **kwargs):
            pip_command.extend(args)
            return subprocess.CompletedProcess(args, 0)

        assert install_bluetooth_midi(sys.executable, install_logs.append, pip_run)
        assert pip_command[-len(BLUETOOTH_MIDI_PACKAGES):] == list(BLUETOOTH_MIDI_PACKAGES)
        old_logs = []
        assert not install_bluetooth_midi(
            "python-3.10.exe", old_logs.append,
            lambda *a, **k: (_ for _ in ()).throw(AssertionError("pip must not run")))
        assert old_logs == [t("bluetooth_midi_python")]
        open(os.path.join(d, "pythonw.exe"), "w").close()
        assert find_python([fake_py], run_ok) == (fake_py, (3, 12))
        # 签名检查: 只认有效 + Python Software Foundation
        sig = lambda s: (lambda *a, **k: subprocess.CompletedProcess(a, 0, s.encode(), b""))
        assert signature_ok("x.exe", sig("Valid|CN=Python Software Foundation, O=Python Software Foundation, C=US"))
        assert not signature_ok("x.exe", sig("Valid|CN=Somebody Else"))
        assert not signature_ok("x.exe", sig("NotSigned|"))
        # 整个安装流程 (不注册表, 不快捷方式, 不装 Python / pip, 不预编译)
        oit_running = lambda: False        # 本机真有 OIT 在运行也不影响自检
        os.environ["LOCALAPPDATA"] = os.path.join(d, "LocalAppData")      # 令牌写在这里, 不碰真正的
        prog = os.path.join(d, "Program Files", "OIT")
        m = install({"dir": prog, "python_exe": fake_py, "register": False, "compile": False, "pip": False, "desktop": False, "start": False},
                    lambda s: None, zip_path=z)
        assert m["version"] == v and m["python"] == fake_py and registration.read_marker(prog)["version"] == v
        assert os.path.isfile(os.path.join(prog, "main.py"))
        # 令牌: 用完整的 Python 发 (1.0.374: exe 里缺 secrets / hmac, 在 exe 里发不出, OIT 把安装当成源码被改, 清了数据), 而且发出来的令牌 srcguard 认得
        tok = os.path.join(d, "LocalAppData", "Obliphur", "OIT", "src_update.dat")
        assert issue_source_token(prog, sys.executable) and os.path.isfile(tok)
        os.remove(tok)
        assert not issue_source_token(prog, os.path.join(d, "no-such-python.exe"), run=lambda *a, **k: (_ for _ in ()).throw(OSError("x"))) or os.path.isfile(tok)
        # 再装一遍 = 升级: 不报错
        install({"dir": prog, "python_exe": fake_py, "register": False, "compile": False, "pip": False}, lambda s: None, zip_path=z)
        # git 仓库不能装
        os.makedirs(os.path.join(d, "repo", ".git"))
        try:
            install({"dir": os.path.join(d, "repo"), "python_exe": fake_py, "register": False}, lambda s: None, zip_path=z)
            raise AssertionError("git 仓库应该被拒绝")
        except SetupError:
            pass
        oit_running = lambda: True
        try:
            install({"dir": prog, "python_exe": fake_py, "register": False}, lambda s: None, zip_path=z)
            raise AssertionError("OIT 在运行时不能装")
        except SetupError:
            pass
        assert lang() in (0, 1) and t("done") and t("token_fail")
    finally:
        if real_lad is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = real_lad
        oit_running = real_running
        shutil.rmtree(d, ignore_errors=True)
    return "setup selftest OK"


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        import tempstore
        tempstore.session("setup_selftest")      # 自检的临时文件进会话目录, 退出即删
    sys.exit(main())
