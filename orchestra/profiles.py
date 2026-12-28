"""连接 OIT 的配置文件，网页只接收允许展示的字段。"""
import hashlib
import os
import config
import securefile
from pathlib import Path
import ai_assist as ai
from ai_assist.ai_common import PROVIDERS, CLI_PROVIDERS
from .board import require

FIELDS = ("model", "protocol", "base_url", "command", "effort", "image_quality", "family")
CLI = {"claude_code": "claude", "codex": "codex", "antigravity": "agy"}


def ensure_secure(data_dir):
    """数据目录已启用 OIT 加密时自动挂载密钥，避免读出密文或误写明文。"""
    target = os.path.abspath(os.fspath(data_dir))
    if not os.path.exists(os.path.join(target, securefile.KEYFILE)):
        return
    if not securefile.enabled() or os.path.normcase(os.path.abspath(securefile._dir or "")) != os.path.normcase(target):
        securefile.configure(target)


class Shared(ai.AIConfig):
    def save(self, **kwargs):
        # 只在用户提交表单时写入，不在读取过程中自动迁移。
        return super().save(require_encryption=True, **kwargs) if kwargs else False


class Catalog:
    def __init__(self, folder):
        self.path = Path(folder).parent / "ai_config.json"
        self.cfg = None
        self.version = None
        self.settings = self.path.with_name("app_settings.json")
        self._settings_mtime = None
        ensure_secure(self.path.parent)

    def stamp(self):
        ensure_secure(self.path.parent)
        if self.settings.exists():
            mtime = self.settings.stat().st_mtime_ns
            if mtime != self._settings_mtime:
                raw = config.load_json_file(str(self.settings), {})
                effective = raw.get("effective", {}) if isinstance(raw,dict) else {}
                config.CLI_SUBSCRIPTION_ENABLED = int(effective.get("CLI_SUBSCRIPTION_ENABLED") in (True,1,"1"))
                self._settings_mtime = mtime
        data = self.path.read_bytes() if self.path.exists() else b""
        return hashlib.sha256(data+bytes([ai.cli_subscription_enabled()])).hexdigest()

    def sync(self):
        """强制重新读取 app_settings.json 与 ai_config.json。"""
        ensure_secure(self.path.parent)
        self.version = None
        self._settings_mtime = None
        return self.view()

    def reload(self):
        stamp = self.stamp()
        if self.version != stamp:
            self.cfg = Shared(str(self.path), template=ai.DEFAULT_TEMPLATE)
            self.version = stamp
        return self.cfg

    def resolve(self, ref):
        cfg = self.reload()
        cid = ref.removeprefix("oit:")
        require(cid in cfg.profiles and cfg._visible(cid), "OIT 配置已失效，请重新绑定")
        return cfg.profile(cid)

    def view(self):
        cfg = self.reload()
        rows = []
        for c in cfg.configs():
            p = cfg.profile(c["id"])
            fields = {k: p.get(k, "") for k in FIELDS}
            provider = CLI.get(p["preset"], "api")
            rows.append(dict(fields, id="oit:"+c["id"], name=c["name"], provider=provider,
                             preset=p["preset"], hasKey=bool(p.get("api_key")), instruction="",
                             ready=ai.cli_installed(p) if provider != "api" else bool(p.get("base_url"))))
        return dict(version=self.version, active="oit:"+cfg._visible_default(), rows=rows,
                    presets={k: dict(ai.default_profile(k), label=v["label"]) for k, v in PROVIDERS.items()
                             if k not in CLI_PROVIDERS or ai.cli_subscription_enabled()})

    def modify(self, req, bound):
        cfg = self.reload()
        require(self.version == req["version"], "OIT 配置已改变，请刷新再保存")
        cid = req.get("ref", "").removeprefix("oit:")
        if cid:
            require(cid in cfg.profiles and cfg._visible(cid), "找不到配置")
        try:
            if req.get("remove"):
                require("oit:"+cid not in bound, "请先解除房间绑定")
                require(cid not in cfg.assign.values() and cid not in cfg.task_assign.values()
                        and cid != cfg.provider, "OIT 正在使用该配置")
                require(cfg.remove_config(cid), "无法删除该配置")
            else:
                preset = req["preset"]
                require(preset in self.view()["presets"], "未知供应商")
                name = req["name"].strip()
                require(0 < len(name) <= 40, "请填写配置名称")
                if not cid:
                    cid = cfg.add_config(name)
                    require(cid, "配置数量已达上限")
                require(cfg.rename_config(cid, name), "配置名称重复")
                old = cfg.profile(cid)
                params = {k: str(req[k]).strip() for k in FIELDS if k in req}
                if preset != old.get("preset"):
                    cfg.profiles[cid] = ai.default_profile(preset)
                if preset in CLI_PROVIDERS:
                    command = params.get("command") or PROVIDERS[preset]["command"]
                    require(Path(command).stem.lower() == CLI[preset] and
                            (command == CLI[preset] or Path(command).is_absolute()), "请填写对应客户端的绝对路径")
                key = req.get("key", "").strip()
                if not key and not req.get("clear") and old.get("api_key"):
                    require(old["preset"] == preset and old.get("base_url") == params.get("base_url"),
                            "改变接口地址时请重新输入密钥或清除旧密钥")
                    key = old["api_key"]
                cfg.set_profile(cid, preset=preset, api_key=key, **params)
                if key:
                    ai.check_profile(cfg.profile(cid))
            require(cfg.save(expected_version=lambda: self.stamp() == self.version),
                    "保存失败，请检查配置冲突、密钥加密和写入权限")
        finally:
            self.version = None
        return dict(self.view(), ref="oit:"+cid)

    def probe(self, req):
        p = self.resolve(req["ref"])
        try:
            if req["op"] == "models":
                return dict(models=ai.list_models(p))
            ai.check_profile(p)
            ai.chat(p, "仅回复 OK。", "连接测试", timeout=40)
            return dict(ok=True)
        except Exception as exc:
            raise ValueError("连接失败，请检查客户端、接口和模型配置") from exc
