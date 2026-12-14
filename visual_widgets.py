"""沟通和课程共用的离线展示资源。"""
from pathlib import Path

_ROOT = Path(__file__).with_name("visuals")
GUIDE = (_ROOT / "guide.txt").read_text(encoding="utf-8").strip()
HEAD = ("<style>" + (_ROOT / "widgets.css").read_text(encoding="utf-8") + "</style>"
        "<script>" + (_ROOT / "widgets.js").read_text(encoding="utf-8") + "</script>")
