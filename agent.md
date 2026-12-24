# Install Pogclip for this project

Use the user's language. This guide is for a user who asked to install Pogclip on a Mac or Linux machine. If you cannot run local commands, give them the single command below. Never request a key or upload media.

1. Work in the user's chosen project folder. Check for Node.js 22.12+ with npx, Git and Python 3.11+. Check for existing installations at `.agents/skills/pogclip` and `.claude/skills/pogclip`, including symlinks. If already installed, verify it first. Ask before replacing anything, installing missing system tools or downloading models. Don't modify global agent settings.
2. From that folder, run this project-local installation once. It installs one skill and its bundled editor for Codex and Claude Code. Use only the user's client if they ask for just one.

```sh
npx -y skills@1.12.2 add giraffe999/pogclip -a codex claude-code -y && sh .agents/skills/pogclip/pogclip --check
```

3. Inspect the exit status and JSON. If installed already, run only `sh .agents/skills/pogclip/pogclip --check`. If the check fails, report the actual missing tools, help the user resolve them and rerun the check. FFmpeg must include libx264, AAC, showwavespic and libass. On macOS with Homebrew, ffmpeg-full provides libass. Check the executable on PATH after installation.
4. `transcription: false` only affects new speech recognition. Use an existing SRT or explicit time ranges. `speechCleanup: false` only affects filler and pause cuts. Do not install MCP by default. No Pogclip account is needed.
5. Report the install location and capabilities. If the skill is not visible yet, open a new chat for the same folder. If the user also asked to edit a file, you can use the installed command immediately per its SKILL.md. Otherwise stop here. Suggest a first request, for example “Use Pogclip to preview the first 10 seconds of interview.mp4 without uploading the video.”
