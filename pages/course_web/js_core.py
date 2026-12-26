# -*- coding: utf-8 -*-
"""长期课程前端核心状态、转义与 LaTeX/Markdown 渲染器。"""

JS_CORE = r"""<script>
const TOKEN = __TOKEN__;
let state = null;
let currentTab = 'today';
let currentView = 'course'; // 'course' | 'report' | 'style' | 'models' | 'modules'
let reportState = {
  tab: 'overview', // 'overview' | 'profile' | 'commentary' | 'history'
  courseId: 'all',
  preset: '7d', // 'session' | 'today' | '7d' | '30d' | 'custom'
  startDay: '',
  endDay: '',
  sessionId: '',
  chapterId: '',
  showBaseline: true,
  showTarget: true,
  histCourseId: 'all',
  histReportType: '',
  histStartDay: '',
  histEndDay: '',
  compareIds: [],
  commentaryType: 'weekly',
  focusQuestion: '',
  busy: false,
  error: '',
  notice: '',
  overviewData: null,
  profileData: null,
  historyList: [],
  compareResult: null,
  activeReport: null,
  drilldown: null,
  selectedDimId: '',
  diagnosisModal: null,
  applyRecModal: null,
};
let teacherBusy = false;
let teacherError = '';
let teacherStatus = '';
let modelEditor = null; // null | 'new' | profileObj
let modelDiscovered = [];
let modelMsg = '';
let modelErr = '';
let styleMsg = '';
let teacherSearchQuery = '';
let teacherSearchHits = null;
let teacherPendingImages = []; // [{ref, thumbUrl, origUrl, dataUrl, name}]
let teacherUploading = false;
let teacherScrollUnread = false;
let oepStatusMsg = '';
const teacherJobCallbacks = new Map();
let outlineStage = null;
let workspace = null; // null | {mode:'theory'|'performance', ...}
let activeMidiKeys = new Set();
let flashKeys = new Map(); // midi -> 'ok'|'err'
let audioCtx = null;
let pianoOutput = null;
const pianoSampleCache = new Map();    // midi -> AudioBuffer
const pianoSampleLoading = new Map();  // midi -> Promise<AudioBuffer|null>
const activeVoices = new Map();        // midi -> {stop: fn}
let pianoMuted = false;

const $ = (id) => document.getElementById(id);
function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
let teacherAttachedContext = ''; // 隐式随提问传给教师的当前题面/知识点背景，不自动填充输入框
let teacherAttachedExerciseId = '';
let teacherAttachedModuleId = '';
let teacherAttachedQuestionRefs = [];
let teacherAttachedCourse = '';
let pausedWorkspace = null; // 切去问教师时暂存当前练习/草稿，不丢进度
let immersiveMode = null; // null | { kind: 'teach'|'practice', subject: 'oep'|'physics', moduleId, title, refText, messages: [], busy: false, error: '' }

const _TEX_SYM = {
  alpha:'α', beta:'β', gamma:'γ', delta:'δ', epsilon:'ϵ', varepsilon:'ε', zeta:'ζ', eta:'η',
  theta:'θ', vartheta:'ϑ', iota:'ι', kappa:'κ', lambda:'λ', mu:'μ', nu:'ν', xi:'ξ',
  pi:'π', varpi:'ϖ', rho:'ρ', varrho:'ϱ', sigma:'σ', varsigma:'ς', tau:'τ', upsilon:'υ',
  phi:'φ', varphi:'ϕ', chi:'χ', psi:'ψ', omega:'ω',
  Gamma:'Γ', Delta:'Δ', Theta:'Θ', Lambda:'Λ', Xi:'Ξ', Pi:'Π', Sigma:'Σ', Upsilon:'Υ', Phi:'Φ', Psi:'Ψ', Omega:'Ω',
  le:' ≤ ', leq:' ≤ ', leqslant:' ≤ ', ge:' ≥ ', geq:' ≥ ', geqslant:' ≥ ',
  neq:' ≠ ', ne:' ≠ ', approx:' ≈ ', equiv:' ≡ ', sim:' ∼ ', simeq:' ≃ ', cong:' ≅ ',
  propto:' ∝ ', ll:' ≪ ', gg:' ≫ ', doteq:' ≐ ', asymp:' ≍ ',
  prec:' ≺ ', succ:' ≻ ', preceq:' ⪯ ', succeq:' ⪰ ', models:' ⊨ ', vdash:' ⊢ ', dashv:' ⊣ ',
  perp:' ⊥ ', parallel:' ∥ ', nparallel:' ∦ ', mid:' | ', nmid:' ∤ ',
  in:' ∈ ', notin:' ∉ ', ni:' ∋ ', subset:' ⊂ ', supset:' ⊃ ', subseteq:' ⊆ ', supseteq:' ⊇ ',
  subsetneq:' ⊊ ', supsetneq:' ⊋ ', nsubseteq:' ⊈ ', cup:' ∪ ', cap:' ∩ ', bigcup:'⋃', bigcap:'⋂',
  setminus:' ∖ ', emptyset:'∅', varnothing:'∅',
  forall:'∀', exists:'∃', nexists:'∄', neg:'¬', lnot:'¬', land:' ∧ ', wedge:' ∧ ', lor:' ∨ ', vee:' ∨ ',
  implies:' ⇒ ', iff:' ⇔ ', because:'∵', therefore:'∴', top:'⊤', bot:'⊥',
  times:' × ', div:' ÷ ', cdot:'·', cdots:'⋯', ldots:'…', vdots:'⋮', ddots:'⋱', dots:'…',
  pm:'±', mp:'∓', ast:'*', star:'⋆', circ:'°', bullet:'•',
  oplus:'⊕', otimes:'⊗', odot:'⊙', ominus:'⊖', oslash:'⊘', dagger:'†', ddagger:'‡',
  triangle:'△', bigtriangleup:'△', triangledown:'▽', angle:'∠', measuredangle:'∡', degree:'°',
  infty:'∞', partial:'∂', nabla:'∇', aleph:'ℵ', hbar:'ℏ', ell:'ℓ', wp:'℘', Re:'ℜ', Im:'ℑ',
  prime:'′', backprime:'‵', surd:'√',
  sum:'∑', prod:'∏', coprod:'∐', int:'∫', iint:'∬', iiint:'∭', oint:'∮',
  bigoplus:'⨁', bigotimes:'⨂', bigsqcup:'⨆', bigvee:'⋁', bigwedge:'⋀',
  to:' → ', rightarrow:' → ', gets:' ← ', leftarrow:' ← ', leftrightarrow:' ↔ ',
  Rightarrow:' ⇒ ', Leftarrow:' ⇐ ', Leftrightarrow:' ⇔ ',
  mapsto:' ↦ ', longmapsto:' ⟼ ', longrightarrow:' ⟶ ', longleftarrow:' ⟵ ', longleftrightarrow:' ⟷ ',
  Longrightarrow:' ⟹ ', Longleftarrow:' ⟸ ', Longleftrightarrow:' ⟺ ',
  uparrow:'↑', downarrow:'↓', updownarrow:'↕', Uparrow:'⇑', Downarrow:'⇓',
  nearrow:'↗', searrow:'↘', swarrow:'↙', nwarrow:'↖',
  rightleftharpoons:' ⇌ ', leftrightharpoons:' ⇌ ',
  hookrightarrow:' ↪ ', hookleftarrow:' ↩ ', rightharpoonup:' ⇀ ', rightharpoondown:' ⇁ ',
  langle:'⟨', rangle:'⟩', lfloor:'⌊', rfloor:'⌋', lceil:'⌈', rceil:'⌉',
  lvert:'|', rvert:'|', lVert:'‖', rVert:'‖', Vert:'‖', backslash:'\\',
  quad:'\u2003', qquad:'\u2003\u2003', enspace:'\u2002', thinspace:'\u2009',
};
const _TEX_OPS = new Set([
  'sin','cos','tan','cot','sec','csc','arcsin','arccos','arctan',
  'sinh','cosh','tanh','coth','ln','lg','log','exp','lim','limsup','liminf',
  'max','min','sup','inf','arg','det','dim','gcd','hom','ker','Pr','deg','mod','bmod','pmod'
]);
const _TEX_BB = { R:'ℝ', Z:'ℤ', N:'ℕ', Q:'ℚ', C:'ℂ', P:'ℙ', E:'𝔼', F:'𝔽', H:'ℍ' };
const _TEX_NOOP = new Set([
  'displaystyle','textstyle','scriptstyle','scriptscriptstyle',
  'limits','nolimits','notag','nonumber','allowbreak'
]);
const _TEX_SIZE = new Set([
  'left','right','middle','big','Big','bigg','Bigg',
  'bigl','bigr','bigm','Bigl','Bigr','Bigm','biggl','biggr','biggm','Biggl','Biggr','Biggm'
]);

function _prettyTex(tex) {
  const src = String(tex || '').trim();
  if (!src) return '';

  const skipWs = (p) => { while (p < src.length && /\s/.test(src[p])) p++; return p; };

  const readGroup = (p) => {
    p = skipWs(src[p] === '{' ? p : p);
    if (src[p] !== '{') return null;
    let depth = 1, i = p + 1;
    while (i < src.length && depth > 0) {
      if (src[i] === '\\' && i + 1 < src.length) { i += 2; continue; }
      if (src[i] === '{') depth++;
      else if (src[i] === '}') depth--;
      i++;
    }
    return { raw: src.slice(p + 1, depth === 0 ? i - 1 : i), pos: i };
  };

  const readBracket = (p) => {
    p = skipWs(p);
    if (src[p] !== '[') return null;
    let depth = 0, i = p + 1;
    while (i < src.length) {
      if (src[i] === '\\' && i + 1 < src.length) { i += 2; continue; }
      if (src[i] === '{') depth++;
      else if (src[i] === '}' && depth > 0) depth--;
      else if (src[i] === ']' && depth === 0) return { raw: src.slice(p + 1, i), pos: i + 1 };
      i++;
    }
    return null;
  };

  const readArg = (p) => {
    p = skipWs(p);
    if (p >= src.length) return { raw: '', pos: p };
    if (src[p] === '{') return readGroup(p);
    if (src[p] === '\\') {
      let j = p + 1;
      if (j < src.length && /[A-Za-z]/.test(src[j])) {
        while (j < src.length && /[A-Za-z]/.test(src[j])) j++;
        return { raw: src.slice(p, j), pos: j };
      }
      return { raw: src.slice(p, Math.min(p + 2, src.length)), pos: Math.min(p + 2, src.length) };
    }
    return { raw: src[p], pos: p + 1 };
  };

  const renderCe = (raw) => {
    let s = String(raw || '').trim();
    const parts = [];
    let i = 0;
    const readOptCond = () => {
      if (s[i] !== '[') return '';
      let k = i + 1, d = 1;
      while (k < s.length && d > 0) { if (s[k] === '[') d++; else if (s[k] === ']') d--; k++; }
      const cond = s.slice(i + 1, d === 0 ? k - 1 : k).trim();
      i = k;
      return cond;
    };
    while (i < s.length) {
      const arrowHit = s.slice(i, i + 3) === '<=>' ? ['⇌', 3]
        : s.slice(i, i + 2) === '->' ? ['→', 2]
        : s.slice(i, i + 2) === '<-' ? ['←', 2] : null;
      if (arrowHit) {
        i += arrowHit[1];
        const above = readOptCond();
        const below = readOptCond();
        if (above || below) {
          parts.push(' <span class="math-over"><span>' + esc(above) + '</span><span>' + arrowHit[0] + '</span>' +
            (below ? '<span style="font-size:.78em">' + esc(below) + '</span>' : '') + '</span> ');
        } else {
          parts.push(' ' + arrowHit[0] + ' ');
        }
        continue;
      }
      if (s[i] === '^') {
        i++;
        let sup = '';
        if (s[i] === '{') {
          let d = 1, k = i + 1;
          while (k < s.length && d > 0) { if (s[k] === '{') d++; else if (s[k] === '}') d--; k++; }
          sup = s.slice(i + 1, d === 0 ? k - 1 : k);
          i = k;
        } else {
          while (i < s.length && /[0-9+\-]/.test(s[i])) { sup += s[i]; i++; }
        }
        parts.push('<sup>' + esc(sup) + '</sup>');
        continue;
      }
      if (/[A-Za-z)\]]/.test(s[i])) {
        let ch = esc(s[i]); i++;
        let digits = '';
        while (i < s.length && /[0-9]/.test(s[i])) { digits += s[i]; i++; }
        let charge = '';
        if ((s[i] === '+' || s[i] === '-') && (i + 1 >= s.length || /[\s,;.)}\]]/.test(s[i + 1]))) {
          charge = s[i]; i++;
        }
        parts.push(ch + (digits ? '<sub>' + esc(digits) + '</sub>' : '') + (charge ? '<sup>' + esc(charge) + '</sup>' : ''));
        continue;
      }
      if (s[i] === '{' || s[i] === '}') { i++; continue; }
      parts.push(esc(s[i]));
      i++;
    }
    return '<span class="math-rm">' + parts.join('') + '</span>';
  };

  const splitTopLevel = (body, delim) => {
    const out = [];
    let cur = '', depth = 0, envDepth = 0, i = 0;
    while (i < body.length) {
      if (body[i] === '\\') {
        if (body.startsWith('\\begin{', i)) { envDepth++; cur += '\\begin{'; i += 7; continue; }
        if (body.startsWith('\\end{', i)) { if (envDepth > 0) envDepth--; cur += '\\end{'; i += 5; continue; }
        if (delim === '\\\\' && depth === 0 && envDepth === 0 && body[i + 1] === '\\') {
          out.push(cur); cur = ''; i += 2;
          // 跳过可选行距 [..]
          const m = body.slice(i).match(/^\s*\[[^\]]*\]/);
          if (m) i += m[0].length;
          continue;
        }
        cur += body.slice(i, i + 2);
        i += 2;
        continue;
      }
      if (body[i] === '{') depth++;
      else if (body[i] === '}' && depth > 0) depth--;
      if (delim === '&' && depth === 0 && envDepth === 0 && body[i] === '&') {
        out.push(cur); cur = ''; i++; continue;
      }
      cur += body[i];
      i++;
    }
    out.push(cur);
    return out;
  };

  const renderEnv = (env, body) => {
    let b = body;
    if (env === 'array') {
      const m = b.match(/^\s*\{[^{}]*\}/);
      if (m) b = b.slice(m[0].length);
    }
    const rawRows = splitTopLevel(b, '\\\\').map(r => r.replace(/\\hline\b|\\cline\{[^{}]*\}/g, '').trim());
    // 去掉末尾空行
    while (rawRows.length > 1 && !rawRows[rawRows.length - 1]) rawRows.pop();
    const rowsHtml = rawRows.map(row => {
      const cells = splitTopLevel(row, '&').map(c => '<td class="math-cell">' + _prettyTex(c) + '</td>');
      return '<tr>' + cells.join('') + '</tr>';
    }).join('');
    if (env === 'cases' || env === 'dcases') {
      return '<span class="math-cases"><span class="math-brace">{</span><table class="math-table">' + rowsHtml + '</table></span>';
    }
    if (env === 'rcases') {
      return '<span class="math-cases"><table class="math-table">' + rowsHtml + '</table><span class="math-brace">}</span></span>';
    }
    const matDelim = { pmatrix:['(',')'], bmatrix:['[',']'], Bmatrix:['{','}'], vmatrix:['|','|'], Vmatrix:['‖','‖'] };
    if (matDelim[env]) {
      const [l, r] = matDelim[env];
      return '<span class="math-matrix"><span class="math-delim">' + l + '</span><table class="math-table">' + rowsHtml + '</table><span class="math-delim">' + r + '</span></span>';
    }
    if (env === 'matrix' || env === 'smallmatrix' || env === 'array') {
      return '<span class="math-matrix"><table class="math-table">' + rowsHtml + '</table></span>';
    }
    if (env === 'gathered' || env === 'gather' || env === 'gather*' || env === 'multline' || env === 'multline*') {
      return '<table class="math-gathered">' + rowsHtml + '</table>';
    }
    return '<table class="math-aligned">' + rowsHtml + '</table>';
  };

  const parseSeq = (p, stopOnBrace) => {
    let chunks = [];
    let infix = null; // { kind: 'over'|'choose', left: ... }
    while (p < src.length) {
      if (stopOnBrace && src[p] === '}') { p++; break; }
      if (/\s/.test(src[p])) {
        p = skipWs(p);
        if (chunks.length && !chunks[chunks.length - 1].endsWith(' ')) chunks.push(' ');
        continue;
      }
      let atom = '';
      if (src[p] === '{') {
        const g = readGroup(p);
        p = g.pos;
        atom = _prettyTex(g.raw);
      } else if (src[p] === '\\') {
        let j = p + 1;
        if (j >= src.length) { p++; continue; }
        if (src[j] === '\\') { atom = '<br/>'; p = j + 1; }
        else if (!/[A-Za-z]/.test(src[j])) {
          const ch = src[j];
          p = j + 1;
          if (ch === ',' || ch === ';' || ch === ':' || ch === ' ') atom = ' ';
          else if (ch === '!') atom = '';
          else if (ch === '|') atom = '‖';
          else atom = esc(ch);
        } else {
          while (j < src.length && /[A-Za-z*]/.test(src[j])) j++;
          const cmd = src.slice(p + 1, j);
          p = j;
          if (cmd === 'over' || cmd === 'choose') {
            infix = { kind: cmd, left: chunks.join('') };
            chunks = [];
            continue;
          }
          if (_TEX_NOOP.has(cmd)) continue;
          if (cmd === 'tag' || cmd === 'label' || cmd === 'hspace' || cmd === 'vspace' || cmd === 'kern' || cmd === 'mkern') {
            if (src[skipWs(p)] === '{') p = readGroup(skipWs(p)).pos;
            continue;
          }
          if (_TEX_SIZE.has(cmd)) {
            const q = skipWs(p);
            if (src[q] === '.') p = q + 1;
            continue;
          }
          if (cmd === 'begin') {
            const eg = readGroup(skipWs(p));
            if (eg) {
              p = eg.pos;
              const env = eg.raw.trim();
              let depth = 1, k = p;
              while (k < src.length && depth > 0) {
                if (src.startsWith('\\begin{', k)) { depth++; k += 7; continue; }
                if (src.startsWith('\\end{', k)) {
                  const endG = readGroup(k + 4);
                  if (endG && endG.raw.trim() === env && depth === 1) {
                    atom = renderEnv(env, src.slice(p, k));
                    p = endG.pos;
                    depth = 0;
                    break;
                  }
                  if (endG) { depth--; k = endG.pos; continue; }
                }
                k++;
              }
              if (depth > 0) { atom = renderEnv(env, src.slice(p)); p = src.length; }
            }
          } else if (cmd === 'frac' || cmd === 'dfrac' || cmd === 'tfrac' || cmd === 'cfrac') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-frac"><span class="math-num">' + _prettyTex(a1.raw) + '</span><span class="math-den">' + _prettyTex(a2.raw) + '</span></span>';
          } else if (cmd === 'binom' || cmd === 'dbinom' || cmd === 'tbinom') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-matrix"><span class="math-delim">(</span><span class="math-frac"><span class="math-num" style="border-bottom:none">' + _prettyTex(a1.raw) + '</span><span class="math-den">' + _prettyTex(a2.raw) + '</span></span><span class="math-delim">)</span></span>';
          } else if (cmd === 'sqrt') {
            const opt = readBracket(p);
            if (opt) p = opt.pos;
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-sqrt">' +
              (opt ? '<sup class="math-root-n">' + _prettyTex(opt.raw) + '</sup>' : '') +
              '<span class="math-rad">√</span><span class="math-rad-body">' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'overset' || cmd === 'stackrel') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-over"><span>' + _prettyTex(a1.raw) + '</span><span>' + _prettyTex(a2.raw) + '</span></span>';
          } else if (cmd === 'underset') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            atom = '<span class="math-under"><span>' + _prettyTex(a2.raw) + '</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'xrightarrow' || cmd === 'xleftarrow' || cmd === 'xRightarrow' || cmd === 'xLeftarrow' || cmd === 'xleftrightarrow' || cmd === 'xrightleftharpoons') {
            const opt = readBracket(p);
            if (opt) p = opt.pos;
            const a1 = readArg(p); p = a1.pos;
            const arrowMap = { xrightarrow:'→', xleftarrow:'←', xRightarrow:'⇒', xLeftarrow:'⇐', xleftrightarrow:'↔', xrightleftharpoons:'⇌' };
            atom = '<span class="math-over"><span>' + _prettyTex(a1.raw) + '</span><span>' + (arrowMap[cmd] || '→') + '</span>' +
              (opt && opt.raw.trim() ? '<span style="font-size:.78em">' + _prettyTex(opt.raw) + '</span>' : '') + '</span>';
          } else if (cmd === 'overline' || cmd === 'bar') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span style="text-decoration:overline">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'underline') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span style="text-decoration:underline">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'vec' || cmd === 'overrightarrow') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>→</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'overleftarrow') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>←</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'overleftrightarrow') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>↔</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'hat' || cmd === 'widehat') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>^</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'tilde' || cmd === 'widetilde') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>~</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'dot') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>˙</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'ddot') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-over"><span>¨</span><span>' + _prettyTex(a1.raw) + '</span></span>';
          } else if (cmd === 'boxed') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-boxed">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'cancel' || cmd === 'bcancel' || cmd === 'xcancel') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-cancel">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'overbrace' || cmd === 'underbrace') {
            const a1 = readArg(p); p = a1.pos;
            atom = _prettyTex(a1.raw);
          } else if (cmd === 'phantom' || cmd === 'hphantom' || cmd === 'vphantom') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span style="visibility:hidden">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'text' || cmd === 'textrm' || cmd === 'textsf' || cmd === 'mathrm' || cmd === 'rm' || cmd === 'operatorname') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-rm">' + esc(a1.raw) + '</span>';
          } else if (cmd === 'textbf' || cmd === 'mathbf' || cmd === 'bf' || cmd === 'boldsymbol' || cmd === 'bm') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-bf">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'textit' || cmd === 'mathit' || cmd === 'it') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-it">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'texttt' || cmd === 'mathtt') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-tt">' + esc(a1.raw) + '</span>';
          } else if (cmd === 'mathcal' || cmd === 'mathscr' || cmd === 'mathfrak') {
            const a1 = readArg(p); p = a1.pos;
            atom = '<span class="math-cal">' + _prettyTex(a1.raw) + '</span>';
          } else if (cmd === 'mathbb') {
            const a1 = readArg(p); p = a1.pos;
            const mapped = a1.raw.trim().split('').map(c => _TEX_BB[c] || esc(c)).join('');
            atom = '<span class="math-bb">' + mapped + '</span>';
          } else if (cmd === 'color') {
            const a1 = readArg(p); p = a1.pos;
            continue;
          } else if (cmd === 'textcolor') {
            const a1 = readArg(p); p = a1.pos;
            const a2 = readArg(p); p = a2.pos;
            const col = /^[A-Za-z0-9#(),.\s-]+$/.test(a1.raw) ? a1.raw.trim() : 'inherit';
            atom = '<span style="color:' + esc(col) + '">' + _prettyTex(a2.raw) + '</span>';
          } else if (cmd === 'ce') {
            const a1 = readArg(p); p = a1.pos;
            atom = renderCe(a1.raw);
          } else if (_TEX_OPS.has(cmd)) {
            atom = '<span class="math-op">' + cmd + '</span>';
          } else if (_TEX_SYM[cmd] !== undefined) {
            atom = _TEX_SYM[cmd];
          } else {
            atom = esc(cmd);
          }
        }
      } else if (src[p] === '~') {
        atom = ' '; p++;
      } else if (src[p] === '^' || src[p] === '_') {
        atom = '';
      } else {
        atom = esc(src[p]);
        p++;
      }

      // 收集紧随其后的上标、下标与撇号（支持 x_0^2 / x^2_0 / f'(x)）
      const sups = [], subs = [];
      while (true) {
        const q = skipWs(p);
        if (src[q] === "'") {
          let pr = '';
          let k = q;
          while (src[k] === "'") { pr += '′'; k++; }
          sups.push(pr);
          p = k;
        } else if (src[q] === '^') {
          const a = readArg(q + 1);
          sups.push(_prettyTex(a.raw));
          p = a.pos;
        } else if (src[q] === '_') {
          const a = readArg(q + 1);
          subs.push(_prettyTex(a.raw));
          p = a.pos;
        } else {
          break;
        }
      }
      if (sups.length && subs.length) {
        atom += '<span class="math-subsup"><span>' + sups.join('') + '</span><span>' + subs.join('') + '</span></span>';
      } else if (sups.length) {
        atom += '<sup>' + sups.join('') + '</sup>';
      } else if (subs.length) {
        atom += '<sub>' + subs.join('') + '</sub>';
      }
      if (atom) chunks.push(atom);
    }
    const body = chunks.join('');
    if (infix) {
      if (infix.kind === 'over') {
        return '<span class="math-frac"><span class="math-num">' + infix.left + '</span><span class="math-den">' + body + '</span></span>';
      }
      return '<span class="math-matrix"><span class="math-delim">(</span><span class="math-frac"><span class="math-num" style="border-bottom:none">' + infix.left + '</span><span class="math-den">' + body + '</span></span><span class="math-delim">)</span></span>';
    }
    return body;
  };

  return parseSeq(0, false).replace(/ {2,}/g, ' ').trim();
}

const _MATH_ENVS = new Set([
  'cases','dcases','rcases','aligned','align','align*','eqnarray','eqnarray*',
  'split','gathered','gather','gather*','multline','multline*','equation','equation*',
  'matrix','pmatrix','bmatrix','Bmatrix','vmatrix','Vmatrix','smallmatrix','array'
]);

function renderSimpleMd(text) {
  let s = String(text == null ? '' : text).replace(/\r\n?/g, '\n');
  const blocks = [];
  const inlines = [];
  const stashBlock = (htmlStr) => {
    const idx = blocks.length;
    blocks.push(htmlStr);
    return '\u0000BLOCK' + idx + '\u0000';
  };
  const stashInline = (htmlStr) => {
    const idx = inlines.length;
    inlines.push(htmlStr);
    return '\u0000INLINE' + idx + '\u0000';
  };

  // 1. 先保护 fenced 代码块与行内代码（剥离语言标签），防止其中的 $ 被误当成公式
  s = s.replace(/```[a-zA-Z0-9_+\-]*[ \t]*\n?([\s\S]*?)```/g, (_, code) =>
    stashBlock('<pre class="report-pre" style="margin:6px 0"><code>' + esc(code.trim()) + '</code></pre>')
  );
  s = s.replace(/`([^`\n]+)`/g, (_, code) =>
    stashInline('<code style="background:var(--bg-hover);padding:1px 4px;border-radius:3px">' + esc(code) + '</code>')
  );

  // 2. 逐字符扫描提取公式与转义 \$，避免 esc() 提前破坏 < > & '
  let out = '';
  let i = 0;
  const ESC_DOLLAR = '\u0000DOLLAR\u0000';
  while (i < s.length) {
    if (s[i] === '\\') {
      if (s[i + 1] === '$') {
        out += ESC_DOLLAR;
        i += 2;
        continue;
      }
      if (s[i + 1] === '[') {
        const end = s.indexOf('\\]', i + 2);
        if (end !== -1) {
          out += stashBlock('<div class="math-block">' + _prettyTex(s.slice(i + 2, end)) + '</div>');
          i = end + 2;
          continue;
        }
      }
      if (s[i + 1] === '(') {
        let j = i + 2, end = -1;
        while (j < s.length) {
          if (s[j] === '\n' && s[j + 1] === '\n') break;
          if (s[j] === '\\' && s[j + 1] === ')') { end = j; break; }
          j++;
        }
        if (end !== -1) {
          out += stashInline('<span class="math-inline">' + _prettyTex(s.slice(i + 2, end)) + '</span>');
          i = end + 2;
          continue;
        }
      }
      if (s.startsWith('\\begin{', i)) {
        const m = s.slice(i).match(/^\\begin\{([A-Za-z*]+)\}/);
        if (m && _MATH_ENVS.has(m[1])) {
          const env = m[1];
          let depth = 1, k = i + m[0].length, endIdx = -1;
          while (k < s.length) {
            if (s.startsWith('\\begin{', k)) {
              const bm = s.slice(k).match(/^\\begin\{([A-Za-z*]+)\}/);
              if (bm) { depth++; k += bm[0].length; continue; }
            }
            if (s.startsWith('\\end{', k)) {
              const em = s.slice(k).match(/^\\end\{([A-Za-z*]+)\}/);
              if (em) {
                depth--;
                if (depth === 0 && em[1] === env) { endIdx = k + em[0].length; break; }
                k += em[0].length;
                continue;
              }
            }
            k++;
          }
          if (endIdx !== -1) {
            out += stashBlock('<div class="math-block">' + _prettyTex(s.slice(i, endIdx)) + '</div>');
            i = endIdx;
            continue;
          }
        }
      }
      out += s[i];
      i++;
      continue;
    }
    if (s[i] === '$') {
      if (s[i + 1] === '$') {
        let j = i + 2, end = -1;
        while (j < s.length) {
          if (s[j] === '\\' && j + 1 < s.length) { j += 2; continue; }
          if (s[j] === '$' && s[j + 1] === '$') { end = j; break; }
          j++;
        }
        if (end !== -1) {
          out += stashBlock('<div class="math-block">' + _prettyTex(s.slice(i + 2, end)) + '</div>');
          i = end + 2;
          continue;
        }
      } else {
        let j = i + 1, end = -1;
        while (j < s.length) {
          if (s[j] === '\\' && j + 1 < s.length) { j += 2; continue; }
          if (s[j] === '\n' && s[j + 1] === '\n') break;
          if (s[j] === '$') { end = j; break; }
          j++;
        }
        if (end !== -1 && end > i + 1) {
          const inner = s.slice(i + 1, end);
          // 排除货币金额误判（如 "$15 ... $8"：数字后接英文普通词或结尾，不含单字母数学变量/运算符）
          const looksCurrency = /^\d+(?:\.\d+)?\s+(?![a-zA-Z](?:$|\s|[,.;:]))/.test(inner) && !/[\\^_{}=+\-*/<>]/.test(inner);
          if (!looksCurrency) {
            out += stashInline('<span class="math-inline">' + _prettyTex(inner) + '</span>');
            i = end + 1;
            continue;
          }
        }
      }
    }
    out += s[i];
    i++;
  }

  // 3. 对剩余纯文本转义并做轻量 Markdown 排版
  s = esc(out).split(ESC_DOLLAR).join('$');
  // 兜底渲染未加 $ 包裹的裸上下标（如 B_a、a_{n+1}、x^2），避开多字母下划线标识符
  s = s.replace(/([A-Za-z0-9\)\]])\^\{([^{}]+)\}/g, '$1<sup>$2</sup>');
  s = s.replace(/([A-Za-z0-9\)\]])\^([0-9a-zA-Z+-])(?![0-9a-zA-Z])/g, '$1<sup>$2</sup>');
  s = s.replace(/([A-Za-z0-9\)\]])_\{([^{}]+)\}/g, '$1<sub>$2</sub>');
  s = s.replace(/([A-Za-z0-9\)\]])_([0-9a-zA-Z])(?![0-9a-zA-Z_])/g, '$1<sub>$2</sub>');
  s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[^*\w])\*([^\s*\n](?:[^*\n]*[^\s*\n])?)\*(?![*\w])/g, '$1<em>$2</em>');
  // 轻量 Markdown 表格渲染
  s = s.replace(/(?:^\|.+\|\n^\|[\s:|\-]+\|\n(?:^\|.+\|(?:\n|$))+)/gm, (tbl) => {
    const rows = tbl.trim().split('\n').filter(Boolean);
    if (rows.length < 2) return tbl;
    const parseCells = (r) => r.replace(/^\||\|$/g, '').split('|').map(c => c.trim());
    const hdr = parseCells(rows[0]).map(c => '<th style="border:1px solid var(--border);padding:4px 8px;background:var(--bg-sub)">' + c + '</th>').join('');
    const body = rows.slice(2).map(r => '<tr>' + parseCells(r).map(c => '<td style="border:1px solid var(--border);padding:4px 8px">' + c + '</td>').join('') + '</tr>').join('');
    return stashBlock('<table style="border-collapse:collapse;width:100%;margin:6px 0;font-size:13px"><thead><tr>' + hdr + '</tr></thead><tbody>' + body + '</tbody></table>');
  });
  s = s.replace(/^####\s+(.+)$/gm, '<div style="font-weight:700;margin:5px 0 2px">$1</div>');
  s = s.replace(/^###\s+(.+)$/gm, '<div style="font-weight:700;margin:6px 0 2px">$1</div>');
  s = s.replace(/^##\s+(.+)$/gm, '<div style="font-weight:750;font-size:1.05em;margin:8px 0 3px">$1</div>');
  s = s.replace(/^#\s+(.+)$/gm, '<div style="font-weight:800;font-size:1.1em;margin:8px 0 4px">$1</div>');
  s = s.replace(/^[-*]\s+(.+)$/gm, '<div style="padding-left:12px">• $1</div>');
  // 块级公式/代码块前后紧邻的单个换行不额外插 <br/>
  s = s.replace(/\n(\u0000BLOCK\d+\u0000)/g, '$1');
  s = s.replace(/(\u0000BLOCK\d+\u0000)\n/g, '$1');
  s = s.replace(/\n/g, '<br/>');
  s = s.replace(/\u0000BLOCK(\d+)\u0000/g, (_, idx) => blocks[Number(idx)] || '');
  s = s.replace(/\u0000INLINE(\d+)\u0000/g, (_, idx) => inlines[Number(idx)] || '');
  return s;
}
function _clearTeacherAttachedContext() {
  teacherAttachedContext = '';
  teacherAttachedExerciseId = '';
  teacherAttachedModuleId = '';
  teacherAttachedQuestionRefs = [];
  teacherAttachedCourse = '';
}
function askTeacherWithContext(courseId, contextNote, opts) {
  stopPerfTimers();
  if (typeof stopEnglishAudio === 'function') stopEnglishAudio();
  if (workspace) pausedWorkspace = workspace;
  workspace = null;
  currentView = 'course';
  currentTab = 'teacher';
  teacherAttachedContext = String(contextNote || '').trim();
  const extra = (opts && typeof opts === 'object') ? opts : {};
  teacherAttachedExerciseId = String(extra.exerciseId || '').trim();
  teacherAttachedModuleId = String(extra.moduleId || '').trim();
  teacherAttachedQuestionRefs = Array.isArray(extra.questionImageRefs) ? extra.questionImageRefs.slice(0, 2) : [];
  teacherAttachedCourse = String(courseId || '').trim();
  document.querySelectorAll('#navTabs .tab').forEach(b => b.classList.toggle('active', b.getAttribute('data-tab') === 'teacher'));
  renderTopMidi();
  renderMain();
  const box = $('teacherPromptInput');
  if (box) box.focus();
}
"""
