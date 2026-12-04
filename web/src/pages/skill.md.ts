/**
 * /skill.md: the master prompt as an installable agent skill, built from the same file as
 * /prompt.md. A skill is a Markdown file that opens with a YAML front matter block (name and
 * description); the prompt follows it unchanged. To install it, save it as
 * ai-phone-debloater/SKILL.md in the agent's skills folder.
 */
import type { APIRoute } from 'astro';
import { markdownResponse, readMasterPrompt } from './prompt.md.ts';

export const prerender = true;

// `name` is the folder name the skill is installed under. Both values are plain YAML scalars:
// keep each on one line, and keep ": " and " #" out of the description.
const FRONT_MATTER = `---
name: ai-phone-debloater
description: Removes preinstalled bloatware from the user's own Android phone over ADB, without root, with AI Phone Debloater. Scans the phone, takes each package's safety tier from the project's rules, shows a plan and changes nothing until the user replies PROCEED, then disables or uninstalls the approved packages after saving a restore snapshot. Use when the user asks to debloat or clean up an Android phone, to remove preinstalled, carrier or OEM apps, or to undo such a change.
---

`;

export const GET: APIRoute = async () => markdownResponse(FRONT_MATTER + readMasterPrompt());
