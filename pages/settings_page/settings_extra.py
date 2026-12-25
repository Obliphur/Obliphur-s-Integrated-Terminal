"""设置 → 额外功能：AI 语音、Process Lasso 与音乐工具。"""

import os
import tkinter as tk
from tkinter import filedialog, ttk

import config
import music_tools
import music_library
import external_software
import toast
from config import COLORS
from i18n import tr
from ..voice_dialogs import build_voice_settings
from ..widgets import cfg, wrap_label


class ExtraSettingsMixin:
    def _build_extra_page(self, body):
        if self.comm is not None:
            build_voice_settings(self, body)
        self._build_external_lasso_card(body)
        self._build_java_card(body)
        self._build_cli_card(body)
        self._build_obsidian_card(body)
        self._build_semantic_card(body)
        self._build_english_tts_card(body)
        self.music = music_tools.manager(self.data_dir or config.app_data_dir(), self.external)
        self.music_library = music_library.manager(self.data_dir or config.app_data_dir())
        card = COLORS["bg_card"]
        fr = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        fr.pack(fill="x", pady=(2, 8))
        tk.Label(fr, text=tr("音乐工具"), bg=card, fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", padx=12, pady=(10, 4))
        self.music_install = ttk.Button(fr, text=tr("一键安装音乐工具"), command=self._install_music)
        self.music_install.pack(anchor="w", padx=12, pady=4)
        self.music_labels, self.music_buttons = {}, {}
        for key, spec in music_tools.TOOLS.items():
            label = tk.Label(fr, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                             anchor="w", justify="left")
            label.pack(fill="x", padx=12, pady=(8, 2))
            wrap_label(label, 24)
            button = ttk.Button(fr, text=tr("安装 {tool}", tool=tr(spec.name)),
                                command=lambda k=key: self._install_music(k))
            button.pack(anchor="w", padx=12, pady=2)
            self.music_labels[key], self.music_buttons[key] = label, button
        self.music_convert = ttk.Button(fr, text=tr("转换文件…"), command=self._convert_music)
        self.music_convert.pack(anchor="w", padx=12, pady=(10, 4))
        self.music_import = ttk.Button(fr, text=tr("导入乐谱到曲库…"), command=self._import_music_score)
        self.music_import.pack(anchor="w", padx=12, pady=4)
        self.music_export_midi = ttk.Button(fr, text=tr("导出所选曲目为 MIDI…"), command=self._export_selected_midi)
        self.music_export_midi.pack(anchor="w", padx=12, pady=4)
        self.music_status = tk.Label(fr, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                                     anchor="w", justify="left")
        self.music_status.pack(fill="x", padx=12, pady=(4, 10))
        wrap_label(self.music_status, 24)
        self._refresh_extra_page()
        self._poll_extra_page()
        self.areas["extra"].bind_children()
        self.bind("<Destroy>", self._stop_extra_poll, add="+")

    def _build_obsidian_card(self, body):
        import webbrowser
        frame = tk.Frame(body, bg=COLORS["bg_card"], highlightbackground=COLORS["border"], highlightthickness=1)
        frame.pack(fill="x", pady=(2, 8))
        tk.Label(frame, text="Obsidian", bg=COLORS["bg_card"], fg=COLORS["text"], font=config.font("body", bold=True)).pack(anchor="w", padx=12, pady=(10, 4))
        self.obsidian_status = tk.Label(frame, bg=COLORS["bg_card"], fg=COLORS["text_dim"],
                                       font=config.font("body"), anchor="w", justify="left")
        self.obsidian_status.pack(fill="x", padx=12, pady=4)
        wrap_label(self.obsidian_status, 24)
        ttk.Button(frame, text=tr("选择 Obsidian 安装目录…"), command=self._choose_obsidian_dir).pack(anchor="w", padx=12, pady=4)
        ttk.Button(frame, text=tr("下载 Obsidian"), command=lambda: webbrowser.open("https://obsidian.md/download")).pack(anchor="w", padx=12, pady=4)
        ttk.Button(frame, text=tr("打开 Obsidian"), command=self._open_obsidian).pack(anchor="w", padx=12, pady=(4, 10))

    def _choose_obsidian_dir(self):
        path = filedialog.askdirectory(parent=self, title=tr("选择 Obsidian 安装目录"),
                                       initialdir=self.external.obsidian_dir or None, mustexist=True)
        if not path:
            return
        try:
            self.external.select_obsidian_dir(path)
        except (OSError, ValueError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _open_obsidian(self):
        try:
            self.external.open_obsidian()
        except (OSError, ValueError) as error:
            toast.warn(str(error))

    def _build_semantic_card(self, body):
        from comm import comm_semantic
        card = COLORS["bg_card"]
        frame = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        frame.pack(fill="x", pady=(2, 8))
        tk.Label(frame, text=tr("本地语义检索"), bg=card, fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", padx=12, pady=(10, 4))
        self.semantic_mgr = comm_semantic.model_manager(self.data_dir or config.app_data_dir())
        self.semantic_runtime_label = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                                               anchor="w", justify="left")
        self.semantic_runtime_label.pack(fill="x", padx=12, pady=(4, 2))
        wrap_label(self.semantic_runtime_label, 24)
        self.semantic_labels, self.semantic_install_btns, self.semantic_remove_btns = {}, {}, {}
        for kind, spec in comm_semantic.MODEL_SPECS.items():
            label = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                             anchor="w", justify="left")
            label.pack(fill="x", padx=12, pady=(8, 2))
            wrap_label(label, 24)
            row = tk.Frame(frame, bg=card)
            row.pack(anchor="w", padx=12, pady=2)
            btn_in = ttk.Button(row, text=tr("安装 {name}", name=tr(spec["name"])),
                                command=lambda k=kind: self._install_semantic_model(k))
            btn_in.pack(side="left", padx=(0, 6))
            btn_rm = ttk.Button(row, text=tr("卸载"),
                                command=lambda k=kind: self._uninstall_semantic_model(k))
            btn_rm.pack(side="left")
            self.semantic_labels[kind] = label
            self.semantic_install_btns[kind] = btn_in
            self.semantic_remove_btns[kind] = btn_rm
        ttk.Button(frame, text=tr("打开模型目录"), command=self._open_semantic_models_dir).pack(anchor="w", padx=12, pady=(8, 10))

    def _install_semantic_model(self, kind: str):
        try:
            self.semantic_mgr.start_install(kind)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _uninstall_semantic_model(self, kind: str):
        try:
            self.semantic_mgr.uninstall(kind)
            toast.info(tr("已卸载模型"))
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _open_semantic_models_dir(self):
        path = self.semantic_mgr.models_dir()
        if not path:
            return
        try:
            os.makedirs(path, exist_ok=True)
            os.startfile(path)
        except OSError as error:
            toast.warn(str(error))

    def _build_english_tts_card(self, body):
        from course import english_tts_models
        card = COLORS["bg_card"]
        frame = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        frame.pack(fill="x", pady=(2, 8))
        tk.Label(frame, text=tr("英语语音"), bg=card, fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", padx=12, pady=(10, 4))
        self.eng_tts_mgr = english_tts_models.model_manager(self.data_dir or config.app_data_dir())
        row_sel = tk.Frame(frame, bg=card)
        row_sel.pack(fill="x", padx=12, pady=(4, 2))
        tk.Label(row_sel, text=tr("语音模型"), bg=card, fg=COLORS["text_dim"],
                 font=config.font("body")).pack(side="left", padx=(0, 8))
        self.eng_tts_var = tk.StringVar()
        self.eng_tts_combo = ttk.Combobox(row_sel, textvariable=self.eng_tts_var, state="readonly", width=26)
        self.eng_tts_combo.pack(side="left", padx=(0, 8))
        self.eng_tts_combo.bind("<<ComboboxSelected>>", self._on_eng_tts_selected)
        self.eng_tts_preview_btn = ttk.Button(row_sel, text=tr("试听"), command=self._preview_eng_tts)
        self.eng_tts_preview_btn.pack(side="left")
        self._eng_tts_label_to_key = {}
        self.eng_tts_edge_label = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                                           anchor="w", justify="left")
        self.eng_tts_edge_label.pack(fill="x", padx=12, pady=(6, 2))
        wrap_label(self.eng_tts_edge_label, 24)
        self.eng_tts_labels, self.eng_tts_install_btns, self.eng_tts_remove_btns = {}, {}, {}
        for kind, spec in english_tts_models.MODEL_SPECS.items():
            label = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                             anchor="w", justify="left")
            label.pack(fill="x", padx=12, pady=(8, 2))
            wrap_label(label, 24)
            row = tk.Frame(frame, bg=card)
            row.pack(anchor="w", padx=12, pady=2)
            btn_in = ttk.Button(row, text=tr("安装 {name}", name=tr(spec["name"])),
                                command=lambda k=kind: self._install_eng_tts_model(k))
            btn_in.pack(side="left", padx=(0, 6))
            btn_rm = ttk.Button(row, text=tr("卸载"),
                                command=lambda k=kind: self._uninstall_eng_tts_model(k))
            btn_rm.pack(side="left")
            self.eng_tts_labels[kind] = label
            self.eng_tts_install_btns[kind] = btn_in
            self.eng_tts_remove_btns[kind] = btn_rm
        ttk.Button(frame, text=tr("打开模型目录"), command=self._open_eng_tts_models_dir).pack(anchor="w", padx=12, pady=(8, 10))

    def _on_eng_tts_selected(self, _event=None):
        label = self.eng_tts_var.get()
        key = self._eng_tts_label_to_key.get(label)
        if not key:
            return
        try:
            self.eng_tts_mgr.set_engine(key)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _install_eng_tts_model(self, kind: str):
        try:
            self.eng_tts_mgr.start_install(kind)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _uninstall_eng_tts_model(self, kind: str):
        try:
            self.eng_tts_mgr.uninstall(kind)
            toast.info(tr("已卸载模型"))
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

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
        import ctypes
        import threading
        import tempstore
        from course import english_tts, english_tts_models
        owner = getattr(self, "page", self)
        if getattr(owner, "_eng_tts_previewing", False):
            return
        engine = self.eng_tts_mgr.selected_engine()
        data_dir = self.data_dir or config.app_data_dir()
        owner._eng_tts_previewing = True
        btn = getattr(owner, "eng_tts_preview_btn", None)
        if btn is not None:
            btn.state(["disabled"])
        refresh = getattr(owner, "refresh", None)
        if callable(refresh):
            refresh()

        def _finish():
            owner._eng_tts_previewing = False
            b = getattr(owner, "eng_tts_preview_btn", None)
            if b is not None:
                try:
                    b.state(["!disabled"])
                except Exception:
                    pass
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
                        self.after(0, lambda: toast.warn(msg))
                    else:
                        self.after(0, lambda: toast.info(f"正在试听 {actual}"))
                    code = mci(f"play {alias} wait", buf, 256, None)
                    if code:
                        raise RuntimeError(f"试听播放失败（MCI {code}）")
                finally:
                    mci(f"close {alias}", buf, 256, None)
            except Exception as error:
                self.after(0, lambda err=error: toast.warn(str(err)))
            finally:
                try:
                    self.after(0, _finish)
                except Exception:
                    owner._eng_tts_previewing = False

        threading.Thread(target=_worker, daemon=True).start()

    def _build_cli_card(self, body):
        card = COLORS["bg_card"]
        frame = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        frame.pack(fill="x", pady=(2, 8))
        tk.Label(frame, text=tr("订阅 CLI"), bg=card, fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", padx=12, pady=(10, 4))
        distinction = tk.Label(frame, text=tr("Antigravity CLI 是命令行工具，与普通的 Antigravity 桌面客户端不是同一个东西。"),
                               bg=card, fg=COLORS["text"], font=config.font("body"), anchor="w", justify="left")
        distinction.pack(fill="x", padx=12, pady=4)
        wrap_label(distinction, 24)
        self.cli_manager = external_software.cli_manager()
        self.cli_labels, self.cli_buttons = {}, {}
        for key, spec in external_software.CLI_INSTALLERS.items():
            label = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                             anchor="w", justify="left")
            label.pack(fill="x", padx=12, pady=(7, 2))
            wrap_label(label, 24)
            button = ttk.Button(frame, text=tr("安装 {name}", name=tr(spec[0])),
                                command=lambda k=key: self._install_cli(k))
            button.pack(anchor="w", padx=12, pady=2)
            self.cli_labels[key], self.cli_buttons[key] = label, button
        self.cli_status = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("small"),
                                   anchor="w", justify="left")
        self.cli_status.pack(fill="x", padx=12, pady=(4, 10))
        wrap_label(self.cli_status, 24)

    def _install_cli(self, key):
        try:
            self.cli_manager.start(key)
        except (OSError, ValueError, RuntimeError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _stop_extra_poll(self, event):
        if event.widget is self:
            self.after_cancel(self._extra_job)

    def _poll_extra_page(self):
        if not self.winfo_exists():
            return
        self._refresh_extra_page()
        self._extra_job = self.after(500, self._poll_extra_page)

    def _build_java_card(self, body):
        card = COLORS["bg_card"]
        frame = tk.Frame(body, bg=card, highlightbackground=COLORS["border"], highlightthickness=1)
        frame.pack(fill="x", pady=(2, 8))
        tk.Label(frame, text=tr("Android 构建 Java"), bg=card, fg=COLORS["text"],
                 font=config.font("body", bold=True)).pack(anchor="w", padx=12, pady=(10, 4))
        self.java_install = ttk.Button(frame, text=tr("安装 Microsoft JDK 17"), command=self._install_java)
        self.java_install.pack(anchor="w", padx=12, pady=4)
        self.java_status = tk.Label(frame, bg=card, fg=COLORS["text_dim"], font=config.font("body"),
                                    anchor="w", justify="left")
        self.java_status.pack(fill="x", padx=12, pady=(4, 10))
        wrap_label(self.java_status, 24)

    def _install_java(self):
        if not self.external.root:
            self._choose_external_root()
        if not self.external.root:
            return
        try:
            self.external.deploy_java()
        except (OSError, ValueError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _install_music(self, tool=None):
        if not self.external.root:
            self._choose_external_root()
        if not self.external.root:
            return
        try:
            self.music.start_install(tool)
        except (OSError, ValueError, music_tools.MusicError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _convert_music(self):
        source = filedialog.askopenfilename(parent=self, title=tr("选择乐谱或钢琴录音"),
                    filetypes=[(tr("乐谱或钢琴录音"), " ".join("*" + ext for spec in music_tools.TOOLS.values() for ext in spec.inputs))])
        if not source:
            return
        from pathlib import Path
        types = [("MIDI", "*.mid")]
        if Path(source).suffix.lower() not in music_tools.TOOLS["piano"].inputs:
            types.append(("MuseScore", "*.mscz"))
            if Path(source).suffix.lower() in music_tools.TOOLS["audiveris"].inputs:
                types.append(("MusicXML", "*.mxl"))
        destination = filedialog.asksaveasfilename(parent=self, title=tr("保存转换结果"),
                            initialfile=Path(source).stem + ".mid", defaultextension=".mid", filetypes=types)
        if not destination:
            return
        try:
            self.music.start_convert(source, destination)
        except (OSError, ValueError, music_tools.MusicError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _import_music_score(self):
        source = filedialog.askopenfilename(parent=self, title=tr("选择要导入的乐谱"),
                    filetypes=[(tr("MuseScore 和 MusicXML"), "*.mscz *.mscx *.mxl *.musicxml *.xml")])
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
        from pathlib import Path
        persona = self.comm.persona_name() if self.comm is not None else ""
        selected = self.music_library.selection(persona) if persona else None
        if not selected:
            toast.warn(tr("请先选择一首曲目"))
            return
        destination = filedialog.asksaveasfilename(parent=self, title=tr("保存 MIDI 文件"),
                    initialfile=Path(selected["title"]).stem + ".mid", defaultextension=".mid",
                    filetypes=[("MIDI", "*.mid")])
        if not destination:
            return
        try:
            self.music.start_performance(selected["path"], destination)
        except (OSError, ValueError, music_tools.MusicError) as error:
            toast.warn(str(error))
        self._refresh_extra_page()

    def _refresh_extra_page(self):
        if not hasattr(self, "music"):
            return
        if hasattr(self, "obsidian_status"):
            directory = self.external.obsidian_dir
            cfg(self.obsidian_status, text=tr("Obsidian 安装目录: {path}", path=directory)
                if directory else tr("未识别到 Obsidian，请选择安装目录。"))
        if hasattr(self, "semantic_mgr"):
            sem = self.semantic_mgr.status()
            rt_txt = tr("ONNX 运行环境: 已就绪") if sem["runtime_ok"] else tr("ONNX 运行环境: 未安装")
            cfg(self.semantic_runtime_label, text=rt_txt)
            for kind, info in sem["models"].items():
                name = tr(info["name"])
                if info["state"] == "installing":
                    pct = int(info.get("progress") or 0)
                    stage = info.get("stage") or tr("安装中…")
                    txt = tr("{name}: {stage} {n}%", name=name, stage=stage, n=pct) if pct > 0 else tr("{name}: {stage}", name=name, stage=stage)
                    in_en, rm_en, fg = False, False, COLORS["text_dim"]
                elif info["state"] == "error":
                    txt = tr("{name}: 安装失败: {error}", name=name, error=info["error"])
                    in_en, rm_en, fg = True, bool(info["installed"]), COLORS["warn"]
                elif info["installed"]:
                    txt = tr("{name}: 已安装", name=name)
                    in_en, rm_en, fg = False, True, COLORS["text_dim"]
                else:
                    txt = tr("{name}: 未安装", name=name)
                    in_en, rm_en, fg = True, False, COLORS["text_dim"]
                cfg(self.semantic_labels[kind], text=txt, fg=fg)
                self.semantic_install_btns[kind].state(["!disabled"] if in_en else ["disabled"])
                self.semantic_remove_btns[kind].state(["!disabled"] if rm_en else ["disabled"])
        if hasattr(self, "eng_tts_mgr"):
            from course import english_tts_models
            et = self.eng_tts_mgr.status()
            avail = et["available_engines"]
            labels = [tr(english_tts_models.ENGINE_LABELS[k]) for k in avail]
            self._eng_tts_label_to_key = {lbl: k for k, lbl in zip(avail, labels)}
            if list(self.eng_tts_combo.cget("values") or ()) != labels:
                self.eng_tts_combo.configure(values=labels)
            sel_label = tr(english_tts_models.ENGINE_LABELS.get(et["selected_engine"], english_tts_models.ENGINE_LABELS["auto"]))
            if self.eng_tts_var.get() != sel_label:
                self.eng_tts_var.set(sel_label)
            edge_txt = tr("Edge 神经语音（在线）: 已就绪") if et["edge_ok"] else tr("Edge 神经语音（在线）: 未安装 edge-tts")
            cfg(self.eng_tts_edge_label, text=edge_txt)
            for kind, info in et["models"].items():
                name = tr(info["name"])
                repair = info["files_present"] and not info["runtime_ok"]
                if info["state"] == "installing":
                    pct = int(info.get("progress") or 0)
                    stage = info.get("stage") or tr("安装中…")
                    txt = tr("{name}: {stage} {n}%", name=name, stage=stage, n=pct) if pct > 0 else tr("{name}: {stage}", name=name, stage=stage)
                    in_en, rm_en, fg = False, False, COLORS["text_dim"]
                elif info["state"] == "error":
                    txt = tr("{name}: 安装失败: {error}", name=name, error=info["error"])
                    in_en, rm_en, fg = True, info["has_files"], COLORS["warn"]
                elif repair:
                    txt = tr("{name}: 已下载，缺少运行依赖", name=name)
                    in_en, rm_en, fg = True, True, COLORS["warn"]
                elif info["installed"]:
                    txt = tr("{name}: 已安装", name=name)
                    in_en, rm_en, fg = False, True, COLORS["text_dim"]
                elif info["has_files"]:
                    txt = tr("{name}: 文件不完整", name=name)
                    in_en, rm_en, fg = True, True, COLORS["warn"]
                else:
                    txt = tr("{name}: 未安装", name=name)
                    in_en, rm_en, fg = True, False, COLORS["text_dim"]
                cfg(self.eng_tts_labels[kind], text=txt, fg=fg)
                self.eng_tts_install_btns[kind].configure(text=("修复依赖 " if repair else "安装 ") + name)
                self.eng_tts_install_btns[kind].state(["!disabled"] if in_en else ["disabled"])
                self.eng_tts_remove_btns[kind].state(["!disabled"] if rm_en else ["disabled"])
        if hasattr(self, "_voice_settings_refresh"):
            self._voice_settings_refresh()
        if hasattr(self, "cli_manager"):
            statuses = self.cli_manager.status()
            errors = []
            for key, info in statuses.items():
                name = tr(external_software.CLI_INSTALLERS[key][0])
                if info["installed"]:
                    text, enabled = tr("{name}: 已安装", name=name), False
                elif info["state"] == "installing":
                    text, enabled = tr("{name}: 安装中…", name=name), False
                elif info["state"] == "manual":
                    text, enabled = tr("{name}: 已打开官方下载页面", name=name), True
                elif info["state"] == "error":
                    text, enabled = tr("{name}: 安装失败: {error}", name=name, error=info["error"]), True
                    errors.append(info["error"])
                else:
                    text, enabled = tr("{name}: 未安装", name=name), True
                cfg(self.cli_labels[key], text=text)
                self.cli_buttons[key].state(["!disabled"] if enabled else ["disabled"])
            cfg(self.cli_status, text=tr("安装后请在终端完成对应客户端的登录.") if not errors else "\n".join(errors),
                fg=COLORS["warn"] if errors else COLORS["text_dim"])
        statuses = self.music.status()
        blocked = self.external.location_busy
        persona = self.comm.persona_name() if self.comm is not None else ""
        selected = self.music_library.selection(persona) if persona else None
        for key, info in statuses.items():
            state = tr("已就绪") if info["ready"] else tr("未安装")
            cfg(self.music_labels[key], text=tr("{tool}: {state}", tool=tr(info["name"]), state=state))
            self.music_buttons[key].state(["disabled"] if blocked or info["ready"] else ["!disabled"])
        self.music_install.state(["disabled"] if blocked or all(s["ready"] for s in statuses.values()) else ["!disabled"])
        java_ready = self.external.java_installed
        self.java_install.state(["disabled"] if blocked or java_ready else ["!disabled"])
        if self.external.java_state in ("downloading", "installing"):
            java_text = tr("正在安装 Java… {n}%", n=self.external.java_progress)
        elif self.external.java_state == "error":
            java_text = tr("Java 安装失败: {error}", error=self.external.java_error)
        elif java_ready:
            java_text = tr("Java 17 已就绪")
        else:
            java_text = tr("Java 17 未安装")
        cfg(self.java_status, text=java_text,
            fg=COLORS["warn"] if self.external.java_state == "error" else COLORS["text_dim"])
        can_convert = any(statuses[key]["ready"] for key in music_tools.CONVERTERS)
        self.music_convert.state(["disabled"] if blocked or not can_convert else ["!disabled"])
        self.music_export_midi.state(["disabled"] if blocked or not selected or not statuses["musescore"]["ready"] else ["!disabled"])
        m = self.music
        if m.busy:
            name = tr(music_tools.TOOLS[m.current].name) if m.current in music_tools.TOOLS else ""
            progress = m.progress
            if m.state == "installing":
                text = tr("正在安装 {tool}… {n}%", tool=name, n=progress) if 0 < progress < 100 else tr("正在安装 {tool}…", tool=name)
            else:
                text = tr("正在转换… {tool}", tool=name)
        elif m.state == "error":
            text = tr("音乐任务失败: {error}", error=m.error)
        elif isinstance(m.result, music_tools.MusicResult):
            text = tr("已保存: {path}", path=m.result.files[0])
        elif m.state == "ready":
            text = tr("安装完成")
        else:
            text = ""
        cfg(self.music_status, text=text, fg=COLORS["warn"] if m.state == "error" else COLORS["text_dim"])
