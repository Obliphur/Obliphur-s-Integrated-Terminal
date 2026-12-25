# -*- coding: utf-8 -*-
"""离线校验真实英语课文、播放器和合成请求，全程使用模拟音频。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from course.stage0 import english_part1 as first, english_part2 as last
from pages.course_web.js_english_player import JS_ENGLISH_PLAYER
from pages.course_web.js_stage0 import JS_STAGE0
from pages.course_page.handlers_builtin import _BuiltinHandlersMixin


def check():
    demos = [getattr(first, f'_U{i}_DEMO_TEXT') for i in range(1, 6)]
    demos += [getattr(last, f'_DEMO_{i:02}_TEXT') for i in range(6, 11)]
    page = _BuiltinHandlersMixin()
    with patch('course.english_tts.synthesize_english_audio') as synth:
        assert not page._handle_builtin_action('eng_speak', {'text': demos[-1]})['ok']
        synth.assert_not_called()
        synth.return_value = (b'fake', 'audio/mpeg', 'edge')
        assert page._handle_builtin_action('eng_speak', {'text':'Hi!', 'voice':'v1', 'slot':1})['ok']
        assert synth.call_args.kwargs['voice'] == 'v1' and synth.call_args.kwargs['slot'] == 1
    with tempfile.TemporaryDirectory() as directory, patch('course.english_tts.english_voice_options', return_value={'engine':'edge','voices':[]}):
        page.data_dir = directory
        for data in [{'lang':'en-GB'}, {'rate':0.8}, {'key':'Maya','voice':'v1'}]:
            assert page._handle_builtin_action('eng_voice_save', data)['ok']
        assert page._handle_builtin_action('eng_voices', {})['prefs'] == {'lang':'en-GB','rate':0.8,'voices':{'Maya':'v1'}}
    script = 'const demos = ' + json.dumps(demos) + ';\nconst document = {addEventListener(){}};\n'
    script += JS_STAGE0 + JS_ENGLISH_PLAYER + r'''
const assert = require('node:assert/strict');
const rows = demos.map(englishSegments);
rows.forEach((parts, i) => {
  const raw = demos[i].replace(/^(?:Maya|Leo|Mark|Lena): /gm,'').replace(/\s+/g,' ');
  assert.equal(parts.map(p=>p.text).join(' '), raw);
  assert(parts.every(p=>p.text && p.text.length<=1000 && demos[i].substring(p.start,p.start+p.text.length)===p.text));
});
assert.equal(rows[0][0].text, 'Morning, Leo!');
assert.equal(rows[0][1].speaker,'Maya');
assert.equal(rows[0].find(p=>p.speaker==='Leo').slot,1);
assert(rows[7].some(p=>p.text.includes('10:00 a.m. review')));
assert(rows[7].some(p=>p.text.includes('2:30 p.m. in Room B')));
assert(rows[9].at(-1).text.endsWith('sloppy thinking.'));
assert.equal(englishSegments('Dr. Jones paid $3.14. See you!').length,2);
assert.equal(englishSegments('Note: Read the book.')[0].text,'Note: Read the book.');
assert.equal(englishSegments('a'.repeat(2350)).map(p=>p.text).join('').length,2350);
console.log('Stage 0 sentences:',rows.map(p=>p.length).join(', '));
const events = [], pending = [], controls = {};
const root = {isConnected:true, querySelector:key=>controls[key] ||= {querySelectorAll:()=>[]}};
const postAction = (body,signal) => {
  if (body.type === 'eng_voices') return {ok:true,engine:'edge',lang:'en-US',voices:[]};
  events.push(body.text);
  return new Promise(resolve=>pending.push({body,signal,resolve:()=>resolve({ok:true,engine:'edge',audio_b64:'AAAA'})}));
};
const ctx = {currentTime:0, decodeAudioData:async()=>({duration:3}), createBufferSource:()=>({
  start(time,offset){events.push('start '+offset)},stop(){},connect(){},disconnect(){}
})};
const ensureAudio = ()=>ctx;
const tick = ()=>new Promise(resolve=>setTimeout(resolve,0));
const el = key => root.querySelector(`[data-eng="${key}"]`);
const escHtml = String;
bindEnglishPlayers([{root,text:demos[0],hidden:true}], 'english');
await tick();
assert(!el('voices').innerHTML.includes('Maya'));
el('play').onclick();
await tick();
assert.deepEqual(events,['Morning, Leo!']);
pending[0].resolve();
await tick();
assert.deepEqual(events,['Morning, Leo!','start 0',rows[0][1].text]);
const playing = engPlayback, source = playing.src;
const toggle = {setAttribute(k,v){this[k] = v}}, panel = {style:{}};
_s0BindUnitInfo(toggle,panel);
for (const opened of [true,false]) {
  toggle.onclick();
  assert.equal(toggle['aria-expanded'],String(opened));
  assert.equal(panel.style.display,opened ? '' : 'none');
  assert.equal(engPlayback,playing);
  assert.equal(playing.src,source);
  assert(!pending[1].signal.aborted);
}
ctx.currentTime = 1;
el('play').onclick();
assert(engPlayback.paused);
el('play').onclick();
assert.equal(events.at(-1),'start 1');
const p = engPlayback.player;
const leo = rows[0].findIndex(row=>row.speaker==='Leo');
p.voices = [{value:'a'},{value:'b'}];
await speakEnglish(p,leo);
assert(pending[1].signal.aborted);
assert.equal(pending[2].body.voice,'b');
assert.equal(pending[2].body.slot,1);
stopEnglishAudio();
const count = events.length;
pending[1].resolve(); pending[2].resolve();
await tick();
assert.equal(events.length,count);
await speakEnglish(p,0,true,1);
assert(!pending[3].body.text.includes('Leo'));
stopEnglishAudio();
p.parts = rows[9];
const realTimeout = globalThis.setTimeout;
globalThis.setTimeout = (fn)=>realTimeout(fn,0);
await speakEnglish(p,0);
for (let i=0;i<rows[9].length;i++) {
  assert.equal(pending[i+4].body.text, rows[9][i].text);
  pending[i+4].resolve(); await tick();
  engPlayback.src.onended(); await tick();
}
assert.equal(engPlayback,null);
assert.equal(pending.length,4+rows[9].length);
'''
    subprocess.run(['bun', 'run', '-'], input=script.encode(), check=True)
    print('English player OK')


if __name__ == '__main__':
    check()
