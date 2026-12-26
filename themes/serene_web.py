"""静谧系列的公共设计规范与共享线性 SVG 图标库。

所有样式规则严格限定在 `html[data-theme-name^="serene"]` 下，
确保「都市之意」与其他既有主题的独立视觉风格不受干扰。
"""

# 统一 24×24 视口线性图标（stroke 1.75、圆角端点，桌面与安卓共享同一套路径）。
SVG_ICONS: dict[str, str] = {
    "timer": "M9 2H15 M12 2V5 M19 6L17.5 7.5 M20 13A8 8 0 1 1 4 13A8 8 0 1 1 20 13 M12 13L15 10",
    "net": "M2 9Q12 0 22 9 M5 12Q12 5.5 19 12 M8 15Q12 11 16 15 M12 18V19",
    "net_off": "M2 9Q6.5 4.8 11.2 4.5 M16.6 5.4Q19.5 6.8 22 9 M5 12Q7.5 9.8 10.4 9.1 M15.3 9.7Q17.3 10.5 19 12 M8.5 15Q12 12 15.5 15 M12 18V19 M4 4L20 20",
    "log": "M6 4H18Q20 4 20 6V19Q20 21 18 21H6Q4 21 4 19V6Q4 4 6 4 M8 2V6 M16 2V6 M8 11H16 M8 15H13",
    "calendar": "M4 6H20Q21 6 21 7V19Q21 20 20 20H4Q3 20 3 19V7Q3 6 4 6 M8 3V7 M16 3V7 M3 10H21 M8 14H8.01 M12 14H12.01 M16 14H16.01",
    "stats": "M4 3V20H21 M9 16V11 M14 16V5 M19 16V8",
    "course": "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20",
    "comm": "M7 18L3 21V7Q3 4 6 4H18Q21 4 21 7V15Q21 18 18 18H7 M8 9H16 M8 13H13",
    "settings": "M3 7H6 M10 7H21 M3 17H14 M18 17H21 M10 7A2 2 0 1 1 6 7A2 2 0 1 1 10 7 M18 17A2 2 0 1 1 14 17A2 2 0 1 1 18 17",
    "contract": "M5 3H15L19 7V21H5Z M14 3V8H19 M9 14L11 16L15 12",
    "prescript": "M6 3H19V17Q19 21 15 21H6Q3 21 3 17H14Q14 21 16 21 M6 17V3 M10 8H15 M10 12H14",
    "achievements": "M8 4H16V9A4 4 0 0 1 8 9Z M8 6H5A2 2 0 0 0 7 10 M16 6H19A2 2 0 0 1 17 10 M12 13V17 M8 20H16 M9.5 17H14.5",
    "reset": "M3 12A9 9 0 1 0 6 5.3L3 8 M3 3V8H8",
    "room": "M4 10.5L12 4L20 10.5V19A1 1 0 0 1 19 20H5A1 1 0 0 1 4 19Z M9.5 20V14H14.5V20",
    "joint": "M8.5 11A3 3 0 1 1 8.5 5A3 3 0 0 1 8.5 11 M16 11.5A2.5 2.5 0 1 1 16 6.5A2.5 2.5 0 0 1 16 11.5 M3 19C3 15.8 5.4 13.8 8.5 13.8C11.6 13.8 14 15.8 14 19 M14.2 14.5C16.8 14.2 20 15.6 20 19",
    "plus": "M12 5V19 M5 12H19",
    "more": "M5 12H5.01 M12 12H12.01 M19 12H19.01",
    "bell": "M6 10A6 6 0 0 1 18 10V15L20 17H4L6 15Z M10 20A2 2 0 0 0 14 20",
    "bell_off": "M9.5 4.6A6 6 0 0 1 18 10V14.5 M6 10V15L4 17H16.5 M10 20A2 2 0 0 0 14 20 M3 3L21 21",
    "image": "M4 6H20A1 1 0 0 1 21 7V18A1 1 0 0 1 20 19H4A1 1 0 0 1 3 18V7A1 1 0 0 1 4 6 M8.5 10.5A1.5 1.5 0 1 1 8.5 10.49 M5 17L10 12L14 16L16.5 13.5L19 17",
    "camera": "M4 8H7.5L9 5.5H15L16.5 8H20A1 1 0 0 1 21 9V18A1 1 0 0 1 20 19H4A1 1 0 0 1 3 18V9A1 1 0 0 1 4 8 M12 16A3.2 3.2 0 1 0 12 9.6A3.2 3.2 0 0 0 12 16",
    "book": "M5 4H18A2 2 0 0 1 20 6V20H6A2 2 0 0 1 4 18V6A2 2 0 0 1 6 4 M4 17A2 2 0 0 1 6 15H20",
    "music": "M9 17.5A2.5 2.5 0 1 1 9 12.5A2.5 2.5 0 0 1 9 17.5 M18 15.5A2.5 2.5 0 1 1 18 10.5A2.5 2.5 0 0 1 18 15.5 M11.5 15V5.5L20.5 3.5V13",
    "clock": "M12 20A8 8 0 1 1 12 4A8 8 0 0 1 12 20 M12 7.5V12L15 14",
    "share": "M12 4V14 M8 8L12 4L16 8 M5 14V19A1 1 0 0 0 6 20H18A1 1 0 0 0 19 19V14",
    "help": "M12 20A8 8 0 1 1 12 4A8 8 0 0 1 12 20 M9.6 9.6A2.5 2.5 0 0 1 14.3 10.6C14.3 12 12 12.4 12 14 M12 17H12.01",
    "trash": "M4 7H20 M9 7V4H15V7 M6 7L7 20H17L18 7 M10 11V16 M14 11V16",
    "shield": "M12 3L19 6V11.5C19 15.8 16 19.2 12 21C8 19.2 5 15.8 5 11.5V6Z M9.5 12L11.2 13.7L14.8 10",
    "wardrobe": "M5 3H19A1 1 0 0 1 20 4V20A1 1 0 0 1 19 21H5A1 1 0 0 1 4 20V4A1 1 0 0 1 5 3 M12 3V21 M9.5 11V13 M14.5 11V13",
    "gift": "M4 9H20V13H4Z M5.5 13V20H18.5V13 M12 9V20 M12 9C10 9 7.5 8 7.5 6C7.5 4.4 9.6 4.4 12 9 M12 9C14 9 16.5 8 16.5 6C16.5 4.4 14.4 4.4 12 9",
    "package": "M12 3L20 7.5V16.5L12 21L4 16.5V7.5Z M4 7.5L12 12L20 7.5 M12 12V21 M8 5.2L16 9.8",
    "search": "M11 18A7 7 0 1 1 11 4A7 7 0 0 1 11 18 M16.2 16.2L20 20",
    "text": "M4 6H20 M4 12H16 M4 18H12",
    "pin": "M9 4H15L14 10L17 13V15H7V13L10 10Z M12 15V21",
    "door": "M6 20V4H18V20 M4 20H20 M14 12H14.01",
    "chevron_left": "M15 6L9 12L15 18",
    "chevron_right": "M9 6L15 12L9 18",
    "check": "M5 12.5L9.5 17L19 7.5",
    "warn": "M12 4L21 19H3Z M12 10V14 M12 16.8H12.01",
    "info": "M12 20A8 8 0 1 1 12 4A8 8 0 0 1 12 20 M12 11V16 M12 8H12.01",
    "send": "M21 3L14 21L10.5 13.5L3 10Z M21 3L10.5 13.5",
    "pause": "M9 5V19 M15 5V19",
    "play": "M7 5L19 12L7 19Z",
    "stop": "M6 6H18V18H6Z",
    "moon": "M19 14.5A7.5 7.5 0 1 1 9.5 5A6 6 0 0 0 19 14.5Z",
}


