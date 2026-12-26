# -*- coding: utf-8 -*-
"""网页设置工具卡片的无 Tkinter 操作层（复用原生 Win32 对话框与后台管理器）。"""

import ctypes
import os
import threading
from pathlib import Path

import config
import music_library
import music_tools
import recorder
import tempstore
import toast
import win32_dialogs
from i18n import tr


def fmt_size(n: int) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.2f} GB"


class ToolCommands:
    """无 Tkinter mixin 继承的工具命令集合，供 web_tools.py 直接调用。"""

    def __init__(self, page):
        self.page = page

    def __getattr__(self, name):
        return getattr(self.page, name)

    def _post_ui(self, fn):
        after = getattr(self.page, "after", None)
        if callable(after):
            try:
                after(0, fn)
                return
            except Exception:
                return
        fn()

    def _choose_external_root(self):
        path = win32_dialogs.pick_directory(
            parent=self.page,
            title=tr("选择外部软件安装位置…"),
            initialdir=self.external.root or "",
        )
        if path:
            try:
                self.external.select_root(path)
            except (OSError, ValueError) as e:
                toast.warn(str(e))

    def _deploy_external(self):
        if not self.external.root:
            self._choose_external_root()
        if not self.external.root:
            return
        try:
            self.external.deploy()
        except (OSError, ValueError) as e:
            toast.warn(str(e))

    def _open_external(self):
        try:
            self.external.open_lasso()
        except OSError as e:
            toast.warn(str(e))

    def _install_java(self):
        if not self.external.root:
            self._choose_external_root()
        if not self.external.root:
            return
        try:
            self.external.deploy_java()
        except (OSError, ValueError) as error:
            toast.warn(str(error))

    def _install_cli(self, key):
        try:
            self.cli_manager.start(key)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))

    def _choose_obsidian_dir(self):
        path = win32_dialogs.pick_directory(
            parent=self.page,
            title=tr("选择 Obsidian 安装目录"),
            initialdir=self.external.obsidian_dir or "",
        )
        if not path:
            return
        try:
            self.external.select_obsidian_dir(path)
        except (OSError, ValueError) as error:
            toast.warn(str(error))

    def _open_obsidian(self):
        try:
            self.external.open_obsidian()
        except (OSError, ValueError) as error:
            toast.warn(str(error))

    def _install_semantic_model(self, kind: str):
        try:
            self.semantic_mgr.start_install(kind)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))

    def _uninstall_semantic_model(self, kind: str):
        try:
            self.semantic_mgr.uninstall(kind)
            toast.info(tr("已卸载模型"))
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))

    def _open_semantic_models_dir(self):
        path = self.semantic_mgr.models_dir()
        if not path:
            return
        try:
            os.makedirs(path, exist_ok=True)
            os.startfile(path)
        except OSError as error:
            toast.warn(str(error))

    def _install_eng_tts_model(self, kind: str):
        try:
            self.eng_tts_mgr.start_install(kind)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))

    def _uninstall_eng_tts_model(self, kind: str):
        try:
            self.eng_tts_mgr.uninstall(kind)
            toast.info(tr("已卸载模型"))
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))

    def _open_eng_tts_models_dir(self):
        path = self.eng_tts_mgr.models_dir()
        if not path:
            return
        try:
            os.makedirs(path, exist_ok=True)
            os.startfile(path)
        except OSError as error:
            toast.warn(str(error))

    def _preview_eng_tts(self):
        from course import english_tts, english_tts_models
        owner = self.page
        if getattr(owner, "_eng_tts_previewing", False):
            return
        engine = self.eng_tts_mgr.selected_engine()
        data_dir = self.data_dir or config.app_data_dir()
        owner._eng_tts_previewing = True

        def _finish():
            owner._eng_tts_previewing = False
            rf = getattr(owner, "refresh", None)
            if callable(rf):
                try:
                    rf()
                except Exception:
                    pass

        def _worker():
            try:
                audio, mime, used = english_tts.synthesize_english_audio(
                    "Practice makes perfect. Let us listen closely.",
                    lang="en-US",
                    rate=1.0,
                    engine=engine,
                    data_dir=data_dir,
                )
                ext = ".mp3" if mime == "audio/mpeg" else ".wav"
                fp = os.path.join(tempstore.path("misc", "eng_tts"), f"preview{ext}")
                with open(fp, "wb") as fh:
                    fh.write(audio)
                alias = "oit_eng_tts_preview"
                mci = ctypes.windll.winmm.mciSendStringW
                buf = ctypes.create_unicode_buffer(256)
                mci(f"close {alias}", buf, 256, None)
                code = mci(f'open "{fp}" type mpegvideo alias {alias}', buf, 256, None)
                if code:
                    raise RuntimeError(f"无法打开试听音频（MCI {code}）")
                try:
                    labels = english_tts_models.ENGINE_LABELS
                    actual = labels.get(used, "本地离线语音")
                    if engine not in ("auto", used):
                        msg = f"{labels.get(engine, engine)} 不可用，已改用 {actual} 试听"
                        self._post_ui(lambda: toast.warn(msg))
                    else:
                        self._post_ui(lambda: toast.info(f"正在试听 {actual}"))
                    code = mci(f"play {alias} wait", buf, 256, None)
                    if code:
                        raise RuntimeError(f"试听播放失败（MCI {code}）")
                finally:
                    mci(f"close {alias}", buf, 256, None)
            except Exception as error:
                self._post_ui(lambda err=error: toast.warn(str(err)))
            finally:
                self._post_ui(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    def _install_music(self, tool=None):
        if not self.external.root:
            self._choose_external_root()
        if not self.external.root:
            return
        try:
            self.music.start_install(tool)
        except (OSError, ValueError, music_tools.MusicError) as error:
            toast.warn(str(error))

    def _convert_music(self):
        exts = " ".join("*" + ext for spec in music_tools.TOOLS.values() for ext in spec.inputs)
        source = win32_dialogs.open_file(
            parent=self.page,
            title=tr("选择乐谱或钢琴录音"),
            filetypes=[(tr("乐谱或钢琴录音"), exts)],
        )
        if not source:
            return
        types = [("MIDI", "*.mid")]
        if Path(source).suffix.lower() not in music_tools.TOOLS["piano"].inputs:
            types.append(("MuseScore", "*.mscz"))
            if Path(source).suffix.lower() in music_tools.TOOLS["audiveris"].inputs:
                types.append(("MusicXML", "*.mxl"))
        destination = win32_dialogs.save_file(
            parent=self.page,
            title=tr("保存转换结果"),
            initialfile=Path(source).stem + ".mid",
            defaultextension=".mid",
            filetypes=types,
        )
        if not destination:
            return
        try:
            self.music.start_convert(source, destination)
        except (OSError, ValueError, music_tools.MusicError) as error:
            toast.warn(str(error))

    def _import_music_score(self):
        source = win32_dialogs.open_file(
            parent=self.page,
            title=tr("选择要导入的乐谱"),
            filetypes=[(tr("MuseScore 和 MusicXML"), "*.mscz *.mscx *.mxl *.musicxml *.xml")],
        )
        if not source:
            return
        try:
            persona = self.comm.persona_name() if self.comm is not None else ""
            if not persona:
                toast.warn(tr("请先选择一个人设，再导入乐谱"))
                return
            item = self.music_library.add(source, persona)
            toast.info(tr("已加入曲库: {title}", title=item["title"]))
        except (OSError, ValueError, music_library.MusicLibraryError) as error:
            toast.warn(str(error))

    def _export_selected_midi(self):
        persona = self.comm.persona_name() if self.comm is not None else ""
        selected = self.music_library.selection(persona) if persona else None
        if not selected:
            toast.warn(tr("请先选择一首曲目"))
            return
        destination = win32_dialogs.save_file(
            parent=self.page,
            title=tr("保存 MIDI 文件"),
            initialfile=Path(selected["title"]).stem + ".mid",
            defaultextension=".mid",
            filetypes=[("MIDI", "*.mid")],
        )
        if not destination:
            return
        try:
            self.music.start_performance(selected["path"], destination)
        except (OSError, ValueError, music_tools.MusicError) as error:
            toast.warn(str(error))

    def _delete_record(self, path, kind):
        if not toast.ask(tr("删除这个录像?") + "\n" + tr("绑定的设备上也会删掉."), title=tr("删除录像"), danger=True):
            return
        self.on_delete_record(recorder.cid_of(os.path.basename(path)), kind)
        self.page._rec_sig = {}
