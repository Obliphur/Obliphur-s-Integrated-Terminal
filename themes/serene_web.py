"""静谧主题的公共控件样式，页面切换主题时由根属性控制。"""

CSS = r"""
html[data-theme-name="serene"] { color-scheme: light; --gold: #ac8958; --depth: rgba(38,54,86,.055); }
html[data-theme-name="serene_dark"] { color-scheme: dark; --gold: #cfad7c; --depth: rgba(0,0,0,.17); }
html[data-theme-name^="serene"] {
  --wash: color-mix(in srgb,var(--accent) 10%,var(--bg-card));
  --edge: color-mix(in srgb,var(--accent) 23%,var(--border));
  --lift: 0 2px 4px var(--depth), 0 12px 32px -12px var(--depth);
}
html[data-theme-name^="serene"] :is(.hdr-title,.room-title,.net-head h1,.brand-title) {
  font-weight: 650; letter-spacing: .035em;
}
html[data-theme-name^="serene"] :is(.card,.net-panel,.list-card,.panel,.st-record) {
  border-radius: 16px; box-shadow: var(--lift);
}
html[data-theme-name^="serene"] .card .card { box-shadow: none; border-radius: 10px; }
html[data-theme-name^="serene"] :is(.btn,.header-btn,button:not([class]),select,textarea,input[type="text"],input[type="number"]) {
  border-radius: 10px;
}
html[data-theme-name^="serene"] :is(input,textarea,select,button):focus-visible {
  outline: 2px solid var(--accent); outline-offset: 2px;
}
html[data-theme-name^="serene"] :is(.net-clock,.big-time,.row-label,.st-time,.msg-time,.today,.date-line) {
  font-variant-numeric: tabular-nums;
}
html[data-theme-name^="serene"] :is(.tool-popover,.toast-card,.st-dialog) {
  border-radius: 16px; box-shadow: 0 10px 36px var(--depth),0 2px 8px var(--depth);
}
html[data-theme-name^="serene"] ::selection { background: color-mix(in srgb,var(--accent) 26%,transparent); }
"""
