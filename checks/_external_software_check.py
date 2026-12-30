"""外部软件部署：只用临时目录和安装器替身，不安装真实软件。"""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("external_software_check")

import configparser
import fnmatch
from pathlib import Path
import subprocess
import threading
from unittest.mock import patch

import config
import external_software as E
import i18n
from pages.settings_page import SettingsPage
from settings_manager import SettingsManager
from comm import Comm


base = Path(tempstore.mkdtemp("misc", prefix="external-check-"))
root_dir = base / "外部软件 with spaces"
root_dir.mkdir()
u = E.ExternalSoftware(str(base / "data"))
try:
    u.select_root("relative")
    raise AssertionError("不能保存相对路径")
except ValueError:
    pass
u.select_root(str(root_dir))
assert E.ExternalSoftware(str(base / "data")).root == str(root_dir)

obsidian_dir = base / "Obsidian"
obsidian_dir.mkdir()
(obsidian_dir / "Obsidian.exe").write_bytes(b"MZ")
try:
    u.select_obsidian_dir("relative")
    raise AssertionError("Obsidian 安装目录必须是包含 Obsidian.exe 的绝对路径")
except ValueError:
    pass
u.select_obsidian_dir(str(obsidian_dir))
assert u.obsidian_dir == str(obsidian_dir)
local_default = base / "LocalAppData" / "Programs" / "Obsidian"
local_default.mkdir(parents=True)
(local_default / "Obsidian.exe").write_bytes(b"MZ")
auto_obsidian = E.ExternalSoftware(str(base / "auto-data"))
with patch.dict(os.environ, {"LOCALAPPDATA": str(base / "LocalAppData")}, clear=False):
    assert auto_obsidian.obsidian_dir == str(local_default)

import json as _json
appdata_dir = base / "AppData"
obs_cfg = appdata_dir / "obsidian" / "obsidian.json"
obs_cfg.parent.mkdir(parents=True)
existing_vault = base / "existing-vault"
existing_vault.mkdir()
obs_cfg.write_text(_json.dumps({"vaults": {"1122334455667788": {"path": str(existing_vault), "ts": 1000, "open": True}}}), encoding="utf-8")
kb_vault = base / "sample_vault"
(kb_vault / ".obsidian").mkdir(parents=True)
card_md = kb_vault / "数学" / "示例.md"
card_md.parent.mkdir(parents=True)
card_md.write_text("# test\n", encoding="utf-8")
launched = []
def fake_popen(args, **kwargs):
    launched.append(args)

with patch.dict(os.environ, {"APPDATA": str(appdata_dir)}, clear=False), \
        patch.object(E.subprocess, "Popen", side_effect=fake_popen):
    # 未注册且 Obsidian 运行中：不修改 obsidian.json，不启动，报明确提示
    with patch.object(E, "_obsidian_running", return_value=True):
        try:
            u.open_obsidian(kb_vault)
            raise AssertionError("Obsidian 运行中打开未注册库应提示关闭或手动添加")
        except ValueError as err:
            assert str(kb_vault.resolve()) in str(err)
    assert not launched
    assert len(_json.loads(obs_cfg.read_text(encoding="utf-8"))["vaults"]) == 1

    # 未注册且 Obsidian 未运行：自动注册到 obsidian.json 并以 vault ID 启动
    with patch.object(E, "_obsidian_running", return_value=False):
        u.open_obsidian(kb_vault)
    cfg_after = _json.loads(obs_cfg.read_text(encoding="utf-8"))
    assert "1122334455667788" in cfg_after["vaults"]
    new_ids = [k for k in cfg_after["vaults"] if k != "1122334455667788"]
    assert len(new_ids) == 1
    new_id = new_ids[0]
    assert Path(cfg_after["vaults"][new_id]["path"]).resolve() == kb_vault.resolve()
    assert launched[-1] == [str(obsidian_dir / "Obsidian.exe"), f"obsidian://open?vault={new_id}"]

    # 已注册库内文件（即使 Obsidian 正在运行）：直接用 vault + file URI 打开
    with patch.object(E, "_obsidian_running", return_value=True):
        u.open_obsidian(card_md)
    assert launched[-1][0] == str(obsidian_dir / "Obsidian.exe")
    assert launched[-1][1].startswith(f"obsidian://open?vault={new_id}&file=")
    assert "数学" not in launched[-1][1]  # 已 URL 编码

    # path=None 直接打开
    u.open_obsidian(None)
    assert launched[-1] == [str(obsidian_dir / "Obsidian.exe"), "obsidian://open"]

