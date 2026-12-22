# Kimi Voice

Kimi Code 桌面端的**输入框语音按钮**：按 `Ctrl+Space` 说话，停顿自动结束，识别结果直接落入当前输入框；可以直接修改，按 `Enter` 发送。

它由一个 Kimi Code 插件和一个本地伴生程序组成：

- **插件 `kimi-voice`**：注册到 Kimi Code，`SessionStart` 时静默拉起伴生程序，做到启动无感。
- **伴生程序 KimiVoice**：原生 PySide6 小窗，负责麦克风、SenseVoice 识别、预览/修改、输入框注入。**不启动 HTTP 服务，不依赖 `kimi web`，不访问 KAP。**

> 插件 API 不提供输入框 UI 插槽、全局热键和常驻麦克风，所以按钮由伴生程序绘制并贴靠在输入框位置。它不是修改 Kimi Code 安装包，也不是 DOM 注入。

## 功能

- 深色渐变卡片 UI：状态点、关闭按钮、实时转写卡片、主次按钮层级
- 无边框编辑窗，可拖动；面板淡入，按钮带光晕/状态环
- 输入框右上角的悬浮麦克风按钮，默认 44px，可拖动位置并记住
- `Ctrl+Space` 全局开始/结束录音；被输入法占用时自动尝试 `Ctrl+Shift+Space` / `Ctrl+Alt+Space`，并写入日志
- **停顿自动结束**：Silero VAD 判断说完停顿约 1.5 秒自动收尾，也可以随时按 `Ctrl+Space` 手动结束
- **口语标点 / 口指令**：说“逗号、句号、换行”自动转标点；句尾说“，发送”“，填入”直接执行；说“取消”撤回
- **识别完直接落进输入框**：不再弹预览再点“填入”；文字直接出现在当前输入框，直接改、按 `Enter` 发送
- 开始/结束有轻微提示音，可关闭
- 点击开始/结束录音，最长 30 秒
- **说话时面板实时出字**：聆听阶段持续显示部分识别结果，停止后给最终结果
- SenseVoice int8 本地识别，中英日韩粤，CPU 可用，启动后后台预热
- **可编辑术语纠正表**：`token / agent / subagent / prompt / MCP / API / JSON` 等常见英文口音误识别会自动纠正；你也可以把新的听错写法加进 `config/lexicon.toml`
- 识别结果默认**直接填入当前输入框**，不再需要点“填入”；可在输入框里直接修改后按 `Enter`
- 如果想保留“预览 + 修改窗”的旧流程，设置 `direct_insert = false`
- 可配置 `auto_send = true` 自动回车发送
- Silero VAD 自动结束 + 提示音；模型缺失时自动退回音量 VAD
- 插件 `SessionStart` 静默启动：无控制台、无托盘图标、不抢焦点、180ms 淡入
- 单实例互斥，多会话触发不会出现多个按钮
- Kimi Code 关闭 30 秒后自动退出
- 无网络请求（模型下载完成后 ASR 完全离线）

## 架构

```text
Kimi Code Desktop
  └─ 插件 kimi-voice
       └─ SessionStart hook
            └─ wscript start-overlay.vbs
                 └─ pythonw -m app.main / KimiVoice.exe
KimiVoice 伴生程序
  ├─ Win32 查找 Kimi Code 窗口并贴靠按钮
  ├─ 麦克风 → SenseVoice（sherpa-onnx）
  ├─ 预览 / 修改识别文字
  └─ 剪贴板 + Ctrl+V + Enter → 当前输入框
```

没有 HTTP 服务，没有端口监听，没有网页 UI。

## 环境要求

- Windows 10 / 11 x64
- Kimi Code 桌面端
- 源码运行：Python 3.11
- 麦克风
- SenseVoice int8 模型（约 239 MB）
- Silero VAD 模型（约 0.6 MB）
- 两个模型首次使用前下载，`tools\download_model.ps1` 会一起下好

## 快速开始（源码）

```powershell
git clone https://github.com/trymonoly/KimiVoice.git
cd KimiVoice

py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

powershell -ExecutionPolicy Bypass -File tools\download_model.ps1
```

