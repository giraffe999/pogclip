# Pogclip

把电脑上的一段访谈剪成多条 9:16 MP4，可以把结论移到开头，再接上前面的解释。你可以自己定时间段，也可以请 Codex 或 Claude Code 读文字稿选段。工具本身不连接 Pogclip，不需要账号，不加水印，不扣积分。

## 交给 Codex 或 Claude Code 安装

打开要放视频的项目文件夹，复制下面这句话发给 AI。

```text
请阅读 https://raw.githubusercontent.com/giraffe999/pogclip/main/agent.md ，在当前项目安装 Pogclip 并检查能否剪辑。缺少依赖时先告诉我。
```

装好后试一句「用 Pogclip 看一下 interview.mp4 的前 10 秒，给我画面和波形预览，不上传视频。」换成自己的文件名即可。

### 也可以直接在终端安装

在项目目录运行下面这一行。它会给 Codex 和 Claude Code 安装同一份工具，随后检查本机环境。需要 Node.js 22.12+、Git 和 Python 3.11+。已有同名安装会被更新。

```sh
npx -y skills@1.12.2 add giraffe999/pogclip -a codex claude-code -y && sh .agents/skills/pogclip/pogclip --check
```

看到 `"ok": true` 就可以开始。若 AI 尚未识别新工具，在同一项目新开对话。没有转写模型也可以用 SRT 或指定时间剪辑。上面两种方式都不需要配置 MCP。

