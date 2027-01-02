"""仅在受控任务中按次授权生图，附件按本节点收到的图片从 1 编号。"""
import base64
import time
import zlib
from urllib.parse import urlsplit

from ai_assist import ai_http
from ai_assist.ai_common import AIError
from ai_assist.ai_config import check_profile
from . import areas, board, chat_images, files_flow, tasks, toolsets, workspace
from .board import require


SIGNATURE = 'folder?,path,prompt,references,aspect_ratio?'


def profile(job, node, room):
    """只取明确指定的生图配置，不能回退到当前聊天模型。"""
    if (job.t.get('scheduled') or job.t.get('portal_hops') or job.t.get('batch_targets')
            or job.t['nodes'][0]['source'] != 'main' or node.get('kind') == 'notice'
            or node.get('provider') not in ('api', 'codex') or node.get('lightweight')
            or room.get('mode', 'controlled') != 'controlled' or room.get('portal')
            or room.get('deny_files') or room.get('level', 0) < 2 or not room.get('mounts')
            or len(toolsets.select(room, {'write_file': '', 'generate_image': SIGNATURE})) != 2):
        return None
    try:
        cid = job.desk.catalog.reload().task_assign.get('image')
        ref = 'oit:' + cid if cid else ''
        limit = areas.model_limit(job.graph, room)
        if not ref or limit is not None and ref not in limit:
            return None
        config = job.desk.catalog.resolve(ref)
        if config.get('kind') == 'cli' or config.get('protocol') in ('cli', 'anthropic'):
            return None
        check_profile(config)
        return config
    except (AIError, ValueError, OSError):
        return None


def references(job, node, indices):
    require(isinstance(indices, list) and all(type(i) is int for i in indices)
            and len(set(indices)) == len(indices), '参考图编号须为不重复的整数')
    if not indices:
        return []
    files = tasks.node_files(job.t, node, board.load(job.desk.folder))
    images = [f for f in files if f['type'] in chat_images.MIMES]
    tasks._check_reference_files(images)
    require(all(1 <= i <= len(images) for i in indices), '只能引用本次收到的图片，编号从 1 开始')
    return [(base64.b64decode(images[i-1]['data'], validate=True), f'参考图 {i}') for i in indices]


def _intact_png(data):
    """原样保留透明通道和像素，验证分块边界及校验和，不按文件头猜测成功。"""
    if not data.startswith(files_flow.PNG) or data[8:16] != b'\0\0\0\rIHDR':
        return False
    view = memoryview(data)
    pos, pixels = 8, False
    while pos + 12 <= len(data):
        size = int.from_bytes(view[pos:pos+4], 'big')
        tag = data[pos+4:pos+8]
        end = pos + size + 8
        if end + 4 > len(data) or zlib.crc32(view[pos+4:end]) != int.from_bytes(view[end:end+4], 'big'):
            return False
        pos = end + 4
        if tag == b'IDAT' and size:
            pixels = True
        if tag == b'IEND':
            return pixels and size == 0 and pos == len(data)
    return False


def png(data, mime):
    from course.image_pipeline import get_image_dimensions, transcode_image
    require(data and len(data) <= files_flow.MAX_IMAGE and ai_http.image_mime(data) == mime
            and mime in chat_images.MIMES, '生图返回格式无效或超过 8 MiB')
    w, h = get_image_dimensions(data)
    require(0 < w <= 8192 and 0 < h <= 8192 and w*h <= 16_777_216, '返回图片尺寸无效或过大')
    if mime != 'image/png':
        converted = transcode_image(data, out_fmt='png')
        require(converted, '无法将返回图片转为 PNG')
        data = converted[0]
    require(len(data) <= files_flow.MAX_IMAGE and _intact_png(data),
            '返回的 PNG 不完整或超过 8 MiB')
    return data, get_image_dimensions(data)


def generate(job, node, room, args):
    config = profile(job, node, room)
    require(config and 'generate_image' in node.get('tool_names', ()), '当前任务未授权生图或未配置生图模型')
    # 即便是 L5，生图也只允许新建在显式挂载内，不沿用跨目录文件权限。
    scope = dict(room, level=2)
    folder = args.get('folder', '')
    path = workspace.resolve(scope, args['path'], folder)
    workspace.require_writable(scope, path, image=True)
    require(not path.exists(), '生图只能新建 PNG，请换用未占用的路径')
    prompt = args['prompt'].strip()
    require(prompt and len(prompt) <= 4000, '请提供不超过 4000 字的生图描述')
    refs = references(job, node, args['references'])
    require(not refs or (config.get('supports_vision') is not False and ai_http.image_reference_capable(config)),
            '生图模型不支持参考图，不能改为纯文字代替')
    ratio = args.get('aspect_ratio', '1:1')
    host = urlsplit(config['base_url']).hostname
    labels = '、'.join(label for _, label in refs) or '不附图（纯文字）'
    detail = (f"{config['model']} · {host} · {ratio} · 1K\n发送：{labels}\n新建：{path}\n"
              f"可能单独计费，不计入对话预算。\n提示词：{prompt}")
    require(job.approve('发送至生图模型并新建图片？', detail), '用户拒绝生图')
    job.check()
    require(not path.exists() and workspace.resolve(scope, args['path'], folder) == path, '生图目标已改变')
    # 审批已持久化待核实标记。请求一旦发出，任何异常都不得按普通工具参数错误自动重试。
    try:
        data, mime = ai_http.generate_image(dict(config, _origin='orchestra'), prompt, reference_images=refs, aspect_ratio=ratio,
                                           strict_inline=True, timeout=max(1, min(300, job.deadline-time.monotonic())))
    except Exception:
        raise RuntimeError('生图请求未取得有效回执，可能已计费，请先核实，勿重复提交') from None
    job.check()
    try:
        data, (w, h) = png(data, mime)
        meta = dict(task_id=job.id, node_id=node['id'], room_id=node['target'])
        job.check()
        files_flow.change(job.db, meta, scope, folder, path, None, data, exclusive=True)
    except (ValueError, OSError) as exc:
        raise RuntimeError(f'生图已返回，未确认写入成功，请核对后处理，勿重复生图：{exc}') from exc
    sha = files_flow.version(data)
    node.setdefault('file_versions', {})[workspace.version_key(path)] = sha
    result = workspace.WriteResult(f"已生成 {args['path']} · PNG {w}×{h} · {len(data)} 字节 · 参考图 {len(refs)} 张", sha)
    result.references = len(refs)
    return result