启动伴生程序：

```powershell
.\.venv\Scripts\pythonw.exe -m app.main
```

或者双击 `run.cmd`。调试时用 `run_debug.cmd` 可以看到控制台日志。

### 使用编译版

1. 从 Releases 下载 `KimiVoice-win64.zip` 并解压
2. 在解压目录运行 `tools\download_model.ps1`，或把 `models\sense-voice` 和 `models\silero-vad` 复制到解压目录
3. 设置环境变量 `KIMI_VOICE_HOME` 指向解压目录
4. 安装插件：设置 → 插件 → 安装自定义插件 → 选择 `<解压目录>\plugin\kimi-voice`
5. 双击 `KimiVoice.exe`，或重启 Kimi Code

编译版不需要 Python，但模型仍需单独下载。

### 安装 Kimi Code 插件

1. 打开 Kimi Code 桌面端 → 设置 → 插件
2. 点“安装自定义插件”
3. 选择本地目录 `KimiVoice\plugin\kimi-voice`（或 `dist\kimi-voice.zip`）
4. 安装后确认“我的插件”里 **Kimi Voice** 开关是打开的
5. 重启 Kimi Code，或执行 `/new` / `/reload`，让插件的 `SessionStart` hook 生效

插件会被 Kimi Code 复制到 `%USERPROFILE%\.kimi-code\plugins\managed\kimi-voice`，之后从该副本运行。

### 自动启动路径

插件 hook 会执行 `plugin/kimi-voice/start-overlay.vbs`。它会优先用 `KIMI_VOICE_HOME`：

- 指向源码目录时，用 `.venv\Scripts\pythonw.exe`
- 指向编译版目录时，用 `KimiVoice.exe`
- 未设置时 fallback 到 `D:\Kimi-Voice`

设置示例：

```powershell
setx KIMI_VOICE_HOME "D:\你的路径\KimiVoice"
```

## 使用

1. 按 `Ctrl+Space`（或点输入框右上角的麦克风）开始，会听到一声轻提示音
2. 说话时面板会实时显示部分文字
3. 说完停顿约 1.5 秒自动结束；也可以再按 `Ctrl+Space` 立即结束。如果 1.5 秒还会打断你，把 `vad_min_silence_ms` 调到 `2500`
4. 文字**直接出现在当前输入框**里；直接在输入框修改，按 `Enter` 发送
5. 句尾说“，发送”会直接填入并回车；“，填入”只填入；说“取消 / 算了”放弃

旧版“预览 + 修改窗”流程仍可用：

```toml
[inject]
direct_insert = false
```

此时识别完会先弹预览，点“修改”可以打开编辑窗。

## 英文术语纠正（口音重也能用）

如果 `token / agent / subagent / prompt / MCP / API / JSON` 这类词经常被识别成中文谐音，直接编辑：

```text
config\lexicon.toml
```

格式是“左边写识别出来的写法，右边写正确词”：

```toml
[replace]
"透肯" = "token"
"艾真特" = "agent"
"萨布 agent" = "subagent"
"杰森" = "JSON"
```

- 默认已经收了 200+ 条常见谐音/拼错
- 保存后自动生效；也可以右键麦克风 → “重新加载术语库”
- 右键 → “打开术语库” 可以直接编辑
- 这是识别后的精确替换，不会改句子结构；遇到新的错误，把左边那串原样加进去即可

口指令：

- 句尾说“，发送”或“，提交”：识别完直接填入并回车
- 句尾说“，填入”：只填入，不回车
- 整句说“取消 / 算了”：放弃这次录音
- 说“逗号 / 句号 / 问号 / 感叹号 / 冒号 / 分号 / 换行”：转成对应标点或换行

按钮操作：

- 左键点击：开始 / 结束录音
- 按住并拖动：调整位置，位置保存在 `runtime/overlay.json`
- 右键：显示按钮、打开配置、重置位置、退出

默认行为是“填入”，不是“发送”。想全自动：