def svg_icon(name: str, *, size: int = 18, stroke_width: float = 1.75, cls: str = "") -> str:
    """生成轻量内联 SVG 图标（不含任何外部请求或 Emoji）。"""
    path = SVG_ICONS.get(name) or ""
    if not path:
        return ""
    klass = f' class="oit-ico {cls}"' if cls else ' class="oit-ico"'
    return (
        f'<svg{klass} viewBox="0 0 24 24" width="{int(size)}" height="{int(size)}" '
        f'fill="none" stroke="currentColor" stroke-width="{stroke_width}" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'<path d="{path}"/></svg>'
    )


CSS = r"""
/* ── P0 · 静谧全局视觉令牌（四级圆角 / 4px 间距 / 四级字号 / 阴影 / 动效） ── */
html[data-theme-name="serene"] {
  color-scheme: light;
  --gold: #ac8958;
  --depth: rgba(31, 45, 72, .055);
  --depth-strong: rgba(24, 34, 56, .14);
  --scroll-thumb: rgba(98, 109, 128, .28);
  --scroll-thumb-hover: rgba(82, 109, 165, .48);
  --paper: #fcfcfd;
}
html[data-theme-name="serene_dark"] {
  color-scheme: dark;
  --gold: #cfad7c;
  --depth: rgba(0, 0, 0, .20);
  --depth-strong: rgba(0, 0, 0, .42);
  --scroll-thumb: rgba(155, 166, 184, .24);
  --scroll-thumb-hover: rgba(145, 172, 227, .46);
  --paper: #232831;
}
html[data-theme-name^="serene"] {
  /* 四级圆角 + 胶囊 */
  --r-xs: 6px;
  --r-sm: 10px;
  --r-md: 16px;
  --r-lg: 24px;
  --r-pill: 999px;
  /* 4px 基准间距 */
  --sp-1: 4px;
  --sp-2: 8px;
  --sp-3: 12px;
  --sp-4: 16px;
  --sp-5: 20px;
  --sp-6: 24px;
  --sp-8: 32px;
  /* 四级字号（标题 / 正文 / 辅助信息 / 核心数字） */
  --fs-title: 1.25rem;
  --fs-body: 0.9375rem;
  --fs-meta: 0.785rem;
  --fs-num: clamp(2.5rem, 6vw, 4.25rem);
  /* 表面与边框层级 */
  --wash: color-mix(in srgb, var(--accent) 9%, var(--bg-card));
  --wash-soft: color-mix(in srgb, var(--accent) 5%, var(--bg-card));
  --wash-strong: color-mix(in srgb, var(--accent) 14%, var(--bg-card));
  --hairline: color-mix(in srgb, var(--border) 72%, transparent);
  --edge: color-mix(in srgb, var(--accent) 22%, var(--border));
  /* 两级阴影：普通卡片极浅，浮层弹窗适当加深 */
  --lift: 0 1px 2px var(--depth), 0 8px 24px -14px var(--depth);
  --lift-float: 0 16px 40px -12px var(--depth-strong), 0 2px 10px var(--depth);
  /* 柔和焦点光圈 */
  --focus-ring: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent);
  /* 统一过渡节奏 */
  --dur-fast: 140ms;
  --dur-mid: 210ms;
  --ease-calm: cubic-bezier(.22, .61, .36, 1);
}

/* ── 标题与数字排版 ── */
html[data-theme-name^="serene"] :is(.hdr-title, .room-title, .net-head h1, .brand-title, .modal-title, .head) {
  font-weight: 650;
  letter-spacing: .02em;
  color: var(--text-strong, var(--text));
}
html[data-theme-name^="serene"] :is(.net-clock, .big-time, .row-label, .st-time, .msg-time, .today, .date-line, .rpt-metric-val, .tabular) {
  font-variant-numeric: tabular-nums;
}

/* ── 四级圆角、极浅阴影与减少嵌套重复边框 ── */
html[data-theme-name^="serene"] :is(.card, .net-panel, .list-card, .panel, .st-record, .rows, .st-panel) {
  border-radius: var(--r-md);
  border-color: var(--hairline);
  box-shadow: var(--lift);
}
html[data-theme-name^="serene"] :is(.card, .panel, .st-panel, .list-card, .net-panel) :is(.card, .panel, .st-record, .rows) {
  box-shadow: none;
  border-radius: var(--r-sm);
  border-color: var(--hairline);
}
html[data-theme-name^="serene"] :is(.btn, .header-btn, button:not([class]):not(.tile):not(.nav-btn):not(.combo):not(.hs), select, textarea, input[type="text"], input[type="password"], input[type="number"], input[type="search"]) {
  border-radius: var(--r-sm);
  transition: background var(--dur-fast) var(--ease-calm),
              border-color var(--dur-fast) var(--ease-calm),
              color var(--dur-fast) var(--ease-calm),
              box-shadow var(--dur-fast) var(--ease-calm),
              opacity var(--dur-fast) var(--ease-calm),
              transform var(--dur-fast) var(--ease-calm);
}
html[data-theme-name^="serene"] :is(.badge, .tag-chip, .chip, .pill, .im-badge, .check) {
  border-radius: var(--r-xs);
}
html[data-theme-name^="serene"] :is(.tool-popover, .toast-card, .st-dialog, .modal-box, .more-actions, .popover) {
  border-radius: var(--r-md);
  border-color: var(--edge);
  box-shadow: var(--lift-float);
}
html[data-theme-name^="serene"] :is(.btn, .header-btn, .modal-btn, button:not([class])):active:not(:disabled) {
  transform: translateY(0.5px);
}

/* ── 柔和焦点光圈（取代生硬实线框） ── */
html[data-theme-name^="serene"] :is(input, textarea, select):focus,
html[data-theme-name^="serene"] :is(input, textarea, select):focus-visible {
  outline: none;
  border-color: color-mix(in srgb, var(--accent) 68%, var(--border));
  box-shadow: var(--focus-ring);
}
html[data-theme-name^="serene"] :is(button, a, summary, [tabindex]):focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}

/* ── 默认弱化滚动条，悬停时显现 ── */
html[data-theme-name^="serene"] * {
  scrollbar-width: thin;
  scrollbar-color: transparent transparent;
}
html[data-theme-name^="serene"] *:hover {
  scrollbar-color: var(--scroll-thumb) transparent;
}
html[data-theme-name^="serene"] ::-webkit-scrollbar {
  width: 7px;
  height: 7px;
}
html[data-theme-name^="serene"] ::-webkit-scrollbar-track {
  background: transparent;
}
html[data-theme-name^="serene"] ::-webkit-scrollbar-thumb {
  background: transparent;
  border-radius: var(--r-pill);
  border: 2px solid transparent;
  background-clip: content-box;
  transition: background var(--dur-mid) var(--ease-calm);
}
html[data-theme-name^="serene"] :hover::-webkit-scrollbar-thumb {
  background: var(--scroll-thumb);
  background-clip: content-box;
}
html[data-theme-name^="serene"] ::-webkit-scrollbar-thumb:hover {
  background: var(--scroll-thumb-hover);
  background-clip: content-box;
}
html[data-theme-name^="serene"] ::selection {
  background: color-mix(in srgb, var(--accent) 22%, transparent);
}

/* ── 通用线性图标、空状态与骨架屏 ── */
.oit-ico {
  display: inline-block;
  flex: none;
  vertical-align: -0.18em;
  stroke-linecap: round;
  stroke-linejoin: round;
}
html[data-theme-name^="serene"] .oit-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--sp-3);
  padding: var(--sp-8) var(--sp-4);
  color: var(--text-dim);
  font-size: var(--fs-meta);
  text-align: center;
}
html[data-theme-name^="serene"] .oit-empty svg {
  width: 48px;
  height: 48px;
  color: color-mix(in srgb, var(--accent) 42%, var(--text-dim));
  opacity: .72;
}
@keyframes oitShimmer {
  0% { background-position: 100% 50%; }
  100% { background-position: 0% 50%; }
}
html[data-theme-name^="serene"] .oit-skel {
  border-radius: var(--r-xs);
  background: linear-gradient(90deg,
    color-mix(in srgb, var(--border) 55%, transparent) 25%,
    color-mix(in srgb, var(--bg-card) 85%, var(--accent) 6%) 50%,
    color-mix(in srgb, var(--border) 55%, transparent) 75%);
  background-size: 300% 100%;
  animation: oitShimmer 1.4s ease-in-out infinite;
}
@media (prefers-reduced-motion: reduce) {
  html[data-theme-name^="serene"] *,
  html[data-theme-name^="serene"] *::before,
  html[data-theme-name^="serene"] *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
"""
