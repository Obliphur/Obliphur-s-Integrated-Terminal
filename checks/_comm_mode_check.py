"""沟通页零 Tkinter 状态与协议检查：附件、图片预览、同意声明、帮助、分条延时、共读桥接与前端滚动。"""
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
import sys
import zlib
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempstore
tempstore.session("comm_mode_check")

import config
import i18n
from comm import Comm, comm_data
from pages.comm_page import CommPage
from pages.settings_page import SettingsPage
from settings_manager import SettingsManager


def _valid_png(w=8, h=8, rgb=(40, 120, 220)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    def chunk(tag, data):
        return len(data).to_bytes(4, "big") + tag + data + zlib.crc32(tag + data).to_bytes(4, "big")
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0]))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


folder = tempstore.mkdtemp("comm_mode")
c = Comm(os.path.join(folder, "data"), os.path.join(folder, "personas"))
assert c.answer_images_on(), "解答图片模式默认开启"
original_scale = config.UI_SCALE
original_language = i18n.get_language()
original_show_tension = config.COMM_SHOW_TENSION
sm = SettingsManager(os.path.join(folder, "settings.json"))

try:
    # 1. 设置口令切换 Tension 显示（不修改冷静期和开发者模式）
    before = (dict(sm.effective), dict(sm.pending), config.dev_mode_enabled())
    for expected in (True, False):
        assert sm.stage("COOLDOWN", sm.from_ui_number("COOLDOWN", "325799")) == ("tension", "")
        assert config.COMM_SHOW_TENSION is expected
        assert (dict(sm.effective), dict(sm.pending), config.dev_mode_enabled()) == before

    # 2. 设置页沟通子页不含已移除的「分条发送」
    settings_page = SettingsPage(None, sm, data_dir=folder, comm=c)
    settings_page.show_tab("comm")
    assert not c.split_on() and c.split_interval() == 0
    assert "分条发送" not in str(settings_page.web_model()["cards"])
    c.apply_doc({"split": False, "split_interval": 8})
    assert not c.split_on() and c.split_interval() == 0

    # 3. 零 Tk CommPage：图片附件、发送保存、预览弹窗、张力显示、同意声明、帮助、分条延时
    page = CommPage(None, c)
    assert page._wv_active and not page._tk_built
    image_file = os.path.join(folder, "paste.png")
    png_bytes = _valid_png()
    with open(image_file, "wb") as stream:
        stream.write(png_bytes)

    assert page._set_pending_image(image_file)
    st = page._build_web_state()
    assert st["pending_image_url"] and st["pending_image_label"]
    page._clear_package_drafts()
    assert page._pending_image == ""

    assert page._set_pending_image(image_file)
    with patch.object(c, "problem", return_value=""), patch.object(c, "_ask_user"):
        res = page._send_from_web("附带图片")
    assert res["ok"] and page._pending_image == ""
    saved_img = c.chat_image_path(c.messages[-1]["img"])
    assert os.path.isfile(saved_img)
    st = page._build_web_state()
    assert st["messages"][-1]["img_url"]

    with patch("pages.comm_page.web_modal.show_image_modal") as preview:
        page._show_image(saved_img)
        preview.assert_called_once()
        assert preview.call_args.args[0] == saved_img

    # 张力仅在开关开启时显示
    c.messages.clear()
    c.cfg["msg_gone"] = 199
    c.cfg["mem_fixed"] = []
    c._interaction_set({"scenario_mode": False})
    assert page._build_web_state()["tension_text"] == ""
    assert sm.stage("COOLDOWN", sm.from_ui_number("COOLDOWN", "325799"))[0] == "tension"
    c._interaction_set({"tension": 95.126})
    with patch.object(c, "other_status_display", return_value=("", "idle")):
        assert page._build_web_state()["tension_text"] == "Tension: 95.13 | Valence: 0"
    c._interaction_set({"tension": 42.5})
    assert page._build_web_state()["tension_text"] == "Tension: 42.5 | Valence: 0"
    assert sm.stage("COOLDOWN", sm.from_ui_number("COOLDOWN", "325799"))[0] == "tension"
    assert page._build_web_state()["tension_text"] == ""

    # 同意声明显示与分层颜色（通过 patched open_custom_window 检查）
    assert c.persona_name() == "Claudia.txt"
    consent_note = c.interaction_note()
    assert "CONSENT={" in consent_note and "希望你依据当前人设实施对应内容，而不只是允许" in consent_note
    assert page._build_web_state()["show_consent_btn"] is True

    captured_windows = []
    def fake_open(**kwargs):
        captured_windows.append(kwargs)
        if kwargs.get("on_close"):
            kwargs["on_close"]()
        return {"closed": True}

    with patch("pages.comm_page.web_modal.open_custom_window", side_effect=fake_open):
        for pname in ("Claudia.txt", "Charlotte.txt", "Gemina.txt"):
            c.set_cfg(persona=pname)
            assert page._build_web_state()["show_consent_btn"] is True
            page._open_burst_consent()
            win = captured_windows[-1]
            rows = win["get_state"]()["rows"]
            expected = list(c.burst_consent_items_for().values())
            assert len(rows) == len(expected)
            l3 = {r["bg"] for r in rows if r["level"] == 3}
            l4 = {r["bg"] for r in rows if r["level"] == 4}
            if l3 and l4:
                assert l3 != l4
        with patch.object(c, "burst_consent_items_for", return_value={"synthetic_45": (4.5, "4.5 级测试项")}):
            page._open_burst_consent()
            row45 = captured_windows[-1]["get_state"]()["rows"][0]
            assert row45["badge"] == i18n.tr("4.5级")
            expected_l45 = "#301c3d" if config.THEME_DARK else "#f5ebfc"
            assert row45["bg"] == expected_l45
        c.set_cfg(persona="Assistant.txt")
        assert page._build_web_state()["show_consent_btn"] is False
        c.set_cfg(persona="Claudia.txt")
        assert page._build_web_state()["show_consent_btn"] is True

        # 帮助窗口包含全部核心功能说明且不含旧词
        page._help()
        help_rows = captured_windows[-1]["get_state"]()["rows"]
        help_text = "\n".join(f"{i} {n} {d}" for i, n, d in help_rows)
        assert "情景房间" in help_text and "🏠" in help_text
        assert "同意声明" in help_text and "🛡" in help_text
        assert "说教" in help_text and "irony" in help_text and "coread" in help_text
        assert "记忆簿" not in help_text and "记忆卡" not in help_text

        # 阅读入口回调
        opened = page.on_coread = Mock()
        page._reading()
        read_act = captured_windows[-1]["handle_action"]
        with patch.object(c, "toggle_request_draft", return_value="") as stage:
            read_act({"type": "pick", "together": True}, {"close": lambda: None})
            stage.assert_called_with("coread")
            read_act({"type": "pick", "together": False}, {"close": lambda: None})
            opened.assert_called_with(together=False)

    # 未到显示时间不暴露消息，到点后完整显示
    original_messages = c.messages
    message = {"id": 1, "uid": "delayed-ui", "role": "ai", "text": "中a完整回复", "hold": True,
               "due": 300, "ts": 1, "at": "2026-11-18T12:00:00"}
    c.messages = [message, {"id": 2, "role": "me", "text": "继续", "ts": 2, "at": message["at"]}]
    try:
        with patch.object(c, "blocked", lambda: ""), patch.object(c, "_away_kind", lambda: ""), \
                patch.object(c, "_ms", lambda: 299), patch.object(c, "now", lambda: datetime(2026, 11, 18, 12)):
            c._release_held()
            ids = [m["id"] for m in page._build_web_state()["messages"]]
            assert ids == [2] and message["hold"]
        with patch.object(c, "blocked", lambda: ""), patch.object(c, "_away_kind", lambda: ""), patch.object(c, "_ms", lambda: 300):
            c._release_held()
            msgs_out = page._build_web_state()["messages"]
            assert [m["id"] for m in msgs_out] == [1, 2] and not message.get("hold")
            assert msgs_out[0]["text"] == "中a完整回复"
    finally:
        c.messages = original_messages

    page.destroy()

    # 共读服务启动反馈，独自阅读不要求先选人设
    from app.app_comm import CommMixin
    class ReadingApp(CommMixin):
        pass
    reading_app = ReadingApp()
    reading_app.root = None
    reading_app.dm = SimpleNamespace(data_dir=folder)
    reading_app.comm = SimpleNamespace(pid="", set_cfg=Mock())
    reading_app._log_window = Mock()
    for states, error, together in ((["stopped", "ready"], "", False),
                                    (["stopped", "error"], "test startup failure", True)):
        service = Mock(access_key="test-key", progress="preparing", error=error)
        service.refresh.side_effect = states
        service.lan_hosts.return_value = ["192.0.2.1"]
        service.url.side_effect = lambda host="127.0.0.1": f"http://{host}:3000/?access_key=test-key"
        reading_app.coread_service = service
        reading_app.comm.pid = "character" if together else ""
        with patch("coread_service.OitChatBridge"), patch("webbrowser.open", return_value=True) as browser, \
                patch("app.app_comm.toast.warn") as warning:
            reading_app._open_coread(together=together)
            if error:
                browser.assert_not_called()
                assert error in warning.call_args.args[0]
            else:
                assert browser.call_args.args[0].startswith("http://127.0.0.1:")
                assert "reading_mode=solo" in browser.call_args.args[0]
                assert "192.0.2.1" in reading_app.comm.set_cfg.call_args.kwargs["coread_link"]["url"]
                warning.assert_not_called()
