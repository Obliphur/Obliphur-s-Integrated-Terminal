# -*- coding: utf-8 -*-
"""网页设置「沟通 / AI 模型」子页的操作层（不依赖 settings_*.py mixins）。"""

import os

import toast
import win32_dialogs
from i18n import tr


def open_uri(uri: str):
    try:
        os.startfile(uri)
    except OSError:
        pass


class CommWebOps:
    """为 web_comm._Page 提供沟通/模型操作，彻底断开对 CommSettingsMixin 的继承。"""

    def _open_uri(self, uri: str):
        open_uri(uri)

    def _top(self):
        fn = getattr(self.owner, "winfo_toplevel", None)
        return fn() if callable(fn) else getattr(self.owner, "master", None)

    def _comm_api(self):
        from .. import ai_dialogs
        ai_dialogs.open_model_settings(self._top(), self.comm.ai)
        self.owner.refresh()

    def _pick_task_model(self, role: str, title: str):
        from .. import ai_dialogs
        ai_dialogs.open_task_model_settings(self._top(), self.comm.ai, role, tr(title))
        self.owner.refresh()

    def _comm_open_folder(self):
        folder = self.comm.personas
        os.makedirs(folder, exist_ok=True)
        open_uri(folder)

    def _comm_open_persona_profile(self):
        from comm.comm_persona import read_profile
        from .. import persona_dialogs
        persona_dialogs.open_profile(self._top(), read_profile(self.comm.personas, self.comm.persona_name()))

    def _comm_open_partner_profile(self, name: str):
        from comm.comm_persona import read_partner_profile
        from .. import persona_dialogs
        persona_dialogs.open_profile(self._top(), read_partner_profile(self.comm.personas, name))

    def _partner_mode_choices(self):
        return [
            ("unset", tr("未设定（默认）")),
            ("single", tr("单身")),
            ("partnered", tr("已有伴侣")),
            ("natural", tr("自然发展")),
        ]

    def _partner_freq_choices(self):
        return [
            ("ask_only", tr("仅被询问时")),
            ("occasional", tr("偶尔提及")),
            ("natural", tr("自然分享")),
        ]

    def _comm_create_persona(self):
        from .. import persona_dialogs
        name = persona_dialogs.create_persona(self._top(), self.comm)
        if name:
            self.comm.set_cfg(persona=name)
            self.owner.refresh()

    def _comm_import(self):
        import comm as comm_mod
        path = win32_dialogs.open_file(
            title=tr("导入人设"),
            parent=self._top(),
            filetypes=[(tr("人设文件"), "*.txt *.md *_templates.json"), (tr("所有文件"), "*.*")],
        )
        if not path:
            return
        name = comm_mod.import_persona(self.comm.personas, path)
        if not name:
            toast.warn(tr("请选择 .txt 人设、.md 人设，或与已有人设同名且未导入过的有效 _templates.json。"))
            return
        if comm_mod.is_template_file(name):
            self.comm.reload_schedule("导入人设模板")
            toast.ok(tr("人设模板已导入"))
        else:
            self.comm.set_cfg(persona=comm_mod.companion_base(self.comm.personas, name) or name)
        self.owner.refresh()

    def _comm_restore_claudia(self):
        self.comm.restore_claudia()
        self.owner.refresh()
        toast.info(tr("已还原默认人设"))

    def _comm_pick_avatar(self, who: str):
        from ..avatar_dialog import pick_avatar
        if not self.comm.persona_name():
            toast.warn(tr("还没有选人设"))
            return
        if pick_avatar(self._top(), self.comm.avatar_dest(who)):
            self.comm.avatars_changed()
            self.owner.refresh()

    def _comm_remove_avatar(self, who: str):
        self.comm.remove_avatar(who)
        self.owner.refresh()

    def _comm_add_snapshot_ref(self):
        if self.comm is None or not hasattr(self.comm, "snapshot_refs"):
            return
        path = win32_dialogs.open_file(
            title=tr("选择参考图"),
            parent=self._top(),
            filetypes=[(tr("图片文件"), "*.png *.jpg *.jpeg *.webp *.gif"), (tr("所有文件"), "*.*")],
        )
        if not path:
            return
        from comm.comm_persona import room_personas, persona_title
        from comm.comm_snapshot import BG_TAG
        choices = [BG_TAG] + [persona_title(p) for p in room_personas(self.comm.personas)]
        self.owner._ref_draft = {
            "path": path,
            "tag": choices[0] if choices else BG_TAG,
            "outfit_preset": "",
            "note": "",
        }
        self.owner.refresh()

    def _comm_save_snapshot_ref(self):
        draft = getattr(self.owner, "_ref_draft", None)
        if not draft or self.comm is None or not hasattr(self.comm, "snapshot_refs"):
            return
        tag = str(draft.get("tag") or "").strip()
        if not tag:
            toast.warn(tr("请填写人设名或选择「背景」。"))
            return
        entry = self.comm.snapshot_refs.add_image(
            draft["path"],
            tag,
            str(draft.get("note") or "").strip(),
            outfit_preset=str(draft.get("outfit_preset") or "").strip(),
        )
        if not entry:
            toast.warn(tr("只支持 PNG / JPG / WEBP / GIF 图片。"))
            return
        self.owner._ref_draft = None
        toast.info(tr("已添加参考图：{tag}", tag=tag))

    def _comm_cancel_snapshot_ref(self):
        self.owner._ref_draft = None

    def _comm_view_snapshot_ref(self, ref_id: str):
        if self.comm is None or not hasattr(self.comm, "snapshot_refs"):
            return
        path = self.comm.snapshot_refs.ref_path(ref_id)
        if path:
            from .. import web_modal
            web_modal.show_image_modal(path, title=tr("参考图预览"))

    def _room_avatar_dest(self, actor_key: str) -> str:
        if self.comm is None:
            return ""
        av_dir = os.path.join(self.comm.dir, "avatars")
        if actor_key == "__user__":
            return os.path.join(av_dir, "room_user.png")
        return os.path.join(av_dir, self.comm._avatar_name("room_ai", actor_key))

    def _room_avatar_path(self, actor_key: str) -> str:
        p = self._room_avatar_dest(actor_key)
        return p if (p and os.path.isfile(p)) else ""

    def _comm_pick_room_avatar(self, actor_key: str):
        from ..avatar_dialog import pick_avatar
        dest = self._room_avatar_dest(actor_key)
        if not dest:
            return
        if pick_avatar(self._top(), dest):
            self.comm.avatars_changed()
            if hasattr(self.comm, "_room_map_changed"):
                try:
                    self.comm._room_map_changed(self.comm.room_store.map_description())
                except Exception:
                    pass
            self.owner.refresh()

    def _comm_remove_room_avatar(self, actor_key: str):
        dest = self._room_avatar_dest(actor_key)
        if not dest:
            return
        for f in (dest, dest[:-4] + ".full.png", dest + ".34.png", dest + ".40.png"):
            try:
                if os.path.isfile(f):
                    os.remove(f)
            except OSError:
                pass
        self.comm.avatars_changed()
        self.owner.refresh()

    def _view_room_avatar(self, actor_key: str):
        p = self._room_avatar_path(actor_key)
        if p:
            from .. import web_modal
            web_modal.show_image_modal(p, title=tr("小屋小头像预览"))

    def _view_avatar(self, who: str):
        from .. import web_modal
        web_modal.show_image_modal(self.comm.avatar_path(who), title=tr("头像预览"))
