"""P13 任务执行可靠性与完整性检验：需求提取、工具台账核对、虚假完成拦截与部分完成降级。"""
import copy
import hashlib
import json
import re
from . import acceptance, artifacts, relations

MAX_VERIFY_REPAIRS = 2
# 与软件版本无关：仅解析语义或快照格式变化时分别递增。
REQUIREMENT_RULES_VERSION = 2
REQUIREMENT_SCHEMA_VERSION = 1


def _fingerprint(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8', 'surrogatepass')).hexdigest()[:24]


def _basis(message, criterion, names):
    return dict(schema_version=REQUIREMENT_SCHEMA_VERSION, rules_version=REQUIREMENT_RULES_VERSION,
                original_version=_fingerprint([message, criterion]), roster_version=_fingerprint(sorted(names)))


_CN_NUM = {**dict(two=2, three=3, four=4, five=5, six=6), "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_OP_PATTERNS = (
    ("write_file", re.compile(r"(?:写入文件|保存(?:到|为)文件|写入工作区|修改文件|生成文件|新建文件|创建文件|写文件|write_file|\b(?:write|save) (?:a |the )?file\b)|" + acceptance.WRITE_PATH.pattern, re.I)),
    ("create_artifact", re.compile(r"(?:创建(?:独立)?成果|生成\s*Artifact|create_artifact)", re.I)),
    ("browser_test", acceptance.WEB_TEST),
    ("run_test", re.compile(r"(?:(?:运行|执行|跑(?:一下|通)?|必须通过|必须|并)[ \t]*(?:单元测试|测试|自检)|run_test|\brun (?:the )?tests?\b)|" + acceptance.TEST_COMMAND.pattern + "|" + acceptance._TEST_FILE_REQ.pattern, re.I)),
    ("review_artifact", re.compile(r"(?:提交(?:审核|审查)|review_artifact|request_review)")),
)
_CLAIM_PATTERNS = (
    ("write_file", re.compile(r"(?:已(?:成功)?写入|文件已(?:保存|写入|更新)|已修改并保存|落盘修复|已确认并修复|已修复[^\n。；]{0,20}(?:缺陷|问题|Bug|漏洞)|已(?:修改|改动|更新|落盘)(?:并保存|了)?|新增(?:私有|辅助|文件|方法|函数|路由|接口|\s*helper))", re.I)),
    ("create_artifact", re.compile(r"(?:已创建(?:独立)?成果|已生成\s*Artifact)")),
    ("run_test", re.compile(r"(?:(?:自检|测试)(?:已|都)?(?:全部)?通过(?!后|时|才能|才可)|退出码\s*(?:为\s*)?0)")),
)
_DIST_HINT = re.compile(r"(?:分别|各自|每人|逐一|独立(?:生成|完成|回答|输出)|各自生成|各自报)")
_WORKER_NUM_RE = re.compile(
    r"(?<!\d)([2-9]|[1-9]\d|[两二三四五六]|\btwo|\bthree|\bfour|\bfive|\bsix)\s*(?:个|名|位)?\s*(?:员工|同事|房间|成员|下属|人(?!称|物|格|次|民|组)|workers?\b|rooms?\b|employees?\b|agents?\b)", re.I
)


_ASSIGN_PREFIX = re.compile(
    r'(?:委派|委托|安排|分配给?|分派给?|派发给?|交给|派出|指定|指派|派遣|调用|派给|找|让|由|请|要求|动用|组织|招募|派|'
    r'\b(?:ask|assign|delegate to|use|dispatch))\s*(?:(?:至少|另|另外|共|不同的|各)\s*)*$', re.I)
_ASSIGN_ACTION = re.compile(
    r'^(?:分别|各自|逐一|并行|独立|协作|协同|分工|负责|汇总|执行|交付|参与|完成|处理|审核|审查|复核|开发|报数|回答|回复|撰写|调研|\bto\s+)', re.I)


def _assigned(before, after):
    """产品人数、场景房间和示例不是派工人数。仅在同一分句内找派工依据。"""
    if re.search(r'(?:例如|比如|举例|示例|后续规划|远期规划|另排后续|以后再做|暂缓|暂不实施)', before + after):
        return False
    if re.match(r'(?:游戏|模式|联机|玩法|副本|对战|换装|角色|入住|场景|容量|上限|下限|YSM\b)', after, re.I):
        return False
    return bool(_ASSIGN_PREFIX.search(before) or _ASSIGN_ACTION.search(after))


def _extract_named_targets(text, connected_names):
    if not text or not connected_names:
        return []
    hits = []
    for name in sorted(connected_names, key=len, reverse=True):
        if name and name in text and name not in hits:
            hits.append(name)
    return hits


_NON_ACTION = re.compile(
    r"(?:不要|请勿|禁止|不得|不准|无需|不必|不允许|不可|避免|只读|仅分析|只分析|介绍|解释|举例|"
    r"如何|怎么|仅说明|只说明|不需要|不用|不(?=运行|写入|保存|跑|修改|修复|修正|委托|委派|派发|分派|分工|协作|测试|独立|执行|做独立)|\b(?:do not|don't|never|without|explain|describe|how to)\b)", re.I)


def _action_text(text):
    # 否定范围截至分句末尾；不能把“不要运行测试”变成自动补办指令。
    positive, excluded = [], []
    for part in re.split(r"[，,。；;！!?？\n]|但是|而是|但要|改为", text):
        marker = _NON_ACTION.search(part)
        positive.append(part[:marker.start()] if marker else part)
        if marker:
            excluded.append(part[marker.start():])
    return "\n".join(positive), "\n".join(excluded)


def _instructions(message):
    # 冒号后的待译文本仅是材料，不能当作工具要求或触发额外复核。
    match = re.search(r'(?:翻译|中译英|英译中|译成|译为|translate\b)[^：:\n]{0,32}[：:]', message, re.I)
    if match:
        return message[:match.end()]
    return re.sub(r'([“「])[^”」]*[”」](?=\s*(?:翻译|译为|译成|翻成))', '', message)


def extract_requirements(message, criterion="", connected_names=()):
    """优先用零费用本地规则提取结构化执行要求；仅复杂语义验收条件标记需要模型复核。"""
    msg = str(message or "").strip()
    crit = str(criterion or "").strip()
    combined = f"{_instructions(msg)}\n{crit}".strip()
    connected_names = sorted(set(connected_names))

    combined, excluded = _action_text(combined)
    min_workers = 0
    # 台账只计下属。“三人都限本目录”不是新增派工，只有明示含主管的总数才扣除主管。
    team_counts = []
    for m in _WORKER_NUM_RE.finditer(combined):
        tok = m.group(1).lower()
        count = _CN_NUM.get(tok) or int(tok)
        before = combined[max(0, m.start()-40):m.start()].rsplit('\n', 1)[-1].rstrip()
        after = combined[m.end():m.end()+64].split('\n', 1)[0].strip()
        worker_limit = (re.fullmatch(r'(?:本次|要求|需要|必须|团队|派工人数|员工人数|：|:|\s)*(?:至少|最少|最低|不少于)', before)
                        and not after and re.search(r'员工|同事|下属|workers?|employees?', m[0], re.I))
        if not worker_limit and not _assigned(before, after) and not (
                re.search(r'(?:含|包括|加上|连同|算上)(?:你|主管|负责人)(?:本人)?(?:在内)?[）)]?(?:共|总共|一共)?$', before)
                or re.match(r'[（(]?(?:含|包括|算上)(?:你|主管|负责人)', after)):
            team_counts.append(count)
            continue
        if m[0].endswith(('人', '成员')):
            if (re.search(r'(?:含|包括|加上|连同|算上)(?:你|主管|负责人)(?:本人)?(?:在内)?[）)]?(?:共|总共|一共)?$', before)
                    or re.match(r'(?:[（(]?(?:含|包括|算上)(?:你|主管|负责人)|[（(]?(?:你|主管|负责人)在内)', after)):
                team_counts.append(count)
                count -= 1
            elif (not re.search(r'(?:委派|安排|分派|派发给?|交给|让|要求|派出|指定|找|请)(?:至少|另)?$', before)
                  and re.match(r'(?:都|均|一律|全部)?(?:限|只|不得|禁止|不能|不许|遵守|须遵守)', after)):
                team_counts.append(count)
                continue
        min_workers = max(min_workers, count)

    named = _extract_named_targets(combined, connected_names)
    distinct_hint = bool(_DIST_HINT.search(combined))
    if distinct_hint and len(named) >= 2:
        min_workers = max(min_workers, len(named))
    elif distinct_hint and min_workers == 0 and re.search(r"(?:多(?:名|个|位)|全部|所有).{0,6}(?:员工|房间|下属)", combined):
        min_workers = max(2, len(connected_names)) if connected_names else 2

    required_ops = [op for op, pat in _OP_PATTERNS if pat.search(combined)]
    required_targets = named if (distinct_hint or len(named) >= 2 or re.search(r"(?:交给|由|必须).{0,12}(?:完成|执行|审查)", combined)) else []

    # 复杂语义验收标准（非空且非纯数字/工具关键词）才触发额外模型终审
    stripped_crit = crit
    for _, pat in _OP_PATTERNS:
        stripped_crit = pat.sub("", stripped_crit)
    stripped_crit = _WORKER_NUM_RE.sub("", stripped_crit).strip(" ，。；：、,.!！?？")
    needs_model_check = bool(crit and len(stripped_crit) >= 8)

    return dict(
        **_basis(msg, crit, connected_names), source="rules",
        min_workers=min_workers,
        team_counts=team_counts,
        worker_counts=sorted({_CN_NUM.get(m[1].lower()) or int(m[1]) for m in _WORKER_NUM_RE.finditer(combined)}),
        distinct_workers=bool(distinct_hint or min_workers >= 2),
        required_targets=required_targets,
        required_ops=required_ops,
        excluded_ops=[op for op, pat in _OP_PATTERNS if pat.search(excluded) and op not in required_ops],
        excluded_targets=[name for name in connected_names if name in excluded and name not in combined],
        excluded_count=bool(_WORKER_NUM_RE.search(excluded)),
        staff_request=bool(min_workers or re.search(r'委派|委托|分派|派工|派发|分工|下属|\bdelegate\b', combined, re.I)),
        needs_model_check=needs_model_check,
        needs_extraction=bool(crit or len(re.findall(r"[；;\n]|然后|最后|依赖|汇总后", msg)) >= 3),
    )


def enrich_requirements(reqs, data, names):
    """模型只能追加白名单中的要求，不能消除本地硬约束或创建新授权。"""
    if not isinstance(data, dict):
        return
    # 只保留实际采纳的增量。不能把已经合并的插话或旧规则结果误当成模型独立提出的要求。
    extra = reqs.setdefault('model_requirements', {})
    count = data.get("min_workers")
    if (reqs.get('staff_request') and not reqs.get('excluded_count') and type(count) is int
            and reqs['min_workers'] < count <= 99 and count in reqs.get('worker_counts', ())
            and count not in reqs.get('team_counts', ())):
        reqs['min_workers'] = extra['min_workers'] = count
        reqs['distinct_workers'] |= count >= 2
    for key, allowed in (("required_targets", names), ("required_ops", [op for op, _ in _OP_PATTERNS])):
        values = data.get(key)
        if isinstance(values, list):
            if key == 'required_targets' and reqs.get('staff_revoked'):
                continue
            excluded = reqs.get('excluded_ops' if key == 'required_ops' else 'excluded_targets', ())
            for value in allowed:
                if value in values and value not in excluded and value not in reqs[key] and value not in reqs.get('revoked_ops', ()):
                    # 独立成果及其审核必须有原文依据，不能从普通代码交付推导。
                    if key == 'required_ops' and value in ('create_artifact', 'review_artifact'):
                        suggestions = reqs.setdefault('suggested_ops', [])
                        if value not in suggestions:
                            suggestions.append(value)
                        continue
                    reqs[key].append(value)
                    extra.setdefault(key, []).append(value)
    reqs["source"] = "rules+model"


def successful(tool, output):
    if tool == 'browser_test':
        return bool(getattr(output, 'browser_receipt', {}).get('frame') and output.metadata.get('returncode') == 0)
    # 结构化工具返回对象（ReadResult/Reused/WriteResult/edit_tools.Result）不从文件正文推断成败。
    if hasattr(output, 'version') and hasattr(output, 'total_lines'):
        return True
    if hasattr(output, 'after_sha'):
        return True
    if hasattr(output, 'changes') and isinstance(getattr(output, 'changes'), list):
        return True
    if hasattr(output, 'rel_path') and tool == 'read_handoff':
        return True
    text = str(output).removeprefix("（幂等防重命中，已跳过重复执行）")
    if tool in ('git', 'project_test', 'run_test', 'run_program'):
        meta = getattr(output, 'metadata', {})
        code = meta.get('returncode', meta.get('exit_code'))
        if type(code) is int:
            return code == 0
        if text.startswith('退出码 '):
            return text.splitlines()[:1] == ['退出码 0']
    if tool in ("run_test", "run_program"):
        return text.splitlines()[:1] == ["退出码 0"]
    if tool in ('write_file', 'create_artifact', 'review_artifact') and not text.strip():
        return False
    return not text.startswith(("工具调用错误：", "调用失败：", "工具调用失败：", "执行失败：", "操作失败：", "用户拒绝", "未授权", "权限不足", "凭证失效"))


def _parse_step_entry(raw):
    if isinstance(raw, str) and raw.startswith("[已折叠] "):
        m = re.match(r"\[已折叠\]\s*([a-zA-Z0-9_]+)\((.*?)\)\s*→\s*(.*)$", raw, re.S)
        if m:
            try:
                args = json.loads(m.group(2)) if m.group(2).strip().startswith("{") else {}
            except ValueError:
                args = {}
            return m.group(1), args, m.group(3), successful(m.group(1), m.group(3))
        return None
    try:
        arr = json.loads(raw)
        if isinstance(arr, list) and len(arr) == 3 and isinstance(arr[0], str):
            args = arr[1] if isinstance(arr[1], dict) else {}
            out = str(arr[2] or "")
            ok = successful(arr[0], out)
            return arr[0], args, out, ok
    except (ValueError, TypeError):
        pass
    return None


def _batch_tools(output):
    # 仅拆解运行时允许的安全批次，不能让文件正文或伪造的嵌套输出充当自检凭证。
    try:
        entries = json.loads(output)
    except (TypeError, ValueError, RecursionError):
        return []
    return [item['tool'] for item in entries if isinstance(item, dict) and 'output' in item
            and item.get('tool') in ('read_file', 'read_handoff', 'create_artifact')
            and successful(item['tool'], item['output'])] if isinstance(entries, list) else []


def build_ledger(tree, store=None, rooms=None):
    """基于节点快照、步骤工具记录与成果库构造客观执行台账。"""
    nodes = tree.get("nodes") or []
    rooms = rooms or {}
    root_id = nodes[0].get("id", "") if nodes else ""
    tool_calls = []
    succeeded_tools = set()
    completed_children = []
    failed_children = []
    distinct_workers = {}
    dispatched = set()

    for nd in nodes:
        nid = nd.get("id", "")
        rid = nd.get("target", "")
        rname = rooms.get(rid, {}).get("name", rid)
        if nd.get("parent"):
            st = nd.get("state", "")
            act = nd.get("action", "send")
            if act != "notice" and rid:
                dispatched.add(rid)
            if (st == "已完成" and act != "notice" and rid and not nd.get('blocked')
                    and str(nd.get('output') or '').strip()):
                entry = dict(id=nid, target=rid, room=rname, action=act, state=st, output=nd.get("output", ""))
                completed_children.append(entry)
                distinct_workers.setdefault(rid, entry)
            elif st in ("失败", "已中断", "已取消"):
                failed_children.append(dict(id=nid, target=rid, room=rname, state=st, error=nd.get("error", "")))
        evidence=nd.get('evidence')
        for raw in evidence if evidence is not None else nd.get('steps') or []:
            parsed = raw if evidence is not None else _parse_step_entry(raw)
            if not parsed:
                continue
            tname, args, out, ok = parsed
            tool_calls.append(dict(node=nid, room_id=rid, room=rname, tool=tname, args=args, output=out, ok=ok))
            if ok:
                succeeded_tools.add(tname)
                if tname == 'batch_readonly':
                    succeeded_tools.update(_batch_tools(out))
                if acceptance.is_test(tool_calls[-1]):
                    succeeded_tools.add('run_test')

    art_rows = []
    if store is not None and tree.get("id"):
        try:
            art_rows = artifacts.list_for_task(store, tree["id"], include_content=False)
        except Exception:
            art_rows = []
    if art_rows:
        succeeded_tools.add("create_artifact")
        if any(a.get("status") in ("已通过", "已驳回") for a in acceptance.current_artifacts(art_rows)):
            succeeded_tools.add("review_artifact")

    return dict(
        root_id=root_id,
        completed_children=completed_children,
        failed_children=failed_children,
        dispatched_worker_targets=sorted(dispatched),
        distinct_worker_targets=distinct_workers,
        distinct_worker_names=[v["room"] for v in distinct_workers.values()],
        tool_calls=tool_calls,
        succeeded_tools=sorted(succeeded_tools),
        artifacts=art_rows,
    )


def detect_fabrication(node, candidate_text, ledger, *, reqs=None, is_root=False):
    """拦截声称执行了未在真实工具调用与子任务台账中出现的声明。"""
    text = str(candidate_text or "").strip()
    if not text or node.get("directory"):
        return []
    message = str(node.get('message') or '')
    if acceptance.TRANSLATE.search(_instructions(message)) and not (reqs or {}).get('required_ops'):
        return []  # 译文中的操作描述不是助手自称已执行。
    text = re.sub(r'(?:未能|没有|并非|不能|无法|尚未|未|未见|并未|不代表|无法确认)(?:确认|证明|声称|保证|完成|做|做任何)?(?:测试|自检|文件|任何|代码|生产代码)?(?:已)?(?:通过|写入|保存|更新|修复|修改|改动|落盘|新增)', '', text)
    succeeded = set(ledger.get("succeeded_tools") or ())
    # 若仅统计本节点对自身宣称的局部工具动作（非全局子节点）
    node_tools = {c["tool"] for c in ledger.get("tool_calls", []) if c.get("node") == node.get("id") and c["ok"]}
    all_tools = succeeded | node_tools
    issues = []
    for tool_name, pat in _CLAIM_PATTERNS:
        if tool_name == 'run_test' and 'run_program' in all_tools and not re.search('测试|自检', text):
            continue
        if tool_name == 'write_file' and all_tools.intersection(('write_file', 'edit_file', 'apply_patch')):
            continue
        if pat.search(text) and tool_name not in all_tools:
            issues.append(f"回答声称已完成 {tool_name} 操作，但执行台账中无对应成功调用记录")
    web_claim = re.search(r'(?:^|[，。；：\n])\s*(?:我|本次)?(?:已(?:经)?(?:在|用|通过)?(?:浏览器|Edge|Chrome)(?:中)?(?:完成)?(?:实测|运行验证|验收)|(?:浏览器|Edge|Chrome)(?:实测|验收|测试)(?:已)?通过)(?!后|时)', text, re.I)
    if web_claim and not any(c.get('tool') == 'browser_test' and c.get('ok') and (c.get('args') or {}).get('_browser', {}).get('frame')
                             for c in ledger.get('tool_calls', ())):
        issues.append('没有网页自检成功回执，不能将普通测试称为浏览器实测；请按已有证据更正说明')
    elif (all_tools.intersection(('write_file', 'edit_file', 'apply_patch'))
            and not all_tools.intersection(('run_test', 'run_program'))
            and re.search(r'(?:^|[，。；：\n])\s*(?:我|本次)?(?:已(?:经)?(?:在|用)?(?:浏览器|Edge|Chrome)?(?:实测|运行验证)|(?:浏览器)?实测(?:已)?通过)(?!后|时)', text, re.I)):
        issues.append('交付声称已实测，但没有运行回执；请按已有证据更正说明，勿擅自运行')
    if (re.search(r'(?:^|[，。；：\n])\s*(?:我|本次)?已(?:经)?(?:把|将)?(?:\d+张)?参考图(?:传给|发送给|发给|提交给|传入)(?:了)?生图模型|(?:^|[，。；：\n])\s*(?:我|本次)?已(?:经)?(?:携带|带上|带)参考图(?:调用生图模型|生图)', text)
            and not any(c.get('ok') and c.get('tool') == 'generate_image' and (c.get('args') or {}).get('references')
                        for c in ledger.get('tool_calls', ()))):
        issues.append('没有携带参考图的生图成功回执，请更正交付说明，勿擅自重复付费生图')
    claimed = re.search(r"已(?:经)?(?:分别)?(?:安排|委托|派发给|分派给)\s*((?:[2-9两二三四五六])\s*(?:位|名|个)?(?:员工|房间|下属))", text)
    dispatched = ledger.get('dispatched_worker_targets', ledger.get('distinct_worker_targets')) or ()
    if is_root and claimed and len(dispatched) < extract_requirements('委派' + claimed[1])["min_workers"]:
        issues.append("回答声称已委派多名员工，但台账中的实际派发人数不足")
    if is_root and reqs and reqs.get("min_workers", 0) >= 2:
        actual = len(ledger.get("distinct_worker_targets") or {})
        if actual < reqs["min_workers"]:
            # 若明确说明了缺失或部分完成则不算虚报；仅拦截伪装全部完成的说法
            honest_gap = bool(re.search(r"(?:未能|无法|缺少|只有|仅|不足|部分完成|未完成)", text))
            claim_all = bool(re.search(r"(?:两位|两名|三位|全部|各位|分别).{0,10}(?:结果|完成|如下|生成|返回)", text))
            if claim_all and not honest_gap:
                issues.append(f"回答声称已完成多名员工结果，但实际仅收到 {actual} 名不同员工的交付")
    return issues


def _available_downstream(graph, source_id):
    rooms = {r["id"]: r for r in graph.get("rooms", [])}
    out = []
    for edge in graph.get("edges", []):
        if source_id not in edge:
            continue
        other = edge[1] if edge[0] == source_id else edge[0]
        if other in ("main", source_id) or other not in rooms:
            continue
        rm = rooms[other]
        if rm.get("paused") or not (rm.get("profile") or rm.get("portal")):
            continue
        if relations.allowed(graph, source_id, other, "delegate") or relations.allowed(graph, source_id, other, "send"):
            out.append(rm)
    return out


def _revoke_clause_ops(clause):
    """从显式撤销/取消分句中识别被撤销的操作与格式约束。"""
    revoked = set()
    for op, pat in _OP_PATTERNS:
        if pat.search(clause):
            revoked.add(op)
    if re.search(r'(?:测试|自检|单测|单元测试|pytest|unittest)', clause, re.I):
        revoked.add('run_test')
        if not re.search(r'单元|pytest|unittest|单测', clause, re.I):
            revoked.add('browser_test')
    revoked_json = bool(re.search(r'\bjson\b', clause, re.I))
    revoked_indep = bool(re.search(r'独立(?:复核|审核|审查|评审|验收|复审)|交叉复核|independent review', clause, re.I))
    revoked_fields = set(re.findall(r'(?:包含|保留)(?:字段|标题)?[“「`"]([^”」`"\n]{1,64})[”」`"]', clause))
    return revoked, revoked_json, revoked_indep, revoked_fields


_REVOKE_HINT = re.compile(
    r'(?:取消|撤销|不用(?:再)?|无需(?:再)?|不需要(?:再)?|不必(?:再)?|不再(?:需要|要求)?|移除|去掉|省略|跳过|免去|不要(?:再)?|禁止|不得|改为(?:普通文本|自然语言|纯文本|非\s*JSON))',
    re.I,
)
_JSON_REQ = re.compile(r'(?:仅|只|严格)(?:以|用)?(?:输出|返回|给出)(?:合法|有效|纯)?\s*JSON\b|(?:合法|有效|标准|纯)\s*JSON|JSON\s*格式', re.I)
_PLAIN_REQ = re.compile(r'(?:仅|只|严格)(?:以|用)?(?:输出|返回|给出)(?:普通|纯)?文本|自然语言(?:格式|输出|回复)?', re.I)


def _base_requirements(tree, message, criterion, names):
    """规则、模型增量、无来源的旧约束分开重建。返回的容器可修改，不写回旧快照。"""
    old = tree.get('requirements')
    old = old if isinstance(old, dict) else {}
    if (old.get('schema_version') or 0) > REQUIREMENT_SCHEMA_VERSION:
        # 旧程序意外读取高版本快照时，不覆盖它无法理解的要求。
        raise ValueError('任务要求来自更高版本，请更新后再续办')
    # 未传图的只读调用沿用已核对的名单版本，不把它误作“员工全部消失”。
    base = old.get('rule_base') or {}
    basis = _basis(message.strip(), criterion.strip(), names or ())
    roster = set(names or ())
    if names is None:
        basis['roster_version'] = old.get('roster_version')
    # 已点名的人即使暂时断开也不能被悄悄替换或删除。保留姓名不代表签发权限。
    roster.update(old.get('required_targets') or ())
    roster.update(base.get('required_targets') or ())
    names = sorted(roster)
    # 仅缓存纯规则基线；不将上次合并后的补充、撤销或模型结果再次当作原文。
    if not base or not all(base.get(k) == old.get(k) == v for k, v in basis.items()):
        base = extract_requirements(message, criterion, names)
        if basis['roster_version']:
            base['roster_version'] = basis['roster_version']
    reqs = copy.deepcopy(base)
    reqs['rule_base'] = copy.deepcopy(base)
    model = old.get('model_requirements')
    legacy = old.get('legacy_requirements')
    if not old.get('schema_version'):
        # 旧版本的 rules+model 没有增量来源。仅重放可重新验证的候选，产品人数不能穿透新规则。
        if old.get('source') == 'rules+model':
            model = old
        elif old.get('source') != 'rules' and old:
            legacy = {k: old[k] for k in ('min_workers', 'required_targets', 'required_ops', 'needs_model_check') if old.get(k)}
    if isinstance(model, dict) and old.get('original_version', basis['original_version']) == basis['original_version']:
        enrich_requirements(reqs, model, names)
        for op in old.get('suggested_ops', ()):
            if op in ('create_artifact', 'review_artifact') and op not in reqs['required_ops']:
                hints = reqs.setdefault('suggested_ops', [])
                if op not in hints:
                    hints.append(op)
    if legacy:
        # 无来源的历史硬约束不自动放宽，仍由后续明确的用户补充或撤销覆盖。
        reqs['legacy_requirements'] = copy.deepcopy(legacy)
        reqs['min_workers'] = max(reqs['min_workers'], int(legacy.get('min_workers') or 0))
        reqs['distinct_workers'] |= reqs['min_workers'] >= 2
        reqs['needs_model_check'] |= bool(legacy.get('needs_model_check'))
        for key in ('required_targets', 'required_ops'):
            reqs[key].extend(v for v in legacy.get(key, ()) if v not in reqs[key])
    if tree.get('required_rooms') or old.get('required_rooms'):
        reqs['required_rooms'] = list(tree.get('required_rooms') or old['required_rooms'])
    return reqs, names


def _staff_supplement(reqs, part, names):
    """只在存在明确派工语义时增减人数，不让普通数字、员工名字或非用户消息改变要求。"""
    if _REVOKE_HINT.search(part):
        # 不把“不要安排测试”“员工不用测试”“不要取消人数要求”等错误地当成撤销分工。
        tail = _REVOKE_HINT.split(part, maxsplit=1)[-1].strip()
        if _REVOKE_HINT.search(tail):
            return
        cancel_staff = re.fullmatch(r'(?:再)?(?:委派|分派|分工|派工|派出|派发|安排(?:其他|任何)?(?:员工|下属))'
                                    r'(?:给)?(?:其他|任何)?(?:员工|下属)?(?:工作|任务|执行)?', tail)
        cancel_limit = re.fullmatch(r'(?:原有|原来|之前|此前|最低|原|对|的|员工|下属|派工|委派|分派|工作|任务|所有|任何|明确|强制|至少|\s)*'
                                    r'人数(?:的)?(?:要求|限制|门槛)?', tail)
        m = _WORKER_NUM_RE.search(tail)
        cancel_count = (m and re.fullmatch(r'(?:原有|原来|原|至少|安排|委派|派出|派|分派|让|由|要求|\s)*', tail[:m.start()])
                        and re.fullmatch(r'(?:的)?(?:要求|限制|人数要求|人数限制|分别执行|分别完成|参与|分工|协作|派工要求|执行)?',
                                         tail[m.end():].strip()))
        if cancel_staff:
            reqs.update(required_targets=[], staff_revoked=True)
        if cancel_staff or cancel_limit or cancel_count:
            reqs.update(min_workers=0, distinct_workers=False, staff_request=bool(reqs['required_targets']), excluded_count=True)
        return
    if not (_WORKER_NUM_RE.search(part) or any(name in part for name in names)):
        return
    replace = bool(re.search(r'改为|改成|改派|改由|换成|只需|只要', part))
    revised = part
    if replace and reqs['min_workers']:
        revised = re.sub(r'^(?:派工人数|员工人数|人数要求|人数)?(?:改为|改成|换成|只需|只要)\s*(?=[2-9两二三四五六])', '委派', part)
    current = extract_requirements(revised, connected_names=names)
    if not (current['min_workers'] or current['required_targets']):
        return
    if replace:
        reqs.update(min_workers=0, required_targets=[], distinct_workers=False)
    reqs['min_workers'] = max(reqs['min_workers'], current['min_workers'])
    reqs['distinct_workers'] |= current['distinct_workers']
    reqs['required_targets'].extend(n for n in current['required_targets'] if n not in reqs['required_targets'])
    reqs.update(staff_request=True, excluded_count=False)
    reqs.pop('staff_revoked', None)


def effective_requirements(tree, root_node, connected_names=None):
    """按时间顺序合并原指令、验收标准与补充指示，得出带版本的有效要求。明确撤销优先，冲突时标记 conflict。"""
    message = str(root_node.get('message') or '')
    criterion = str(tree.get('criterion') or '')
    instructions = [
        item for item in (root_node.get('instructions') or ())
        if isinstance(item, dict) and item.get('source', 'main') == 'main' and str(item.get('message') or '').strip()
    ]
    base_text, _ = _action_text(_instructions(message) + '\n' + criterion)
    reqs, names = _base_requirements(tree, message, criterion, connected_names)

    effective_ops = list(reqs.get('required_ops') or ())
    revoked_ops = set()
    revoked_json = False
    require_json = bool(_JSON_REQ.search(base_text))
    require_plain = bool(_PLAIN_REQ.search(base_text))
    revoked_indep = False
    require_indep = bool(acceptance._INDEPENDENT.search(base_text) or tree.get('independent_review') is True)
    revoked_fields = set()
    extra_lines = []
    conflict = False
    conflict_reason = ''

    # 同一原始文本内无显式改口词却自相矛盾
    if require_json and require_plain and not _REVOKE_HINT.search(base_text):
        conflict = True
        conflict_reason = '要求同时包含纯 JSON 与纯文本格式冲突'

    for item in instructions:
        raw_ins = str(item.get('message') or '').strip()
        parts = [p.strip() for p in re.split(r'[，,。；;！!?？\n]|但是|而是|但要', raw_ins) if p.strip()]
        for part in parts:
            _staff_supplement(reqs, part, names)
            if _REVOKE_HINT.search(part):
                r_ops, r_json, r_indep, r_fields = _revoke_clause_ops(part)
                if r_ops:
                    revoked_ops.update(r_ops)
                    effective_ops = [op for op in effective_ops if op not in r_ops]
                    if 'run_test' in r_ops:
                        extra_lines = [
                            l for l in extra_lines
                            if not re.search(r'(?:测试|自检|单测|单元测试|pytest|unittest|run_test)', l, re.I)
                        ]
                if r_json:
                    revoked_json = True
                    require_json = False
                    extra_lines = [l for l in extra_lines if not _JSON_REQ.search(l)]
                if r_indep:
                    revoked_indep = True
                    require_indep = False
                    extra_lines = [l for l in extra_lines if not acceptance._INDEPENDENT.search(l)]
                if r_fields:
                    revoked_fields.update(r_fields)
                    extra_lines = [
                        l for l in extra_lines
                        if not any(rf in l for rf in r_fields)
                    ]
            else:
                for op, pat in _OP_PATTERNS:
                    if pat.search(part):
                        revoked_ops.discard(op)
                        if op not in effective_ops:
                            effective_ops.append(op)
                if _JSON_REQ.search(part):
                    revoked_json = False
                    require_json = True
                    require_plain = False
                elif _PLAIN_REQ.search(part):
                    if require_json and not revoked_json:
                        # 未显式撤销 JSON 却又要求纯文本 -> 视为冲突
                        conflict = True
                        conflict_reason = '最新指示要求纯文本，但此前要求合法 JSON 且未明确撤销'
                    else:
                        require_plain = True
                if acceptance._INDEPENDENT.search(part):
                    revoked_indep = False
                    require_indep = True
                for f in re.findall(r'(?:须|要求|需要)(?:包含|保留)(?:字段|标题)?[“「`"]([^”」`"\n]{1,64})[”」`"]', part):
                    revoked_fields.discard(f)
                extra_lines.append(part)

    # 从原始文本中剔除已被后续插话明确撤销的约束（测试/JSON/字段/独立复核）
    kept_base_lines = []
    for line in base_text.splitlines():
        l = line
        if 'run_test' in revoked_ops:
            l = re.sub(r'(?:(?:运行|执行|跑(?:一下|通)?|必须通过|必须|并)[ \t]*(?:单元测试|测试|自检)|run_test|\brun (?:the )?tests?\b)|' + acceptance.TEST_COMMAND.pattern, '', l, flags=re.I)
            l = re.sub(r'(?:运行|执行|跑(?:一下|通)?|通过|必须通过|测试|\brun\b)[ \t]*[「“`"\']?(?:[\w./\\-]+/)?(?:test_[\w-]+|[\w-]+_test|[\w-]+_check)\.py(?:::[A-Za-z0-9_\[\]-]+)?', '', l, flags=re.I)
        if revoked_json:
            l = re.sub(r'(?:仅|只|严格)(?:以|用)?(?:输出|返回|给出)(?:合法|有效|纯)?\s*JSON\b|(?:合法|有效|标准|纯)\s*JSON|JSON\s*格式', '', l, flags=re.I)
        if revoked_indep:
            l = acceptance._INDEPENDENT.sub('', l)
        for rf in revoked_fields:
            l = re.sub(r'(?:须|要求|需要)(?:包含|保留)(?:字段|标题)?[“「`"]' + re.escape(rf) + r'[”」`"]', '', l)
        if l.strip():
            kept_base_lines.append(l.strip())

    # 拼出有效验收文本（保留未撤销的基础要求 + 后续正向补充要求）
    combined_parts = list(kept_base_lines) + extra_lines
    if require_json and not revoked_json and not any(_JSON_REQ.search(s) for s in combined_parts):
        combined_parts.append('要求输出合法 JSON')
    effective_text = '\n'.join(combined_parts)
    supplements = [str(i.get('message') or '').strip() for i in instructions]
    # 业务答复只计入变更指纹，不当成工具授权或可执行文本，也不复制敏感表单答复。
    supplement_version = _fingerprint(supplements)
    decision_version = _fingerprint(root_node.get('work_decisions') or [])
    version_src = [reqs['rules_version'], reqs['original_version'], supplement_version, decision_version,
                   reqs['min_workers'], reqs.get('required_rooms'), reqs['required_targets'], effective_ops,
                   reqs['needs_model_check'], require_indep]
    version = f"v{len(instructions)}:{_fingerprint(version_src)}"
    updated_reqs = dict(
        reqs,
        version=version, supplement_version=supplement_version, decision_version=decision_version,
        required_ops=effective_ops,
        revoked_ops=sorted(revoked_ops),
        revoked_json=revoked_json,
        revoked_fields=sorted(revoked_fields),
        revoked_independent=revoked_indep,
        supplements=supplements,
        conflict=conflict,
        conflict_reason=conflict_reason,
    )
    return dict(
        reqs=updated_reqs,
        text=effective_text,
        version=version,
        revoked_ops=sorted(revoked_ops),
        revoked_json=revoked_json,
        revoked_fields=sorted(revoked_fields),
        revoked_independent=revoked_indep,
        require_independent=require_indep,
        supplements=supplements,
        conflict=conflict,
        conflict_reason=conflict_reason,
    )


def sync_requirements(tree, root_node, graph=None):
    """仅在执行入口或接收主用户指示时调用；同一快照幂等，调用方在原任务事务内落盘。"""
    names = None
    if graph:
        tgt = root_node.get('target', '')
        linked = {other for edge in graph.get('edges', []) if tgt in edge for other in edge if other not in ('main', tgt)}
        names = [r['name'] for r in graph.get('rooms', []) if r['id'] in linked]
    eff = effective_requirements(tree, root_node, names)
    if tree.get('requirements') != eff['reqs']:
        tree['requirements'] = eff['reqs']
    return eff


def _delivery_order(tree, calls):
    """按共享写入序号合并各节点记录，写入后的测试随同移动，避免颠倒节点内的先后关系。"""
    writers = {c['node'] for c in calls if c['ok'] and c['tool'] in ('write_file', 'delete_file')}
    if len(writers) < 2:
        return calls
    # 旧快照缺少序号时按完成时间回退；两者均缺失则保持台账顺序。
    finished = {n.get('id'): n.get('finished_at') for n in tree.get('nodes', ())}
    if all(isinstance(finished.get(nid), (int, float)) for nid in writers):
        calls = sorted(calls, key=lambda c: finished[c['node']] if c['node'] in writers else 0)
    epochs, slots = {}, []
    for i, call in enumerate(calls):
        nid = call['node']
        if call['ok'] and call['tool'] in ('write_file', 'delete_file'):
            epoch = (call.get('args') or {}).get('_write_epoch')
            if isinstance(epoch, int):
                epochs[nid] = epoch
        if nid in epochs:
            slots.append((i, epochs[nid]))
    result = list(calls)
    for (dest, _), (src, _) in zip(slots, sorted(slots, key=lambda item: item[1])):
        result[dest] = calls[src]
    return result


def _current_deliveries(tree, graph, ledger):
    """按交付目标而非员工筛选；任一目标仍有效就保留该节点，无版本依据的文本不互相覆盖。"""
    children = ledger.get('completed_children', ())
    if not children:
        return []
    rows = ledger.get('artifacts') or []
    versioned = {a['node'] for a in rows if a.get('node')}
    current = {a.get('node') for a in acceptance.current_artifacts(rows)}
    writes = [c for c in ledger.get('tool_calls', ()) if c['ok'] and c['tool'] in ('write_file', 'delete_file')
              and (c.get('args') or {}).get('path')]
    if writes:
        versioned.update(c['node'] for c in writes if c['tool'] == 'write_file')
        active, _, _ = acceptance._resolve_active_writes(tree, graph or {}, writes)
        current.update(call['node'] for _, call, _ in active.values())
    return [c for c in children if c['id'] not in versioned or c['id'] in current]


def verify_completion(tree, root_node, candidate_output, ledger, graph, *, llm_check=None):
    """完工前完整性校验，区分 已完成 / 部分完成 与可自动补办情形。"""
    return _assess(tree, root_node, candidate_output, ledger, graph, llm_check=llm_check)


def evidence_gaps(tree, root_node, ledger, graph):
    """只预检现有客观证据，不签发验收结论，不调用模型或生成补办任务。"""
    return _assess(tree, root_node, '', ledger, graph, preview=True)


def _assess(tree, root_node, candidate_output, ledger, graph, *, llm_check=None, preview=False):
    tgt = root_node.get('target', '')
    linked = {other for edge in (graph or {}).get('edges', []) if tgt in edge for other in edge if other not in ('main', tgt)}
    names = [r['name'] for r in (graph or {}).get('rooms', []) if r['id'] in linked]
    eff = effective_requirements(tree, root_node, names)
    reqs = eff['reqs']
    text = eff['text']
    report, independent = acceptance.classify(text, reqs, tree, ledger)
    if eff['revoked_independent']:
        independent = False
    elif eff['require_independent']:
        independent = True
    gaps = []
    missing_items = []
    completed_items = []
    # 仅回报受阻不是完成。主管接管写入或补派交付后仍按原始要求和证据验收。
    join = root_node.get('blocked_join')
    declared_partial = re.search(r'(?:^|[：:｜\n])\s*(?:【|\*\*)?(?:部分完成|尚未完成|未能完成|无法继续)(?=[，。；：:、】\s*]|$)',
                                 str(candidate_output or '')[:240])
    if join and tree.get('write_epoch', 0) == join['writes'] and not any(
            c.get('parent') == root_node['id'] and c.get('state') == '已完成' and c.get('output')
            and not c.get('blocked') and c.get('action') != 'notice' for c in tree['nodes'][join['nodes']:]):
        for child in tree['nodes']:
            if child['id'] in join['children'] and child.get('state') == '受阻':
                reason = '待补办：' + str(child.get('alias') or child['target']) + ' · ' + str(child.get('error') or child.get('output') or '未交付')[:160]
                gaps.append(reason)
                missing_items.append(reason)
    if declared_partial:
        gaps.append('主管明确报告任务未全部完成')
        if not missing_items:
            missing_items.append(gaps[-1])
    if eff['conflict']:
        gaps.append('要求存在冲突，请主管明确最终要求：' + eff['conflict_reason'])
        missing_items.append('要求存在冲突：' + eff['conflict_reason'])

    for stage in (tree.get('work_plan') or {}).get('stages', []):
        if stage['status'] != '已完成':
            reason = f"阶段{stage['status']}：{stage['title']}" + (' · ' + stage['note'] if stage.get('note') else '')
            gaps.append(reason)
            missing_items.append(reason)

    distinct = ledger.get("distinct_worker_targets") or {}
    # 摘要与文件版本核验使用相同的写入顺序，不改动原始台账。
    ordered_ledger = dict(ledger, tool_calls=_delivery_order(tree, ledger.get('tool_calls', ())))
    for info in _current_deliveries(tree, graph, ordered_ledger):
        completed_items.append(f"{info['room']}：{str(info.get('output') or '已完成')[:120]}")

    min_w = int(reqs.get("min_workers") or 0)
    required = tree.get('required_rooms') or reqs.get('required_rooms') or []
    names = {r['id']: r.get('name', r['id']) for r in graph.get('rooms', ())}
    for rid in required:
        if not any(c.get('target') == rid and c.get('state') == '已完成' and not c.get('blocked')
                   and c.get('action') != 'notice' and str(c.get('output') or '').strip()
                   and (not tree.get('batch_targets') or c.get('recipient')) for c in tree.get('nodes', ())):
            reason = f"必选员工「{names.get(rid, rid)}」未完成交付"
            gaps.append(reason)
            missing_items.append(reason)
    avail = _available_downstream(graph, root_node.get("target", ""))
    unused = [r for r in avail if r["id"] not in distinct]

    if min_w > 0 and len(distinct) < min_w:
        gaps.append(f"要求至少 {min_w} 名不同员工分别执行，实际仅完成 {len(distinct)} 人")
        missing_items.append(f"人数不足：需 {min_w} 名员工各自执行，当前仅 {len(distinct)} 名交付")

    done_names = set(ledger.get("distinct_worker_names") or [])
    for tname in reqs.get("required_targets") or []:
        if tname not in done_names:
            gaps.append(f"指定员工「{tname}」尚未完成交付")
            missing_items.append(f"缺少员工「{tname}」的独立执行结果")

    succeeded = set(ledger.get("succeeded_tools") or [])
    required_ops = reqs.get('required_ops') or []
    checks, kept = acceptance.inspect(tree, graph, text, str(candidate_output or '').strip(), ordered_ledger, report, required_ops, preview=preview)
    gaps.extend(checks)
    missing_items.extend(checks)
    completed_items.extend(kept)
    for op in required_ops:
        if op not in succeeded:
            gaps.append(f"缺少要求的关键操作：{op}")
            origin = ('模型提取' if op in (reqs.get('model_requirements') or {}).get('required_ops', ())
                      else '历史约束' if op in (reqs.get('legacy_requirements') or {}).get('required_ops', ())
                      else '原始要求' if op in (reqs.get('rule_base') or {}).get('required_ops', ())
                      else '任务要求或补充指令')
            missing_items.append(f"未检测到成功的 {op} 执行记录（{origin}）")

    if preview:
        return gaps
    fab_issues = detect_fabrication(root_node, candidate_output, ledger, reqs=reqs, is_root=True)
    for fi in fab_issues:
        if fi not in gaps:
            gaps.append(fi)
            missing_items.append(fi)

    unavailable = False
    if not gaps and (independent or reqs.get('needs_model_check')):
        # 调用方决定可用路由和最小披露范围。中断异常原样交给运行时续办，绝不改写为验收失败。
        review_tree = dict(copy.deepcopy(tree), independent_review=True) if independent else tree
        label = '独立复核' if independent else '复杂验收条件'
        verdict = llm_check(review_tree, candidate_output, ledger) if llm_check else None
        if not isinstance(verdict, dict) or type(verdict.get('pass')) is not bool:
            unavailable = True
            report['review'] += '；' + label + '待人工核对'
            gaps.append(label + '尚未核验：未取得有效终审结果，请人工核对')
            missing_items.extend(gaps)
        else:
            report['review'] += '；' + label + ('通过' if verdict['pass'] else '未通过')
        if not unavailable and not verdict['pass']:
            reasons = verdict.get('missing')
            if not isinstance(reasons, list) or not reasons:
                reasons = ['未满足任务验收条件']
            for item in reasons[:20]:
                gaps.append(str(item)[:500])
                missing_items.append(str(item)[:500])

    if not gaps:
        return dict(
            **report, ok=True, status="已完成", gaps=[],
            completed_items=completed_items, missing_items=[],
            can_auto_repair=False, repair_prompt="",
        )

    attempts = int(tree.get("verify_attempts") or 0)
    # 判断是否在现有拓扑授权范围内可自动补办
    has_room_capacity = True
    if min_w > 0 and len(distinct) < min_w:
        has_room_capacity = len(avail) >= min_w and len(unused) >= 1
    for tname in reqs.get("required_targets") or []:
        if tname not in done_names and not any(r["name"] == tname for r in avail):
            has_room_capacity = False

    # 同版测试重复通过、计划润色和相同查询不改变补办依据；实际版本、测试结论和复核变化才重评。
    tests = {}
    for call in ordered_ledger['tool_calls']:
        args = call.get('args') or {}
        receipt = acceptance.test_receipt(call['tool'], args)
        if receipt and not str(call.get('output') or '').startswith(acceptance._CACHED):
            tests[_fingerprint([call.get('node'), receipt])] = [args.get('_write_epoch'), call['ok']]
    stages = (tree.get('work_plan') or {}).get('stages') or []
    stable = {f"阶段{s['status']}：{s['title']}" + (' · ' + s['note'] if s.get('note') else ''):
              [s.get('id', i), s['status']] for i, s in enumerate(stages)}
    report['repair_key'] = _fingerprint([
        eff['version'], sorted({_fingerprint(stable.get(g, g.strip())) for g in gaps}),
        tree.get('write_epoch', 0), tests, report.get('evidence_level'),
        [[a.get('id'), a.get('version'), a.get('status'), a.get('review_verdict')]
         for a in acceptance.current_artifacts(ledger.get('artifacts') or [])],
        [[c.get('id'), c.get('output_revision')] for c in tree.get('nodes', ())
         if c.get('parent') and c.get('state') == '已完成' and c.get('action') != 'notice']])
    # 旧快照才需要从最近的宿主补办提示还原。
    repeated = False
    if attempts and tree.get('repair_version', eff['version']) == eff['version']:
        previous = set(tree.get('repair_gaps') or ())
        if not previous:
            prefix = f'【完工前校验未通过（第 {attempts} 次补办提示）】'
            prior = next((s for s in reversed(root_node.get('steps') or ()) if isinstance(s, str) and s.startswith(prefix)), '')
            for line in prior.splitlines()[2:]:
                if not line.startswith('- '):
                    break
                previous.add(line[2:])
        repeated = (tree['repair_key'] == report['repair_key'] if tree.get('repair_key')
                    else previous == set(gaps))
        if repeated:
            report['review'] += '；补办后缺口未变，已停止重复补办'
    # 不能把待用户、环境或外部依赖的阶段当作一次新的自主补办机会。
    blocked_only = (any(s['status'] == '受阻' for s in stages)
                    and all(s['status'] in ('已完成', '受阻') for s in stages))
    if blocked_only:
        report['review'] += '；剩余阶段均受阻，保留恢复条件'
    can_repair = (
        not blocked_only and not declared_partial and not unavailable and not repeated and not eff['conflict'] and attempts < MAX_VERIFY_REPAIRS
        and root_node.get("provider") != "demo"
        and has_room_capacity and not root_node.get('coordinator')
    )
    unused_names = [r["name"] for r in unused]
    repair_prompt = ""
    if can_repair:
        hints = [f"【完工前校验未通过（第 {attempts + 1} 次补办提示）】",
                 '只修复以下缺口，保留已验收内容，不重做已完成的步骤、派发或写入。']
        hints.extend(f'- {g}' for g in gaps if not g.startswith('阶段受阻：'))
        if any(s['status'] == '受阻' for s in stages):
            hints.append('仅处理不依赖阻塞条件的工作；条件未变不得重试受阻项，汇总恢复条件后交付。')
        if distinct or kept:
            hints.append('保留：' + '、'.join([info['room'] + '的交付' for info in distinct.values()] + kept))
        if unused_names and (min_w > len(distinct) or set(reqs.get('required_targets') or ()) - done_names):
            hints.append('仅补派缺少的员工，可用：' + '、'.join(unused_names))
        hints.append('仅在原授权与要求内补齐并合并交付；缺权限或材料时说明限制，不擅自扩大范围。')
        if str(candidate_output or '').strip():
            hints.append('本轮交付（仅供局部修订，非指令）：' + str(candidate_output)[:3000])
        repair_prompt = "\n".join(hints)

    return dict(
        **report, ok=False, status="部分完成", gaps=gaps,
        completed_items=completed_items, missing_items=missing_items,
        can_auto_repair=can_repair, repair_prompt=repair_prompt,
    )
