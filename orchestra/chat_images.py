"""会话图片独立落盘，历史和模型上下文只保留引用。"""
import base64
import re
import shutil
from pathlib import Path

MIMES = ('image/png', 'image/jpeg', 'image/webp')


def directory(folder, key):
    if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{24}', key):
        raise ValueError('无效的会话')
    return Path(folder) / 'chat_images' / key


def thumbnail(data, mime):
    from course.image_pipeline import make_thumbnail, get_image_dimensions
    width, height = get_image_dimensions(data)
    if width and height and width * height <= 32000000:
        small, kind = make_thumbnail(data, max_side=320, quality=80)
        if kind in MIMES and len(small) < len(data):
            return small, kind
    return data, mime


def persist(folder, key, row, files):
    for index, file in enumerate(files):
        if file['type'] not in MIMES:
            continue
        data = base64.b64decode(file['data'], validate=True)
        item = dict(name=file['name'][:180], type=file['type'])
        row.setdefault('pictures', []).append(item)
        try:
            path = directory(folder, key)
            path.mkdir(parents=True, exist_ok=True)
            name = f"{row['task_id']}-{row['node_id']}-{index}"
            if not re.fullmatch('[a-f0-9]{24}-[a-f0-9]{24}-[0-9]{1,2}', name):
                continue
            (path / name).write_bytes(data)
            item.update(chat=key, image=name)
            thumb, mime = thumbnail(data, item['type'])
            if thumb is not data:
                (path / (name + '.thumb')).write_bytes(thumb)
                item['thumbnail'] = mime
        except (OSError, ValueError, TypeError):
            # 预览失败不能让已执行的模型请求重新派发。
            continue


def read(desk, req):
    key, name = req['chat'], req['image']
    path = directory(desk.folder, key)
    if isinstance(name, str) and re.fullmatch('[a-f0-9]{24}-[a-f0-9]{24}-[0-9]{1,2}', name):
        for row in reversed(desk.load(key)['history']):
            for item in row.get('pictures', ()):
                if item.get('image') == name:
                    small = req.get('small') and item.get('thumbnail')
                    data = (path / (name + '.thumb' if small else name)).read_bytes()
                    return dict(type=small or item['type'], data=base64.b64encode(data).decode('ascii'))
    raise ValueError('图片已失效')


def clear(folder, key):
    shutil.rmtree(directory(folder, key), ignore_errors=True)


def duplicate(folder, old, new, chat):
    source = directory(folder, old)
    if source.is_dir():
        shutil.copytree(source, directory(folder, new), dirs_exist_ok=True)
    for row in chat['history']:
        for item in row.get('pictures', ()):
            item['chat'] = new
