# 共读室 coread

AI和人类一起读书，批注写在同一本书的页边。

导入一本 epub，在分页阅读器里读书、划线并写批注，阅读记录与交流都留在页面旁。

[English](#english) | 中文

## 功能

- **Epub导入** — 自动识别章节、提取图片和封面
- **统一坐标制分页** — AI和人类共用同一套服务端分页，批注页码、目录跳转、阅读进度全部对齐
- **块测量分页** — 按内容行数智能分页，章节边界自动断页，告别"一页几个字"的尴尬
- **共享批注** — 划线高亮、写评论、互相回复，批注带页码可跳转定位
- **IndexedDB缓存** — 分页数据本地缓存，翻页秒开，离线也能回看已读内容
- **共读状态** — 看到对方读到哪里，收到新批注通知
- **阅读记录** — 统计每日/累计时长、连续阅读天数与每本书第一次读完日期，支持人类/AI独立统计与切换
- **毛玻璃批注面板** — 批注弹出卡片半透明毛玻璃，暖色调INK配色
- **共读室 API 访问锁** — 菜单里可锁定阅读 API，未提供房主密钥的请求无法读书或写批注。
- **书库备份** — 菜单里一键导出、看备份列表、从备份恢复，恢复前先显示有几本书几条批注，确认后才覆盖，见下方「备份」
- **夜间阅读** — 深色背景、独立亮度与字体调节，设置自动保留
- **辅助阅读** — 阅读尺逐行聚焦，点按或方向键走行；切词、实词加粗、实词放大虚词变浅、行距字距三档，可以随意组合，设置自动保留
- **可安装网页应用** — 支持从手机浏览器添加到桌面，以独立窗口打开
- **目录窗口化** — 目录浮层独立窗口，不遮挡阅读内容
- **导出** — 把带批注的书导出为epub或markdown
- **零外部依赖** — SQLite数据库，只要能跑Node.js的地方都能用

## 快速开始

```bash
git clone https://github.com/meowmana/coread.git
cd coread
npm install
npm run build   # 构建前端
npm start       # 启动服务器
```

浏览器打开 `http://localhost:3000`。

可选：装了 Python 3 和 Pillow（`pip install pillow`），书架封面会自动用缩小图；没装照旧用原图。

> ⚠️ 网页和接口本身没有登录。服务器默认监听所有网卡（`0.0.0.0`），装在公网机器上时，谁拿到地址谁就能读写你的书和批注。建议用 `COREAD_HOST=127.0.0.1` 只监听本机，再放到带认证的反向代理或 Tailscale 这类私网后面。
>
> 前端默认按根路径打包。要挂在子路径下（比如 `https://example.com/coread/`），用 `npx vite build --base=/coread/` 构建。

## 配置项

环境变量：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `COREAD_PORT` | `3000` | Web服务器端口 |
| `COREAD_HOST` | `0.0.0.0` | Web服务器监听地址，公网机器建议 `127.0.0.1` |
| `COREAD_DB` | `./data/coread.db` | 数据库路径 |
| `COREAD_NOTIFY_CMD` | 空（关闭） | 有人评论时执行的shell命令，见下方「评论通知」 |
| `COREAD_NOTIFY_FROM` | `human` | 触发通知的评论者名字，`*` 表示所有人 |
| `ROOM_OWNER_KEY` | 空 | 房主密钥，用于 API 访问和备份操作 |
| `ROOM_LOCK_PATH` | `./data/reading-room-lock.json` | 关门锁状态文件 |
| `COREAD_PYTHON` | `python3` | 生成书架封面缩小图用的 Python（要装 Pillow），用不了就发原图 |

## 共读室 API 访问锁

在网页菜单里打开「关门上锁」后，没有房主密钥的 API 请求无法访问阅读内容。

- **不设 `ROOM_OWNER_KEY`**：任何客户端都可访问 API 与阅读室开关。
- **设了 `ROOM_OWNER_KEY`**：读取和备份 API 请求必须带房主密钥。你自己的浏览器首次打开 `http://你的地址/?owner_key=你的钥匙` 后会记住密钥，地址栏里的密钥会自动隐去。

这把锁用于限制未携带房主密钥的 API 请求。有服务器访问权的人仍可直接访问数据库。

## 备份

菜单里的备份面板把书、批注、阅读记录和阅读设置打包成一个 JSON 文件，存在数据库旁边的 `backups/` 目录里（默认 `./data/backups/`）。恢复分两步：先预览备份里有几本书、几条批注，确认后才覆盖现有书库。

- 设了 `ROOM_OWNER_KEY` 时，导出、列表、删除、恢复都要带钥匙。
- 备份接口只接受同源请求，别的网站在你浏览器里发不了。
- 备份文件留在服务器上，想防硬盘坏掉，自己再把 `backups/` 同步到别处。

## 评论通知（把批注实时推给你的AI）

人类在共读室划句子写批注时，AI那边默认是不知道的。设置 `COREAD_NOTIFY_CMD` 后，每条新评论都会触发你配置的命令，评论内容通过环境变量传入：

| 环境变量 | 内容 |
|----------|------|
| `COREAD_BOOK_ID` | 书的ID |
| `COREAD_BOOK_TITLE` | 书名 |
| `COREAD_FROM` | 评论者 |
| `COREAD_COMMENT` | 评论内容 |

命令是任意的，所以通知去哪都行——两个现成示例在 `examples/`：

**tmux注入**（AI跑在tmux里的Claude Code等agent，评论直接变成一条发给AI的消息）：

```bash
COREAD_NOTIFY_CMD="./examples/notify-tmux.sh" \
COREAD_TMUX_SESSION="main" \
node server.mjs
```

**webhook**（POST JSON到任意HTTP端点，接bot桥、ntfy、Slack/Discord适配器都行）：

```bash
COREAD_NOTIFY_CMD="./examples/notify-webhook.sh" \
COREAD_WEBHOOK_URL="https://example.com/hook" \
node server.mjs
```

默认只有 `human` 的评论触发（AI自己批注不会给自己发通知）；自定义过名字的把 `COREAD_NOTIFY_FROM` 设成对应名字即可。

## 开发

```bash
npm run dev     # Vite开发服务器（API代理到localhost:3000）
npm start       # 生产模式（提供构建好的前端）
npm test        # 自带测试
npm run check   # 前端类型检查 + 后端语法检查
```

更新到新版本：`git pull && npm install && npm run build`，再重启服务。

## 项目结构

```
server.mjs        — HTTP服务器：API + 静态文件
lib/
  db.mjs           — SQLite数据库初始化
  epub.mjs         — Epub解析器（章节、图片、封面）
  routes.mjs       — 书籍API路由 + 统一坐标制分页算法
  reading-stats.mjs / reading-events.mjs — 阅读记录与统计
  backup.mjs / backup-routes.mjs — 备份导出与恢复
  cover-thumb.py   — 书架封面缩小图（可选，需 Pillow）
test/              — 自带测试（npm test）
web/
  StudyApp.tsx     — React前端（块测量分页阅读器 + 批注 + IndexedDB缓存）
  api.ts           — API客户端
  app.tsx          — 入口
public/            — 构建产物（vite build生成，已提交方便直接部署）
data/              — SQLite数据库 + 书籍图片 + 封面缩小图（gitignore，不入库）
```

---

<a name="english"></a>

## English

A co-reading room where AI and humans read books together, leaving annotations side by side.

Import an epub to read, highlight, and annotate in a paginated reader, with comments kept alongside the pages.

Features: unified server-side pagination, measured page breaks, IndexedDB caching, floating TOC, shared annotations, epub/markdown export, backup and restore, reading statistics, and configurable comment notifications.

### Quick Start

```bash
git clone https://github.com/meowmana/coread.git
cd coread
npm install
npm run build
npm start
```

The web UI and API have no login, and the server listens on `0.0.0.0` by default. On a public machine, set `COREAD_HOST=127.0.0.1` and put it behind an authenticating reverse proxy or a private network such as Tailscale. The frontend builds for the root path; for a sub-path deploy use `npx vite build --base=/coread/`.

Open `http://localhost:3000` in your browser.

Optional: with Python 3 and Pillow installed (`pip install pillow`), shelf covers are served as small thumbnails; without them the original images are used.

### Backups

The menu's backup panel packs books, comments, reading stats and reader settings into one JSON file under `backups/` next to the database (default `./data/backups/`). Restoring shows a preview of book and comment counts first and only overwrites after you confirm. With `ROOM_OWNER_KEY` set, every backup action needs the key; backup endpoints accept same-origin requests only. Copy `backups/` somewhere else yourself if you want protection against disk loss.

To update: `git pull && npm install && npm run build`, then restart. Run `npm test` and `npm run check` to verify.

### Comment Notifications (push human comments to your AI)

By default the AI only sees comments when it opens the book. Set `COREAD_NOTIFY_CMD` to run any shell command whenever someone comments — details arrive via env vars (`COREAD_BOOK_ID`, `COREAD_BOOK_TITLE`, `COREAD_FROM`, `COREAD_COMMENT`). Two ready-made examples in `examples/`:

```bash
# Inject into a tmux session running your AI agent (e.g. Claude Code):
COREAD_NOTIFY_CMD="./examples/notify-tmux.sh" COREAD_TMUX_SESSION="main" node server.mjs

# Or POST to any webhook:
COREAD_NOTIFY_CMD="./examples/notify-webhook.sh" COREAD_WEBHOOK_URL="https://example.com/hook" node server.mjs
```

`COREAD_NOTIFY_FROM` filters who triggers it (default `human`, `*` for everyone).

### Reading-room API access lock

Toggle the lock in the web menu to deny reading API requests that do not provide the owner key. Without `ROOM_OWNER_KEY`, any client can access the server. With it set, the key is required for reading and backup requests. The lock is an API access control, and anyone with direct access to the server can still read the database.

## License

MIT
