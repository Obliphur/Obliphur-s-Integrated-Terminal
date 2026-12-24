# -*- coding: utf-8 -*-
"""课程朗读偏好。单独保存，避免本地 WebView 随机端口改变后设置丢失。"""
import json
import os
from pathlib import Path
import threading

import config

_LOCK = threading.Lock()


def player_preferences(data_dir: str, changes: dict | None = None) -> dict:
    path = Path(data_dir or config.app_data_dir()) / 'english_player.json'
    with _LOCK:
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        if changes is None:
            return saved
        if changes.get('lang') in ('en-US', 'en-GB'):
            saved['lang'] = changes['lang']
        if changes.get('rate') in (0.6, 0.8, 1.0, 1.2, 1.5):
            saved['rate'] = changes['rate']
        if 'key' in changes:
            key = str(changes['key'])[:256]
            voices = saved.setdefault('voices', {})
            if changes.get('voice'):
                voices[key] = str(changes['voice'])[:512]
            else:
                voices.pop(key, None)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f'.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
        tmp.replace(path)
        return saved
