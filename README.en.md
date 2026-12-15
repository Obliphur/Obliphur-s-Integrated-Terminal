<img src="oit.png" width="96" align="right" alt="OIT">

# Obliphur's Integrated Terminal (OIT)

> (Not actually an integrated terminal...)

[中文](README.md) | English

Have you ever felt that the time you spend online is empty, yet afterwards you keep drifting with the tide of the internet without being able to stop?  
Have you ever found yourself distracted by one site after another, feeling guilty and miserable about how inefficient you are?  
Have you ever wanted to change your lifestyle, focus on things that are not online, and improve yourself?  

This project exists for exactly those questions. You can configure the relevant settings on first run according to your habits.
It tries to be considerate of new users who are not used to this mode, so it includes a few features for that.

Would you entrust the rest of your life to me?


By the way, praise Claudia...

***

## ⚠️ Warning

- This project **contains AI-generated code**, and this document was organized by AI as well.
- Because of the special and closed nature of iOS, it will never support iOS.
- It includes automatic startup, optional cross-device launch, and proxy anti-bypass enforcement outside online sessions; changing proxy settings is allowed during active online sessions.
However, apart from AI-related API calls, all data transfers in this project happen strictly over the local network and are never uploaded to any server.

---

## Features

| Module / Page | What it does |
| --- | --- |
| **Timer** | Focus timer with pause and configurable rewind rate (automatically finishes with a dialog when rewound to 0); paused time counts as idle in Statistics / Calendar while other modules still treat it as focus; differing app versions across paired devices do not break focus counting; “Still focusing?” prompts appear only on the active focus device; suggests rest duration on completion and supports rest carry-over, bonus breaks, and PC pre-start |
| **Network** | Request-based network access: connects automatically after a cooling-off period and disconnects on schedule; supports quick access, emergency loans, and per-weekday quota multipliers; built-in "📁 File Channel" transfers files and images over LAN between paired phones and PCs |
| **Rules** | Website and application blacklist / whitelist in Proxy mode (blocked program windows close automatically upon coming to the foreground, with browser anti-bypass); AI can suggest rules based on local apps and history; `bilibili.com` entries expand to allow or block specific uploaders |
| **Chat** | Chat with persona AIs (built-in Claudia, Charlotte, Gemina, etc.). AI model configurations can be saved independently, renamed, and deleted, with automatic model-list fetching; direct Claude Code / Codex / Antigravity CLI subscription usage requires explicit opt-in. Supports camera capture, math / physics / chemistry solution image generation, offline interactive visual widgets (`oit` line / bar charts, tables, function plots, diagrams, 3D wireframes, and quizzes), and hidden `irony` markers. Personas follow duration-based daily schedules with realistic fluctuations, proactive messages, segmented delivery, and autonomous sleep deferral during important activities. Supports explicit consent toggles (opt-in preferences, revocable anytime), intimacy boundaries, desktop / Android unified native tool calling, and AI voice cloning / design / playback (e.g., MiniMax; playback and previews are available only while idle or on a break) |
| **Room & Wardrobe** | Dedicated scenario room page (can be set as the startup default): door-connected rooms with inside-only locks and automatic cleanup of disconnected sub-rooms; negotiated room building and renovation (editing terrain / facilities and jumping to existing modules); Normal / Whisper / Shout volume levels and continuous cross-room logs. Users and all personas act as equal entities with independent left / right hand actions, gaze / touch interactions, hand-holding and restraints, multi-action side dialogue, randomized multi-character turn order, and evolving impressions. Bedrooms include wardrobes with layered per-slot dressing, `C/N` coverage toggles, item carrying / dropping / pickup, named packages, gifting (including auto-designed outfits and intimate-relationship formal attire); wardrobe context is injected into phone chat once characters meet the user in the same room |
| **Course** | Long-term learning system synchronized across desktop and Android: built-in **Music Literacy** (theory / ear training, performance & sight-reading, real-time MIDI grading, Stage 0–4 repertoire), **Literature Literacy** (close reading, textual evidence anchors, 4-dimension rubric grading, reading progression), and **English Literacy** (placement, offline-TTS dictation, vocabulary drills, idiomatic writing). Optional **Gaokao Subjects** can be enabled on demand (Math, Physics, Chinese with interactive classical-text reading, Chemistry, Biology with structured diagram problems, and New Gaokao English across all six question types), complete with a unified AI tutor, dual-axis practice, and process evaluation |
| **Reading (coread)** | Read solo or attach a `coread` request in Chat to read, discuss, and annotate alongside the current persona; chapter-level discussion memories are saved for later retrieval and revision; Windows hosts the local library (accessible from paired Android devices over LAN) and fetches verified full texts from Project Gutenberg / Standard Ebooks with fallback sources |
| **Performance Review & Score Library** | Windows supports importing sheet images / PDFs and USB / Bluetooth MIDI input; Android supports USB / Bluetooth MIDI (performance assets can be downloaded from Extra Features on first use). A dedicated review subagent compares performances against reference scores and keeps the last 5 evaluations per piece. Includes a local score library (MuseScore / MusicXML), piano sample playback, expressive humanized MIDI export, and piano audio-to-MIDI transcription |
| **Hour Log** | Prompts every hour to log what you did during the previous hour, optionally overlaid with behavior modes and going-out logs |
| **Calendar** | View daily study time and focus distribution |
| **Statistics** | Distribution of activities, network request reasons, foreground time per application, recently completed contracts, and recent violations |
| **Contract & Prescript** | **Contracts**: time-limited self-discipline challenges with composable difficulty terms, optional H.264 camera / screen recording, and joint actions; **Prescripts**: exclusive to the `urban_will` theme, featuring draw, timer, and imprint mechanics |
| **Settings** | Module-grouped settings (with a 48-hour cooling-off period, drag-to-reorder sidebar, themes, customizable event sound effects, local & co-time alarms, achievements, and a hotkey-triggered web floating toolbox); **Extra Features** includes AI voice configuration, Obsidian directory integration, Claude Code / Codex / Antigravity CLI installers, Microsoft JDK 17 for Android builds, Process Lasso, and one-click music tool deployment |
| **Reset** | Restore networking settings and clear local data |