for url in ("http://bitsum.com/x", "https://bitsum.com.evil.test/x", "https://evil.test/x", "https://user@bitsum.com/x"):
    assert not E._official_url(url)
    try:
        import updater
        updater.download_file({"url": url}, str(base / "denied.exe"), allowed_hosts=E.HOSTS,
                              max_download=config.EXTERNAL_DOWNLOAD_MAX)
        raise AssertionError("不能重定向到非官方地址")
    except ValueError:
        pass

download = base / "installer.exe"
def fake_unified_download(source, destination, **kwargs):
    assert source["url"].startswith("https://bitsum.com/")
    assert kwargs["allowed_hosts"] == E.HOSTS and kwargs["max_download"] == config.EXTERNAL_DOWNLOAD_MAX
    Path(destination).write_bytes(fake_download_content[0])

for content in (b"MZ" + b"x" * 110000, b"<html>" * 20000):
    fake_download_content = [content]
    with patch("updater.download_file", side_effect=fake_unified_download) as download_call:
        try:
            E.download_installer(str(download))
            assert content.startswith(b"MZ") and download_call.call_count == 1
        except ValueError:
            assert not content.startswith(b"MZ")

valid = b"Valid|CN=Bitsum Technologies (Bitsum LLC), O=Bitsum Technologies (Bitsum LLC), C=US"
for output, expected in ((valid, True), (valid.replace(b"Valid|", b"NotTrusted|"), False),
                         (b"Valid|CN=Bitsum, O=Not Bitsum LLC, C=US", False)):
    with patch.object(E.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output, b"")):
        assert E.signature_ok(str(download)) == expected

target = root_dir / "Process Lasso"
calls, work_dirs = [], []

def fake_download(path, progress):
    Path(path).write_bytes(b"MZ")
    work_dirs.append(Path(path).parent)
    progress(100)


def fake_install(command, **kwargs):
    calls.append(command)
    assert command.endswith(" /D=" + str(target))
    assert "/governor_start_type=service" in command
    assert "shell" not in kwargs
    for name in ("ProcessLasso.exe", "ProcessGovernor.exe"):
        (target / name).write_bytes(b"MZ")
    return subprocess.CompletedProcess(command, 0)


with patch.object(E, "download_installer", fake_download), patch.object(E, "signature_ok", return_value=False), \
        patch.object(E.subprocess, "run", fake_install):
    u._deploy(str(target))
    assert u.state == "error" and not calls and not u.installed
    assert not (target / "oit-config/prolasso.ini").exists()
assert all(not d.exists() for d in work_dirs)

with patch.object(E, "download_installer", fake_download), patch.object(E, "signature_ok", return_value=True), \
        patch.object(E.subprocess, "run", fake_install):
    u._deploy(str(target))
assert u.state == "ready" and u.installed and len(calls) == 1
assert E.ExternalSoftware(str(base / "data")).installed
assert all(not d.exists() for d in work_dirs)
ini = configparser.ConfigParser(interpolation=None)
ini.read(target / "oit-config/prolasso.ini", encoding="utf-16")
for name in ("python.exe", "pythonw.exe", "python3.13.exe", "torchrun.exe", "oit.exe", "oitlink.exe",
             "java.exe", "javaw.exe", "Audiveris.exe", "MuseScore4.exe", "mscore.exe"):
    for section, key in (("OutOfControlProcessRestraint", "OocExclusions"), ("MemoryManagement", "SmartTrimExclusions")):
        assert any(fnmatch.fnmatch(name, pat) for pat in ini[section][key].split(",")), name
assert ini["MemoryManagement"].getboolean("SmartTrimIsEnabled")
assert not ini["MemoryManagement"].getboolean("SmartTrimClearStandbyList")
assert not ini["MemoryManagement"].getboolean("SmartTrimClearFileCache")
assert "DefaultAffinities" not in str(dict(ini)) and "HardThrottle" not in str(dict(ini))

# 忙碌期间第二次点击不重复安装，也不能修改目标目录。
started, finish = threading.Event(), threading.Event()
def blocked(_target):
    started.set()
    finish.wait(5)
    u.state = "idle"

with patch.object(u, "_deploy", blocked):
    assert u.deploy()
    assert started.wait(2)
    assert not u.deploy()
    try:
        u.select_root(str(base))
        raise AssertionError("任务运行期间不能改安装根目录")
    except ValueError:
        pass
    finish.set()

# 返回 0 但没装到目标位置时也不能报告成功。
other = E.ExternalSoftware(str(base / "failed-data"))
with patch.object(E, "download_installer", fake_download), patch.object(E, "signature_ok", return_value=True), \
        patch.object(E.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)):
    other._deploy(str(base / "missing-program"))
assert other.state == "error" and not other.installed