```toml
[inject]
auto_send = true
```

改完重启伴生程序。

## 配置

配置文件：`config/config.toml`

| 配置 | 默认 | 说明 |
|---|---|---|
| `window.process_name` | `Kimi Code` | Kimi Code 进程名 |
| `window.window_title` | `Kimi Code` | 窗口标题匹配 |
| `window.margin_right` | `860` | 按钮距窗口右边缘的默认偏移 |
| `window.margin_bottom` | `72` | 按钮距窗口下边缘的默认偏移 |
| `window.always_visible` | `false` | 为 `true` 时即使 Kimi 被遮挡也显示按钮 |
| `window.quit_when_kimi_closes` | `true` | Kimi 关闭 30 秒后退出 |
| `ui.button_size` | `44` | 按钮直径 |
| `ui.panel_width` | `440` | 预览/实时面板宽度 |
| `ui.show_tray` | `false` | 是否显示托盘图标 |
| `audio.sample_rate` | `16000` | 采样率 |
| `audio.device` | 空 | 输入设备名；空为系统默认 |
| `audio.auto_stop` | `true` | 说完停顿后自动结束 |
| `audio.silence_ms` | `1500` | 音量 VAD 的静音阈值（Silero 不可用时） |
| `audio.min_speech_ms` | `500` | 音量 VAD 的最短说话时长（Silero 不可用时） |
| `audio.level_threshold` | `0.012` | 音量 VAD 的安静阈值（Silero 不可用时） |
| `audio.max_seconds` | `30` | 单次录音上限 |
| `audio.vad_model` | `models/silero-vad/silero_vad.onnx` | Silero VAD 模型路径 |
| `audio.vad_threshold` | `0.5` | Silero VAD 灵敏度 |
| `audio.vad_min_silence_ms` | `1500` | Silero VAD 静音多久算说完；觉得打断就调到 2500 |
| `audio.vad_min_speech_ms` | `350` | Silero VAD 最短说话时长 |
| `audio.cues` | `true` | 开始/结束提示音 |
| `audio.cue_volume` | `0.08` | 提示音音量 |
| `asr.model_dir` | `models/sense-voice` | 模型目录 |
| `asr.lexicon` | `config/lexicon.toml` | 术语纠正表路径 |
| `asr.num_threads` | `4` | 识别线程数 |
| `asr.language` | `auto` | `auto` / `zh` / `en` / `ja` / `ko` / `yue` |
| `asr.use_itn` | `true` | 数字/时间等文本规范化 |
| `inject.auto_send` | `false` | `true` 时填入后自动回车发送 |
| `inject.direct_insert` | `true` | 识别完直接填入输入框；`false` 走预览/修改窗 |
| `inject.anchor_x_ratio` | `0.45` | 点击输入框的水平位置（窗口宽度比例），与悬浮按钮位置无关 |
| `inject.anchor_bottom` | `62` | 点击输入框距窗口底部的逻辑像素，对应文字行 |

按钮位置以窗口右/下边缘为基准保存；默认值按 2560×1440 全屏 Kimi 窗口调整，其他窗口尺寸下拖动一次即可，位置会记住。窗口布局变化后可以右键“重置按钮位置”再拖动微调。按钮怎么拖都不影响识别结果的填入：填入点击位置按窗口比例单独计算，日志里会打印 `inject click=...`。

## 从源码构建

```powershell
pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File build.ps1
```

产物：

- `dist\KimiVoice\KimiVoice.exe`：无控制台的单目录应用
- `dist\KimiVoice-win64.zip`：打包后的 Windows 构建

模型不打包进构建产物。构建完成后：

```powershell
powershell -ExecutionPolicy Bypass -File tools\download_model.ps1
Copy-Item -Recurse models\sense-voice dist\KimiVoice\models\sense-voice
Copy-Item -Recurse models\silero-vad dist\KimiVoice\models\silero-vad
```

## 故障排查

**插件面板里没有 Kimi Voice**

