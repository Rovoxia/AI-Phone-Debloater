import type { APIRoute } from 'astro';
import fs from 'node:fs';
import path from 'node:path';

export const prerender = true;

/** The text of prompt/master-prompt.md, unchanged. /skill.md is built with this reader too. */
export function readMasterPrompt(): string {
  const promptPathWeb = path.resolve(process.cwd(), '..', 'prompt', 'master-prompt.md');
  const promptPathRoot = path.resolve(process.cwd(), 'prompt', 'master-prompt.md');
  const finalPath = fs.existsSync(promptPathWeb) ? promptPathWeb : promptPathRoot;
  return fs.readFileSync(finalPath, 'utf8');
}

/** A Markdown file, as /prompt.md and /skill.md send it. */
export function markdownResponse(content: string): Response {
  return new Response(content, {
    headers: {
      'Content-Type': 'text/markdown; charset=utf-8',
      'Cache-Control': 'public, max-age=3600'
    }
  });
}

export const GET: APIRoute = async () => markdownResponse(readMasterPrompt());