# 基本设置目录入口与额外功能部署入口可用（零 Tkinter SettingsModel / web_model）。
sm = SettingsManager(str(base / "settings.json"))
comm = Comm(str(base / "comm-data"), str(base / "personas"))
page = SettingsPage(None, sm, data_dir=str(base / "ui-data"), comm=comm)
try:
    for lang in ("zh",):
        i18n.set_language(lang)
        page.show_tab("basic")
        basic_cards = page.web_model()["cards"]
        assert "Process Lasso" not in str(basic_cards)
        page.show_tab("extra")
        extra_cards = page.web_model()["cards"]
        extra_text = str(extra_cards)
        assert "组件管理" in extra_text
        assert "Process Lasso" in extra_text
        assert "Android 构建 Java" in extra_text
        assert "音乐工具" in extra_text
        assert "英语语音" in extra_text
        assert "AI 语音" in extra_text
        page.show_tab("comm")
        assert "AI 语音" not in str(page.web_model()["cards"])
        page.show_tab("extra")
        assert hasattr(page, "external")
        page._open_comp = "lasso"
        page.external.state = "downloading"
        page.refresh()
        lasso_card = next(c for c in page.web_model()["cards"] if "Process Lasso" in c["title"])
        deploy_row = next(r for r in lasso_card["rows"] if r.get("id") == "lasso.deploy")
        assert deploy_row["disabled"] is True
        page.external.state = "idle"
finally:
    i18n.set_language("zh")

assert "chuanapi" not in Path("pages/voice_dialogs.py").read_text(encoding="utf-8")
assert "chuanapi" not in Path("Android version/app/src/main/java/com/obliphur/oit/ui/VoiceDialogs.kt").read_text(encoding="utf-8")

# CLI 检测与 Store Python WinError 649 桥接回退回归检查
from ai_assist import ai_cli
assert ai_cli._pick_windows_candidate([r"E:\node\codex", r"E:\node\codex.cmd"]) == r"E:\node\codex.cmd"
assert ai_cli._label({"command": r"C:\Users\u\AppData\Local\agy\bin\agy.EXE"}) == "Antigravity"
assert ai_cli._label({"command": r"E:\node\codex.cmd"}) == "Codex"

ai_cli.clear_command_cache()
try:
    fake_agy = r"C:\Users\u\AppData\Local\agy\bin\agy.EXE"
    with patch.object(ai_cli.os, "name", "nt"), \
            patch.object(ai_cli.shutil, "which", return_value=None), \
            patch.object(ai_cli, "_where_windows", return_value=fake_agy) as where_mock:
        assert ai_cli.command_path({"command": "agy"}) == fake_agy
        assert E.CliInstallManager._installed("agy") is True
        assert where_mock.call_count == 1  # TTL 缓存命中
    ai_cli.clear_command_cache()
    timeout = subprocess.TimeoutExpired('where.exe', 3)
    found = subprocess.CompletedProcess([], 0, fake_agy, '')
    with (patch.object(ai_cli.os, 'name', 'nt'), patch.object(ai_cli.shutil, 'which', return_value=None),
          patch.object(ai_cli.subprocess, 'run', side_effect=[timeout, timeout, timeout, found]) as probe):
        assert not ai_cli.command_path({'command': 'agy'})
        assert ai_cli.command_path({'command': 'agy'}) == fake_agy
        assert ai_cli.command_path({'command': 'agy'}) == fake_agy and probe.call_count == 4
finally:
    ai_cli.clear_command_cache()

win_err = OSError(22, "mount point error")
win_err.winerror = 649
bridge_calls = []


def fake_run_bridge(args, **kwargs):
    bridge_calls.append((args, kwargs))
    if len(bridge_calls) == 1:
        raise win_err
    return subprocess.CompletedProcess(args, 0, "1.6.1\n", "")


with patch.object(ai_cli.os, "name", "nt"), \
        patch.object(ai_cli.subprocess, "run", side_effect=fake_run_bridge):
    res = ai_cli._run_cli([r"C:\Users\u\AppData\Local\agy\bin\agy.EXE", "--version"],
                          capture_output=True, text=True, cwd=r"C:\temp")
assert res.returncode == 0 and res.stdout == "1.6.1\n"
assert len(bridge_calls) == 2
assert bridge_calls[1][0][0] == "powershell.exe"
assert bridge_calls[1][1]["env"]["OIT_CLI_EXE"] == r"C:\Users\u\AppData\Local\agy\bin\agy.EXE"
assert bridge_calls[1][1]["env"]["OIT_CLI_ARGS"] == "--version"
assert bridge_calls[1][1]["env"]["OIT_CLI_CWD"] == r"C:\temp"
assert "cwd" not in bridge_calls[1][1]

print("external software check OK")
