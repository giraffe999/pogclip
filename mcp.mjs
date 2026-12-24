#!/usr/bin/env node
import { execFile } from 'node:child_process';
import { mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import pkg from './package.json' with { type: 'json' };

if (!process.argv[2]) throw new Error('Supply a local project directory.');
const root = await realpath(process.argv[2]);
const cli = fileURLToPath(new URL('./pogclip', import.meta.url));
const server = new McpServer({ name: pkg.name, version: pkg.version });
const path = z.string().min(1);
const execute = promisify(execFile);
const run = (file, args) => execute('/bin/sh', [file, ...args], { cwd: root });

function inside(file) {
  const rel = relative(root, file);
  if (rel === '..' || rel.startsWith('..' + sep))
    throw new Error('Use a path inside the project directory.');
  return file;
}
async function input(file) {
  return inside(await realpath(inside(resolve(root, file))));
}
async function output(file) {
  const target = inside(resolve(root, file));
  inside(await realpath(dirname(target)));
  return ['-o', target];
}
async function workspace(folder) {
  const dir = await input(folder);
  const meta = JSON.parse(
    await readFile(await input(join(dir, 'source.json')), 'utf8')
  );
  await input(meta.source);
  for (const name of ['transcript.srt', 'words.json']) {
    try {
      await input(join(dir, name));
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
  return dir;
}

function tool(name, description, inputSchema, command) {
  server.registerTool(name, { description, inputSchema }, async (args) => {
    try {
      const { stdout } = await command(args);
      return { content: [{ type: 'text', text: stdout.trim() }] };
    } catch (error) {
      const text = error.stdout || error.stderr || error.message;
      return { isError: true, content: [{ type: 'text', text: text.trim() }] };
    }
  });
}

tool(
  'prepare',
  'Prepare a local video. Use an SRT, local Whisper, or skip transcription.',
  {
    video: path,
    output: path,
    srt: path.optional(),
    skipTranscription: z.boolean().optional(),
  },
  async (a) => {
    const args = ['prepare', await input(a.video), ...(await output(a.output))];
    if (a.srt) args.push('--srt', await input(a.srt));
    if (a.skipTranscription) args.push('--no-transcribe');
    return run(cli, args);
  }
);

tool(
  'preview',
  'Sample six frames, waveform and transcript lines in source seconds.',
  {
    workspace: path,
    start: z.number().nonnegative(),
    end: z.number().positive(),
    output: path,
  },
  async (a) =>
    run(cli, [
      'preview',
      await workspace(a.workspace),
      '--start',
      String(a.start),
      '--end',
      String(a.end),
      ...(await output(a.output)),
    ])
);

const seconds = z.strictObject({
  start: z.number().nonnegative(),
  end: z.number().positive(),
});
const lines = z.strictObject({
  fromLine: z.int().positive(),
  toLine: z.int().positive(),
});
const clip = z.strictObject({
  title: z.string().min(1),
  segments: z.array(z.union([seconds, lines])).min(1),
  framing: z.enum(['fit', 'crop']).optional(),
  captions: z.enum(['plain', 'highlight', 'none']).optional(),
  removeFillers: z.boolean().optional(),
  shortenPauses: z.boolean().optional(),
});
tool(
  'render',
  'Render local MP4s in segment order. Use source seconds or inclusive transcript line numbers.',
  {
    workspace: path,
    clips: z.array(clip).min(1),
    output: path.optional(),
  },
  async (a) => {
    const dir = await workspace(a.workspace);
    const tmp = await mkdtemp(join(tmpdir(), 'pogclip-'));
    try {
      const plan = join(tmp, 'plan.json');
      await writeFile(plan, JSON.stringify({ clips: a.clips }));
      return await run(cli, [
        'render',
        dir,
        plan,
        ...(a.output ? await output(a.output) : []),
      ]);
    } finally {
      await rm(tmp, { recursive: true, force: true });
    }
  }
);

tool(
  'inspect',
  'Check a local render and create review sheets.',
  {
    directory: path,
    output: path.optional(),
  },
  async (a) => {
    const dir = await input(a.directory);
    const manifest = JSON.parse(
      await readFile(await input(join(dir, 'render.json')), 'utf8')
    );
    for (let i = 1; i <= manifest.clips.length; i++) {
      await input(join(dir, String(i).padStart(2, '0') + '.mp4'));
    }
    return run(cli, [
      'inspect',
      dir,
      ...(a.output ? await output(a.output) : []),
    ]);
  }
);
await server.connect(new StdioServerTransport());