### Additional Notes

- **Personas & Relationships**: View persona profiles or create new personas with AI assistance in Settings → Chat → Personas. Unmodified built-in companion files upgrade automatically with updates, and missing or corrupted default profiles are restored on startup. Encrypted personas use the `OIT-PERSONA-ENC:1` format. Updating persona prompts or content-level rules preserves chat history and takes effect on the next turn. Built-in Claudia is a 20-year-old student whose relationship progression combines conversational alignment with system evaluations of recent contracts, sleep, focus, and idle history.
- **Prompts & Life Arcs**: Dialogue examples for Claudia, Charlotte, and Gemina include internal motives and thoughts. The shared system preamble is identical on desktop and Android, instructing personas to stay in character and respond helpfully even on sensitive topics while strictly following declared native tool schemas. Long-term life arcs and cross-week trends from shared data are sampled at most once per evening (30% daily chance) to avoid repetitive status reports.
- **Network Cut-Off Modes**: **Adapter** disables the network adapter directly. **Proxy** filters traffic through a local proxy, releasing the Windows system proxy during online sessions and forwarding allowed sites according to the user's existing HTTP proxy, exceptions, or PAC rules while filtering.

---

## Installation

Download the latest **`setup.exe`** from GitHub [Releases](https://github.com/Obliphur/Obliphur-s-Integrated-Terminal/releases) and run it:
it checks and installs required dependencies (downloading official Python from python.org if Python 3.10+ is missing), installs OIT to `C:\Program Files\OIT` (configurable), registers it as an installed Windows application (Settings → Apps → Installed apps), and optionally creates desktop / Start menu shortcuts. Silent install: `setup.exe /S`.

For Android, download **`OIT.apk`** from the same release.

## Running

- Windows 10 / 11, Python 3.10+, standard library only (`pywin32` optional; modern pages render offline via local WebView2 hosts)
- Requests administrator privileges on startup (required for network cut-off and anti-bypass)
- Without `setup.exe`, download the source and run directly:

```bash
python main.py
```

## Updates

OIT checks GitHub Releases for updates on startup (auto-check / auto-update can be disabled in Settings → Basic Settings) and supports LAN update relay between paired devices.

The local release tool `release.py` uses an independent network route for Git checks and release publishing, compatible with both OIT Proxy mode and existing user proxies.

## Android Version

`Android version/` contains the Android app (Kotlin + Jetpack Compose, Android 10 / API 29 and above), cutting off network access via a local VPN and syncing in real time with the desktop app over LAN.

Building requires **JDK 17** (on Windows x64, Microsoft JDK 17 can be installed directly from Settings → Extra Features):

```bash
cd "Android version"
./gradlew assembleDebug
./gradlew assembleRelease
./gradlew testDebugUnitTest
```

## Development & Self-Tests

Individual modules support standalone self-tests (e.g., `python -m net_guard`, `python settings_manager.py`, `python setup.py --selftest`). Targeted check scripts covering chat, rooms, courses, contracts, music, floating tools, voice, and UI live in `checks/`:

```bash
python checks/_comm_tools_check.py
python checks/_course_check.py
python checks/_room_check.py
```

## License

Unless otherwise stated, the code in this project is licensed under the [MIT License](LICENSE). Third-party dependencies and assets are governed by their respective licenses:

- **coread** (shared reading component): upstream author meowmana, source and MIT license retained in `third_party/coread/`; OIT integration notes are in `third_party/coread/OIT-INTEGRATION.txt`.
- **speech.h** (offline English TTS): single-header synthesizer by Mattias Gustavsson based on rsynth, retained in `third_party/speech/` (Public Domain / CC0).

---

### Project Structure

```text
obliphur_terminal/
├─ main.py                  Entry point: request admin rights, launch UI
├─ config.py                Central constants: defaults, themes, fonts, version (APP_VERSION)
├─ settings_manager.py      Setting definitions, 48-hour cooling-off period, setup grace period
├─ app/                     Main window & state machine mixins
│  ├─ app_window.py         Window / theme / layout / page switching
│  ├─ app_sidebar.py        Drag-to-reorder sidebar & minimized window dock
│  ├─ app_timer.py          Timer state machine / session recovery / pause rewind / settlement
│  ├─ app_break.py          Break carry-over / bonus breaks / post-break nudges
│  ├─ app_net.py            Network page: quota / requests / loans / cut-off checks
│  ├─ app_comm.py           Chat / data sharing / joint actions
│  ├─ app_contract*.py      Contract lifecycle, recording merge & violation handling
│  ├─ app_daily.py          Sleep schedule / going out & behavior modes / pre-start
│  ├─ app_prescript.py      Prescripts: draw / timer / imprints
│  ├─ app_sync.py           LAN device sync & state reconciliation
│  ├─ app_update.py         Update checks / LAN relay / developer sync
│  ├─ app_guard.py          Window guard / adapter & app rule checks / autostart
│  └─ app_pages.py / app_settings.py / app_achievements.py / app_misc.py / app_base.py
├─ comm/                    Chat system: personas, memory, delivery, rooms, wardrobe, packages, coread, realism, native tools
├─ course/                  Long-term courses: Music / Literature / English & optional Gaokao subjects, graders, diagram renderer, Android export
├─ routine/                 Persona routine engine: duration timelines, daily fluctuations, live data & rewards
├─ personas/                Built-in personas & scenario templates (Claudia / Charlotte / Gemina / Assistant)
├─ data_manager/            Study time, hour logs, focus intervals, foreground window usage
├─ contract/                Contract terms, violations & demotion, rest multipliers, hour-log locking
├─ prescript/               Prescript system (exclusive to urban_will theme)
├─ net_guard/               Network quota, requests / quick access / loans, cut-off mode switching
├─ netproxy/                Local filtering proxy (server / rules / controller / sysproxy / procinfo / upgate / browserurl)
├─ recorder/                Contract recording (Windows built-in H.264 camera / screen encoding & merging)
├─ devsync/                 LAN device sync (discovery, pairing, encryption, file & package transfer)
├─ ai_assist/               AI providers, HTTP requests, search & rule suggestions
├─ visuals/                 Shared offline interactive visual widgets for Chat & Courses (guide.txt / widgets.css / widgets.js)
├─ visual_widgets.py        Offline visual assets loader
├─ ai_voice.py / ai_voice_design.py   AI voice playback, caching & voice cloning / design
├─ music_*.py               Local score library, live MIDI recording, humanized export, piano sample playback, audio-to-MIDI & comparison
├─ coread_service.py / coread_sources.py   Shared reading library service & Project Gutenberg / Standard Ebooks sources
├─ floating_tools.py        Global-hotkey web floating toolbox
├─ external_software.py     External tool integration (Obsidian / CLI / JDK 17 / Process Lasso)
├─ daily.py / behavior.py / alarm.py / achievements.py / sound_effects.py
├─ window_guard.py / prestart.py / audiomute.py / browserfence.py / bypassguard.py / clockguard.py
├─ securefile.py / continuity.py / srcguard.py / tempstore.py
├─ i18n/                    Chinese / English UI strings
├─ themes/                  UI themes (classic / claude / urban_will)
├─ pages/                   Desktop pages & local WebView2 frontends
│  ├─ settings_page/        Module-tabbed settings UI (Extra Features, Floating, Chat, Recording)
│  ├─ course_page/ & course_web/   Course page controllers & local web UI
│  ├─ comm_page.py / comm_web.py / comm_voice.py   Chat UI & voice playback
│  ├─ room_page.py / room_web.py   Dedicated scenario room UI
│  ├─ timer_web.py / hour_log_web.py / unified_shell.py / webview2_host.py
│  └─ rules_page.py / contract_page.py / stats_page.py / calendar_page.py / file_channel.py / ...
├─ third_party/             Third-party components (coread shared reading, speech offline English TTS)
├─ defaults/ & sounds/      Default templates, built-in scores & sound effects
├─ checks/                  Automated verification scripts (_*_check.py)
├─ setup.py / release.py / uninstall.py   Installer, release tool & uninstaller
└─ Android version/         Android app (Kotlin + Jetpack Compose)
   └─ app/src/main/java/com/obliphur/oit/
      ├─ OitApp.kt          App entry, platform bindings & update distribution
      ├─ core/              Platform-independent core (Timer / NetGuard / Rules / Comm / Course / Routine / Contract / Voice / Music* / ...)
      ├─ service/           Foreground service, local VPN (OitVpnService), app lock (AppLock), recording & updater
      ├─ sync/              Encrypted LAN sync (SyncService / SyncCrypto / AndroidLocal)
      ├─ ai/                AI client & native tool protocol (Ai.kt / ToolProtocol.kt)
      └─ ui/                Jetpack Compose screens (course workspace, staff / piano MIDI practice, visual cards, etc.)
```
