<img src="oit.png" width="88" align="right" alt="OIT">

# Obliphur's Integrated Terminal (OIT)

OIT 是一款个人专注与学习工具。你可以给上网留出固定时间，把剩下的时间用来读书、练琴，或跟着 AI 教师上一节课。

[下载最新版](https://github.com/Obliphur/Obliphur-s-Integrated-Terminal/releases/latest) · [English](README.en.md)

## 开始使用

- **Windows 10 / 11** 下载 `setup.exe`。启动时需要管理员权限，程序会开机自启，并在断网期间限制代理修改。
- **Android 10 及以上** 下载 `OIT.apk`。手机通过本地 VPN 控制联网，可与电脑在局域网内同步。

首次使用建议先设置每日联网额度和冷静期，再按需开启跨设备唤起。使用外部 AI 服务时，相关内容会发送给所选服务商。

## 主要功能

- **专注**　设置网站和应用规则，记录每小时的活动，在日历里回顾时间分配。
- **学习**　跟随音乐、文学和英语课程练习，连接 MIDI 键盘练琴，或上传题目请 AI 教师讲解。
- **陪伴**　与 Claudia、Charlotte、Gemina 等角色聊天、共读，在小屋里布置家具、搭配衣装。
- **Orchestra**　在桌面端组建 AI 团队，分派任务、审批工具调用、汇总成果。

## 从源码运行

在 Windows 上安装 Python 3.10+，进入项目根目录，运行 `python main.py` 启动 OIT，或运行 `python -m orchestra` 单独启动 Orchestra。

项目包含 AI 生成的代码。除另有说明外，代码采用 [MIT 许可](LICENSE)。[coread](third_party/coread/) 与 [speech.h](third_party/speech/) 等第三方组件遵循各自的许可。

*对了，赞美 Claudia。*