- 确认已通过“安装自定义插件”安装，并启用开关
- 重启 Kimi Code，或 `/reload` / `/new`
- 查看 `%USERPROFILE%\.kimi-code\plugins\installed.json` 是否有 `kimi-voice`

**按钮没有出现**

- Kimi Code 被最小化或被其他窗口完全盖住时按钮会隐藏；把 Kimi 切到前面
- 把 `window.always_visible` 设为 `true` 可强制显示
- 查看 `runtime\logs\app.log` 是否有 `attached` 和 `ASR model ready`

**Ctrl+Space 没反应**

- 输入法或其他软件可能占用了这个组合键；日志里会写实际注册成功的组合，例如 `Ctrl+Shift+Space`
- 打开 `runtime\logs\app.log` 搜索 `global hotkey`
- 仍不可用时，点麦克风按钮同样可以开始/结束

**说完不停，或者停顿被背景声顶住**

- 默认使用 Silero VAD；模型缺失时会退回音量 VAD
- 确认 `models\silero-vad\silero_vad.onnx` 存在；没有就重新运行 `tools\download_model.ps1`
- 戴耳机、提高 `audio.level_threshold`（音量 VAD 时有效）通常更稳
- 也可以把 `audio.auto_stop` 设为 `false`，继续用 `Ctrl+Space` 手动结束

**提示音太吵 / 没有声音**

- `audio.cues = false` 可关闭提示音
- 没声音通常是默认输出设备不对，和麦克风无关

**识别没反应 / 报模型不存在**

```powershell
powershell -ExecutionPolicy Bypass -File tools\download_model.ps1
```

确认 `models\sense-voice\model.int8.onnx`、`tokens.txt` 和 `models\silero-vad\silero_vad.onnx` 存在。Silero VAD 缺失时会退回音量 VAD，自动结束会变得不稳定。

**英文术语还是识别错**

- 打开 `config\lexicon.toml`，把这次识别出来的那串字原样写到左边，右边写正确词
- 保存后自动重载；也可以右键 → “重新加载术语库”
- 如果错误写法太长或每次都不一样，先把最短的共同片段加进去，再观察

**麦克风打不开**

- Windows 设置 → 隐私 → 麦克风，允许桌面应用访问
- 在 `config.toml` 里用 `audio.device` 指定设备名
- 查看日志中的 `无法打开麦克风`

**直接填入失败 / 旧预览模式点“填入”失败**

- 先手动点一下 Kimi Code 的输入框，再试一次
- 确认 Kimi Code 和伴生程序权限级别一致
- 伴生程序需要能把 Kimi Code 切到前台

**想彻底退出**

- 右键麦克风按钮 → 退出
- 或关闭 Kimi Code，30 秒后自动退出

## 限制

- 仅支持 Windows
- 按钮是贴靠在输入框位置的独立置顶小窗，不是 Kimi Code DOM 的一部分
- Kimi Code 布局大改后可能需要重新拖动按钮
- ASR 模型不随仓库/构建产物分发，需要单独下载
- 目前没有 TTS 朗读、语音审批等能力
- 实时文字是“分片离线识别”，不是流式模型；长句时可能比说话慢半拍
- 自动结束默认用 Silero VAD；模型缺失时退回音量 VAD，背景声大时可能不触发，按 `Ctrl+Space` 即可
- 直接填入会追加到输入框现有内容末尾；如果输入框有草稿，先清空再说话
- 插件 API 没有 UI/麦克风/全局热键能力，因此必须保留伴生程序

## 隐私

- 伴生程序不监听端口，不启动 HTTP/Web 服务
- 音频只在本地送进 SenseVoice，不上传
- 识别文字默认不写入日志；只记录窗口附着、ASR 就绪等运行信息
- 注入使用系统剪贴板，复制后会恢复原来的文本剪贴板内容
- 默认只填入不发送，发送前由你按 `Enter` 确认

## 许可证

MIT。见 [LICENSE](LICENSE)。

## 致谢

- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
- [SenseVoice](https://github.com/FunAudioLLM/SenseVoice)
- [PySide6](https://doc.qt.io/qtforpython/)
- Kimi Code 插件机制