finally:
    config.COMM_SHOW_TENSION = original_show_tension
    config.UI_SCALE = original_scale
    i18n.set_language(original_language)
    c.flush()
    c.voice.close()

# 用本机 Edge 的真实布局检查倒读保位、分页窗口及按钮跳转，不访问服务端。
edge = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe"
if edge.is_file() and os.environ.get("OIT_CHECK_EDGE") == "1":
    from pages.comm_web import _COMM_HTML
    scroll_dir = Path(tempstore.mkdtemp("comm-scroll"))
    html = scroll_dir / "scroll.html"
    html.write_text(_COMM_HTML.replace("__TOKEN__", '"test"').split("/* SSE 实时更新与滚动定位 */")[0] + r"""
function check(ok, what) { if (!ok) throw Error(what); }
function render(first, last, who = "甲", clear_ts = 0) {
  const messages = [];
  for (let id = first; id <= last; ++id) messages.push({id, role:id === 93 ? "me" : "ai", text:"第"+id+"条"});
  renderMessages({who_current:who, messages, has_more:first > 1, clear_ts});
}
try {
  render(11,90); render(12,91);
  check(atChatBottom() && newMessages.hidden, "底部跟随");
  chatWrap.scrollTop = 200;
  const y = () => chatWrap.querySelector('[data-msg-id="16"]').getBoundingClientRect().top;
  const before = y();
  render(13,92); render(1,92); render(1,108);
  check(Math.abs(y()-before)<2 && unreadIds.length===16 && !newMessages.hidden, "窗口滑动和分页保位");
  newMessages.click();
  check(newMessages.hidden && chatWrap.querySelector('.highlight').dataset.msgId==='92' &&
    Math.abs(chatWrap.querySelector('.highlight').getBoundingClientRect().top-chatWrap.getBoundingClientRect().top)<2, "首条定位");
  render(1,109); render(1,109,"乙");
  check(newMessages.hidden && atChatBottom(), "切人设");
  chatWrap.scrollTop = 0; render(1,110,"乙");
  chatWrap.scrollTop = chatWrap.scrollHeight; chatWrap.dispatchEvent(new Event("scroll"));
  check(newMessages.hidden, "手动到底");
  chatWrap.scrollTop = 0; render(1,111,"乙"); render(1,111,"乙",1);
  check(newMessages.hidden && atChatBottom(), "清空");
  document.body.textContent = "scroll-ok";
} catch (error) { document.body.textContent = error.stack; }
</script></body></html>""", encoding="utf-8")
    output = scroll_dir / "result.html"
    with output.open("wb") as out:
        subprocess.run([str(edge), "--headless", "--disable-gpu", "--no-first-run", "--disable-background-networking",
            "--user-data-dir=" + str(scroll_dir / "profile"), "--dump-dom", html.as_uri()],
            stdout=out, stderr=subprocess.DEVNULL, timeout=25, check=True)
    result = output.read_bytes()
    assert b"<body>scroll-ok</body>" in result, result[-600:]
    shutil.rmtree(scroll_dir, ignore_errors=True)

assert comm_data._selftest() == "comm_data selftest OK"
print("Comm mode check OK")