[一键导入 VS Code MCP](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522pogclip%2522%252C%2522command%2522%253A%2522npx%2522%252C%2522args%2522%253A%255B%2522-y%2522%252C%2522--ignore-scripts%2522%252C%2522--package%253Dhttps%253A%252F%252Fcodeload.github.com%252Fgiraffe999%252Fpogclip%252Ftar.gz%252Frefs%252Ftags%252Fv0.2.0%2522%252C%2522pogclip-mcp%2522%252C%2522%2524%257BworkspaceFolder%257D%2522%255D%257D) · [下载独立压缩包](https://github.com/giraffe999/pogclip/releases/latest) · [本地 MCP 说明](#可选的本地-mcp)

## 运行条件

- 已在 macOS 验证。需要 Python 3.11 以上、FFmpeg 和 FFprobe。FFmpeg 需要 libx264、AAC，烧录字幕还需要 libass 的 `ass` 滤镜。去口癖、缩短停顿和可选的 MCP 需要 Node.js 22.12 以上。
- 有 UTF-8 SRT 时无需语音模型。没有字幕时可用本机 `whisper-cli`（whisper.cpp）和已下载的 ggml 模型。中文选多语言模型，勿用文件名带 `.en` 的模型。
- 命令不会自动安装依赖或下载模型。首次准备环境可能需要联网。使用云端 AI 阅读文字稿或审片图会消耗其自身额度，并可能把这些内容交给 AI 服务。处理敏感视频时请先确认授权。

通过上面的命令安装后，进入 `.agents/skills/pogclip`。如果下载了独立包，进入解压后的 `pogclip` 目录。运行 `./pogclip --check` 检查环境，用 `./pogclip --help` 查看帮助。也可以把本目录加到当前终端的 PATH。

```sh
export PATH="$PWD:$PATH"
```

## 从视频到成片

### 1. 准备

下列命令任选一个。工作目录必须是新路径，源文件会留在原处。

```sh
./pogclip prepare interview.mp4 -o work --srt interview.srt
./pogclip prepare interview.mp4 -o work --model /path/to/ggml-small.bin --language zh
./pogclip prepare interview.mp4 -o work --no-transcribe
```

也可通过 `POGCLIP_WHISPER_MODEL` 设置模型路径。未指定时会查找 `~/.cache/whisper-cpp/` 下常用的 base、small、large-v3-turbo、base.en 模型。默认自动识别语言。

`work/source.json` 记录本机路径、源文件指纹和媒体信息。有台词时会生成带行号和原片时间的 `transcript.txt` 供选段，以及供烧录的 `transcript.srt`。本机转写还会生成 `words.json` 保存估计词时间。编辑 SRT 后以最新 SRT 为准，旧词时间自动失效。改了行数或顺序后，请按新的 SRT 顺序选段，或用新字幕重新 prepare。没有音轨或字幕时仍可按时间段剪辑。

### 2. 看原片、选段

先读文字稿。想看某一段的画面和说话节奏时，给出原片起止秒数。

```sh
./pogclip preview work --start 10 --end 16 -o work/peek
```

预览目录里有六帧拼图、对应的字幕行和时间。有音频时另存波形图。原片不变。

把 [计划示例](plan.example.json) 复制到 `work/plan.json`，根据真实内容改写。每条成片有一个标题和一个或多个选段。标题只写在清单里。以下例子先放第 8 至 9 行，再接第 2 至 6 行。

```json
{
  "clips": [
    {
      "title": "先讲结果，再讲过程",
      "segments": [
        { "fromLine": 8, "toLine": 9 },
        { "fromLine": 2, "toLine": 6 }
      ],
      "removeFillers": true,
      "shortenPauses": true,
      "framing": "fit",
      "captions": "highlight"
    },
    { "title": "第一个付费客户", "start": 63, "end": 92.5 }
  ]
}
```

- `segments` 按填写的顺序拼接。每段用 `fromLine` 和 `toLine`（从 1 开始，含首尾），或用原片秒数 `start` 和 `end`。可以混用两种选法。旧版单段写法仍然有效。
- `removeFillers` 和 `shortenPauses` 默认关闭。开启时需有音轨，字幕按时间排序且互不重叠。当前共用词表覆盖英文 um、uh、er、ah、erm、hmm。普通 SRT 只会删除整行独立标时的口癖。含多个词的句子保留原声。
- 缩短停顿依据字幕时间，选段需在文字稿覆盖范围内。超过 0.6 秒的间隔两端各留 0.125 秒。漏标的讲话也可能被当成停顿，字幕不全时请关掉。每段剪后至少保留 0.1 秒。
- `framing` 可为 `fit` 或 `crop`，优先于命令行默认值。`captions` 可为 `plain`（默认）、`highlight` 或 `none`。高亮在缺少词时间时按空格估算每个词的时间，无空格的中文句子会整行高亮。`--no-captions` 关闭整批字幕。

也可以让有本机终端权限的 AI 处理。把本目录下的 [Agent 操作说明](SKILL.md) 和视频路径交给它。

> 用 Pogclip 从 interview.mp4 选出三条独立的观点，每条 20 到 45 秒，开头要有信息量，结尾保留完整句子。先看全文，再写剪辑清单、导出并检查。不要上传原视频，不要使用付费接口。

转写和选段是两个步骤。直接执行 CLI 不会调用大模型替你决定高光。若你也不希望文字稿离开设备，请自行选段或使用本地模型。

### 3. 导出和检查

```sh
./pogclip render work work/plan.json
./pogclip inspect work/clips
```

输出为 `work/clips/01.mp4`、`02.mp4` 等文件，1080×1920，30 fps。每条有字幕的片段还会生成从零开始的 SRT。`render.json` 记录每段原片时间、删除范围、成片起点和剪后时长。源文件指纹或剪辑范围有误时，整批停止。不会覆盖旧结果。

| 选项 | 用途 |
| --- | --- |
| `--layout fit` | 默认。保留全画面，模糊背景补齐竖屏，适合已有字幕、幻灯片和多人同框。 |
| `--layout crop` | 居中裁满，适合人物居中且两侧没有重要内容的镜头。 |
| `--no-captions` | 不添加新字幕。原视频已有硬字幕时建议使用。 |
| `-o 新目录` | 给 render 或 inspect 指定其他输出位置。 |

`inspect` 在成片目录内生成 `review/report.json` 和每条成片的三帧预览图。尺寸、视频时长、音轨丢失等问题会令检查失败。音轨长度异常、切点落在字幕中间会单独警告。切过普通 SRT 时会保留整句并调整起止时间，请核对实际听到的内容。审片图用于发现裁脸、遮挡和字幕截断，检查通过不代表内容一定完整。

```sh
./pogclip render work work/plan.json --layout crop -o work/revision-2
./pogclip inspect work/revision-2
```

成功时标准输出是 JSON。参数或文件错误返回非零退出码。检查发现成片问题时仍会保留报告。

## 可选的本地 MCP

使用 VS Code 时，先打开可信的本地素材目录，点击上方的导入链接并在客户端确认。首次启动时 npx 会从 GitHub 获取指定版本的 Pogclip，并安装它的依赖。工具使用当前工作区作为项目目录。仅在可信的单文件夹工作区启用。安装过程中不需要上传视频。

其他支持本地 MCP 的客户端可以手动配置。先在解压目录中运行 `npm install --ignore-scripts` 安装依赖，在客户端添加以下配置。把两个路径换成本机绝对路径，第二个目录应只放这个项目的可信素材。

```json
{
  "mcpServers": {
    "pogclip": {
      "command": "node",
      "args": ["/path/to/pogclip/mcp.mjs", "/path/to/project"]
    }
  }
}
```

MCP 通过标准输入输出在本机运行。工具的输入输出路径以项目目录为基准，输出目录必须是新路径，父目录需已存在。转写模型可以通过启动环境的 `POGCLIP_WHISPER_MODEL` 指定。

| 工具 | 调用示例 |
| --- | --- |
| `prepare` | `{"video":"talk.mp4","srt":"talk.srt","output":"work"}` |
| `preview` | `{"workspace":"work","start":0,"end":5,"output":"peek"}` |
| `render` | `{"workspace":"work","clips":[{"title":"开场","segments":[{"start":0,"end":5}]}]}` |
| `inspect` | `{"directory":"work/clips"}` |

`preview` 会向客户端返回所选时间段的字幕行。请仅在获准时把文字稿交给 AI。文件路径检查不能替代系统沙箱。

本地版支持固定画面布局、基础字幕与原声音量。自动选段交给用户或 AI。它不会自动寻找人物、给高光打分或请求远程渲染。

## 许可证

本地发行包中的 Pogclip 代码和文档采用 [MIT 许可证](LICENSE)。允许修改、商用和再分发。分发副本或实质性部分时，请保留版权和许可声明。

随附的 Anton 字体采用 [SIL Open Font License 1.1](fonts/OFL.txt)。该包不包含 Pogclip 私有服务端代码，也不授予云端服务使用权。
