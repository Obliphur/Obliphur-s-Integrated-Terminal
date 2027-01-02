"""连接 OIT 的配置文件，网页只接收允许展示的字段。"""
from copy import copy
import hashlib
import os
import config
import securefile
from pathlib import Path
import ai_assist as ai
from ai_assist.ai_common import PROVIDERS, CLI_PROVIDERS
from . import idle_context
from .board import require

FIELDS = ("model", "protocol", "base_url", "command", "effort", "image_quality", "family", "model_note", "orchestra_cache")
CLI = {"claude_code": "claude", "codex": "codex", "antigravity": "agy"}


def auxiliary_api(catalog, ref):
    """辅助模型只接受已配置的文本接口，不启动客户端或继承员工会话。"""
    require(isinstance(ref, str) and ref.startswith('oit:'), '请选择 OIT 共享配置')
    profile = catalog.resolve(ref)
    require(profile.get('preset') not in CLI_PROVIDERS and not ai.is_cli_profile(profile), '轻量辅助模型仅支持 API')
    try:
        ai.check_profile(profile)
    except ai.AIError as exc:
        raise ValueError('请先完善轻量辅助模型的 API 配置') from exc
    return profile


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
            fields['supports_vision'] = p.get('supports_vision') if isinstance(p.get('supports_vision'), bool) else None
            if 'context_window_tokens' in p:
                fields['context_window_tokens'] = p['context_window_tokens']
            auto_prof = dict(p)
            auto_prof.pop('context_window_tokens', None)
            det_win, det_src = ai.describe_context_window(auto_prof)
            fields['detected_context_window'] = det_win
            fields['detected_context_window_source'] = det_src
            provider = CLI.get(p["preset"], "api")
            rows.append(dict(fields, id="oit:"+c["id"], name=c["name"], provider=provider,
                             preset=p["preset"], hasKey=bool(p.get("api_key")), instruction="",
                             models=ai.models_for(p),
                             model_windows=ai.cached_model_windows(p),
                             ready=ai.cli_installed(p) if provider != "api" else bool(p.get("base_url"))))
        return dict(version=self.version, active="oit:"+cfg._visible_default(), rows=rows,
                    presets={k: dict(ai.default_profile(k), label=v["label"]) for k, v in PROVIDERS.items()
                             if k not in CLI_PROVIDERS or ai.cli_subscription_enabled()})

    def _apply(self, cfg, cid, req):
        """保存和试连共用字段校验，避免草稿把已有密钥带到新地址。"""
        preset = req["preset"]
        require(preset in PROVIDERS and (preset not in CLI_PROVIDERS or ai.cli_subscription_enabled()),
                "未知供应商或未启用订阅客户端")
        old = cfg.profile(cid)
        params = {k: str(req[k]).strip() for k in FIELDS if k in req}
        if "orchestra_cache" in params:
            require(params["orchestra_cache"] in ("", "auto", "key", "off"), "未知缓存策略")
        if "model_note" in params:
            require(len(params["model_note"]) <= 240, "模型建议须为不超过 240 字的文本")
        if preset != old.get("preset"):
            cfg.profiles[cid] = ai.default_profile(preset)
        if preset in CLI_PROVIDERS:
            command = params.get("command") or PROVIDERS[preset]["command"]
            if preset != old.get("preset") and Path(command).stem.lower() != CLI[preset]:
                command = PROVIDERS[preset]["command"]
            params["command"] = command
            require(Path(command).stem.lower() == CLI[preset] and
                    (command == CLI[preset] or Path(command).is_absolute()), "请填写对应客户端的绝对路径")
        else:
            require(params.get("protocol", "openai") in ("openai", "anthropic", "gemini"), "请选择 API 协议")
            params["command"] = ""
        key = req.get("key", "").strip()
        require(not (key and req.get("clear")), "请勿同时输入和清除密钥")
        if not key and not req.get("clear") and old.get("api_key"):
            require(old["preset"] == preset and old.get("base_url") == params.get("base_url"),
                    "改变接口地址时请重新输入密钥或清除旧密钥")
            key = old["api_key"]
        if 'context_window_tokens' in req or old.get('model') != params.get('model', old.get('model')):
            window = req.get('context_window_tokens')
            require(window is None or type(window) is int and 4000 <= window <= 2000000,
                    '共享上下文窗口须为 4000 至 2000000 Token')
            params['context_window_tokens'] = window
        cfg.set_profile(cid, preset=preset, api_key=key, **params)
        prof = cfg.profile(cid)
        model_name = str(prof.get('model') or '').strip()
        if model_name:
            detected = ai.model_context_window(prof, model_name)
            if detected is not None:
                cfg.set_profile(cid, detected_context_window=detected, detected_context_window_model=model_name)
        return cfg.profile(cid)

    def modify(self, req, bound):
        cfg = self.reload()
        require(self.version == req["version"], "OIT 配置已改变，请刷新再保存")
        cid = req.get("ref", "").removeprefix("oit:")
        if cid:
            require(cid in cfg.profiles and cfg._visible(cid), "找不到配置")
        try:
            if req.get("remove"):
                require("oit:"+cid not in bound, "请先解除员工或画布绑定")
                require(cid not in cfg.assign.values() and cid not in cfg.task_assign.values()
                        and cid != cfg.provider, "OIT 正在使用该配置")
                require(cfg.remove_config(cid), "无法删除该配置")
            else:
                name = req["name"].strip()
                require(0 < len(name) <= 40, "请填写配置名称")
                if not cid:
                    cid = cfg.add_config(name)
                    require(cid, "配置数量已达上限")
                require(cfg.rename_config(cid, name), "配置名称重复")
                profile = self._apply(cfg, cid, req)
                if profile.get("api_key"):
                    ai.check_profile(profile)
            require(cfg.save(expected_version=lambda: self.stamp() == self.version),
                    "保存失败，请检查配置冲突、密钥加密和写入权限")
        finally:
            self.version = None
        return dict(self.view(), ref="oit:"+cid)

    def probe_profile(self, req):
        """只在副本上套用当前表单，不占配置名额、不落盘。"""
        if "preset" not in req:
            return self.resolve(req["ref"])
        cfg = self.reload()
        require(self.version == req.get("version"), "OIT 配置已改变，请同步后重试")
        cid = req.get("ref", "").removeprefix("oit:")
        if cid:
            require(cid in cfg.profiles and cfg._visible(cid), "找不到配置")
        draft = copy(cfg)
        draft.profiles = {cid or "draft": dict(cfg.profiles[cid]) if cid else ai.default_profile()}
        return self._apply(draft, cid or "draft", req)

    def probe(self, req, profile=None):
        if profile is None:
            profile = self.probe_profile(req)
        op = req["op"]
        try:
            if op == "models":
                models = ai.list_models(profile)
            else:
                ai.check_profile(profile)
                if profile.get('preset') in CLI:
                    from .engine import turn, preflight
                    import tempstore
                    import shutil
                    provider=CLI[profile['preset']]
                    probe_prof=dict(profile)
                    if provider=='codex':
                        probe_prof['effort']='low'
                    exe=preflight(provider,probe_prof)
                    model=probe_prof.get('model','')
                    chat=dict(provider=provider,model='' if model in ('订阅模型','auto','subscription') else model,
                              agent=False,history=[],memory='')
                    folder=Path(tempstore.mkdtemp('misc',prefix='orchestra-probe-'))
                    try:
                        reply,_,_=turn(chat,'仅回复 OK，不调用工具。',folder,
                                       dict(profile=probe_prof,bridge=False,timeout=90,authorized_cli=exe,ephemeral=True))
                    finally:
                        shutil.rmtree(folder,ignore_errors=True)
                    require(reply.strip(),'客户端返回空内容')
                    return dict(ok=True,detail=exe+' · '+('文字对话' if provider=='agy' else 'MCP 可配置'+(' · 支持图片' if provider=='codex' else '')))
                reply = ai.chat(dict(profile, _origin='orchestra'), "仅回复 OK。", "连接测试", timeout=40)
        except ai.AIError as exc:
            if profile.get('preset') in CLI or profile.get('protocol') == 'cli':
                raise ValueError(str(exc) or "客户端调用失败，请检查登录状态和模型配置") from exc
            # 上游报错正文可能含密钥或其它私密字段，不回传网页。
            detail = {"config": str(exc), "auth": "密钥无效或没有权限，请检查密钥与模型权限",
                      "network": "网络连接失败或超时，请检查地址和代理",
                      "blocked": "请求被代理拦截，请检查网络规则",
                      "format": "无法读取模型列表，可手动输入模型名" if op == "models" else "响应格式不匹配，请检查协议",
                      "http": "服务商拒绝请求，请检查接口地址、协议及模型"}.get(exc.kind)
            raise ValueError(detail or "客户端或服务商返回错误，请检查登录状态和模型配置") from exc
        except ValueError as exc:
            if profile.get('preset') in CLI:
                from .runtime import _classify_error
                kind,reason=_classify_error(exc,CLI[profile['preset']])
                raise ValueError(reason if kind!='network' else '客户端调用失败，请检查登录状态、参数及模型') from exc
            raise ValueError('连接失败，请检查接口配置') from exc
        except Exception as exc:
            raise ValueError("连接失败，请检查客户端、接口和模型配置") from exc
        if op == "models":
            require(models, "未获取到模型，可手动输入模型名")
            cur_m = str(profile.get("model") or "").strip()
            return dict(models=models, windows=ai.cached_model_windows(profile),
                        detected_window=ai.model_context_window(profile, cur_m) if cur_m else None,
                        default_window=ai.DEFAULT_CONTEXT_WINDOW)
        require(reply and reply.strip(), "模型返回了空内容，请检查模型和协议")
        return dict(ok=True)
