/**
 * The FAQ: the single source for the visible list on the home page and for its FAQPage JSON-LD.
 *
 * Render `answerHtml` in the page and pass FAQ straight to faqNode() from src/lib/seo.ts, which
 * reads `question` and `answer`. `answer` is `answerHtml` with the tags removed, so the two can
 * never drift apart.
 *
 * Writing rules for answers:
 * - Answer first, and name the product in the first sentence, so the answer stands alone when an
 *   answer engine quotes it.
 * - Only what the code does. No performance figures, no warranty or banking-app promises, no
 *   claims about other tools.
 * - Counts come from the dataset through tiers.ts. So does a rule that an answer names: OTA_RULE,
 *   or namedRule() for another one, which stops the build when that rule changes tier.
 * - Inline tags only: <code>, <strong>, <em>, <a href>. No block elements.
 */
import { OTA_RULE, RULE_STATS, TIERS, namedRule } from './tiers';

export interface FaqItem {
  /** Stable anchor: the item renders as <details id={id}>, linkable as /#<id>. */
  id: string;
  question: string;
  /** Trusted static markup for the page (set:html). */
  answerHtml: string;
  /** Plain text for JSON-LD. Derived from answerHtml. */
  answer: string;
}

function toText(html: string): string {
  return html
    .replace(/<[^>]+>/g, '')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, '&')
    .replace(/\s+/g, ' ')
    .trim();
}

function item(id: string, question: string, answerHtml: string): FaqItem {
  return { id, question, answerHtml, answer: toText(answerHtml) };
}

// The Tier 2 rule whose own `breaks` sentence says that update notices stop with it (OTA answer).
const MOTOROLA_NOTICES = namedRule('com.motorola.ccc.notification', 2);

const tierSentence = TIERS.map((t) =>
  t.removable
    ? `<strong>${t.label} (${t.name})</strong> has ${t.count} ${t.count === 1 ? 'rule' : 'rules'}. ${t.description}`
    : `<strong>${t.label} (${t.name})</strong> protects ${t.count} packages. ${t.description}`,
).join(' ');

export const FAQ: FaqItem[] = [
  item(
    'root',
    'Do I need root access to debloat my phone?',
    "No. AI Phone Debloater does not need root or an unlocked bootloader. It uses standard ADB package-manager commands (<code>pm disable-user</code> and <code>pm uninstall -k</code>) that change an app's state for one Android user profile, user 0 by default, and it never writes to the system partition. If a phone refuses to uninstall system apps over ADB, which is reported for Android 17, the run stops and the tool says to disable them instead.",
  ),
  item(
    'backup',
    'What should I back up before debloating, and how do I stay safe?',
    `AI Phone Debloater by default saves a snapshot of package states before it disables or uninstalls anything, and it refuses to touch ${RULE_STATS.critical} critical system packages. It also skips the app in use as the phone's home screen, keyboard, phone app or SMS app; that check is not yet confirmed on a real phone. A snapshot records which packages were installed and enabled, not your files, so back up photos and other important data first. Start with Tier 1, and in the CLI run <code>--dry-run</code> to preview a plan before you apply it.`,
  ),
  item(
    'restore-apps',
    'Can I restore an app after removing it?',
    'Yes. AI Phone Debloater by default writes a snapshot before every disable or uninstall, and the CLI restores it with <code>--restore</code>, or brings one package back with <code>--restore --package &lt;package&gt;</code>. A single app can also be brought back over ADB: <code>adb shell cmd package install-existing --user 0 &lt;package&gt;</code> for an uninstalled app, or <code>adb shell pm enable --user 0 &lt;package&gt;</code> for a disabled one. System apps stay on the read-only system image; they are only removed for the user profile. The tool refuses to uninstall any other package, because it could not be brought back; such a package can still be disabled.',
  ),
  item(
    'benefits',
    'What are the benefits of debloating an Android phone?',
    'Disabling preinstalled apps stops their background services, which frees memory and reduces background battery and data use. It also turns off the OEM and carrier advertising and telemetry services that the rules cover. The gain depends on the phone and on what was running; AI Phone Debloater does not publish measurements.',
  ),
  item(
    'comparison',
    'What does AI Phone Debloater do that a manual ADB debloat does not?',
    `AI Phone Debloater looks up every installed package in a curated set of ${RULE_STATS.total} rules: ${RULE_STATS.removable} removal rules in three safety tiers and ${RULE_STATS.critical} critical system packages that it refuses to touch. By default it saves a restore snapshot before each disable or uninstall, and it runs three ways: a Python CLI, a web app in the browser, and a prompt for AI coding agents. It is free, MIT-licensed and needs no root.`,
  ),
  item(
    'ota',
    'Will debloating affect OTA system updates?',
    `No, with one exception. AI Phone Debloater changes package state for a user profile and never modifies the read-only system partition, so official over-the-air updates keep downloading and installing. The exception is one Tier 3 rule, the Transsion OTA updater (<code>${OTA_RULE.package}</code>) on Tecno, Infinix and itel phones: disabling it stops system updates until you enable it again. Notices are another matter: the Tier 2 rule ${MOTOROLA_NOTICES.name} switches off Motorola's own notices, which include its notifications about software updates.`,
  ),
  item(
    'after-update',
    'Do removed apps come back after a system update?',
    'Some can. A system update can switch some packages back on, and AI Phone Debloater does not watch for updates or apply anything again by itself. After an update, preview your tier again in the CLI with <code>--dry-run</code>: the plan lists the packages of that tier that are enabled now. The web app lists them again under <strong>Bloat found</strong>.',
  ),
  item(
    'safety-tiers',
    'What are the package safety tiers?',
    `AI Phone Debloater sorts every rule into four safety tiers. ${tierSentence}`,
  ),
  item(
    'adb-setup',
    'How do I enable USB debugging (ADB) on my Android phone?',
    'To use AI Phone Debloater, turn on USB debugging. Open <strong>Settings &gt; About phone</strong> and tap <strong>Build number</strong> seven times to unlock Developer options (on Xiaomi phones, tap the MIUI or OS version instead). Then open <strong>Developer options</strong>, turn on <strong>USB debugging</strong>, connect the phone by USB and accept the &quot;Allow USB debugging&quot; prompt. On Xiaomi phones also turn on <em>Install via USB</em> and <em>USB debugging (Security settings)</em>. When the work is done, the phone has been restarted and everything works, you can turn USB debugging off again; a later restore needs it on again.',
  ),
  item(
    'phone-not-found',
    'What can I do when my phone is not found?',
    'When the AI Phone Debloater CLI finds no phone, check the cable, the phone and the prompt: use a USB data cable and not a charge-only one, unlock the phone, make sure that <a href="#adb-setup">USB debugging</a> is on, and accept the &quot;Allow USB debugging&quot; prompt. Then run the connection check of the CLI, with <code>--diagnostics</code> or with <strong>Connection diagnostics</strong> in its menu. It inspects ADB, USB and the network and prints what it found. For the <a href="/app">web app</a>: if adb is already running on the computer, it holds the USB connection. Stop it with <code>adb kill-server</code>, or use the local bridge.',
  ),
  item(
    'android-versions',
    'Which Android versions does AI Phone Debloater work on?',
    'AI Phone Debloater needs USB debugging, and the project does not publish a list of tested Android versions. On Android 7.1 or older the tool uninstalls nothing, because an uninstall could not be undone there; it can still disable apps. Wireless debugging and QR-code pairing need Android 11 or newer. If a phone refuses to uninstall system apps over ADB, which is reported for Android 17, the run stops and the tool says to disable them instead.',
  ),
  item(
    'oem-rules',
    'How do the OEM debloat rules work across phone brands?',
    `The AI Phone Debloater CLI reads the phone's manufacturer over ADB (<code>ro.product.manufacturer</code>) and loads the universal rules plus the rule files that name that brand. A brand without a rule file gets the universal rules only, and so does a phone that reports no manufacturer. The CLI prints a warning in both cases. Its flag <code>--manufacturer</code> sets the brand by hand, for example <code>--manufacturer samsung</code>. The web app checks each package against the whole rule set instead. The rules cover Samsung, Xiaomi, Google Pixel, OnePlus, Oppo, Realme, Vivo, Motorola, Huawei and Transsion (Tecno, Infinix, itel). Every rule is listed in the <a href="/oems">package list by OEM</a>.`,
  ),
  item(
    'browser',
    'Can I debloat my phone from the browser?',
    `Yes. The AI Phone Debloater <a href="/app">web app</a> connects to the phone over WebUSB in a Chromium browser such as Chrome or Edge, or through the local bridge in any browser. Its table opens on <strong>Bloat found</strong>, the packages with a Tier 1 to 3 rule that are still enabled, or on <strong>All</strong> when the phone cannot say which packages are installed. In the table, <strong>Freeze</strong> (disable), <strong>Uninstall</strong> and <strong>Restore</strong> each open a confirmation dialog first. Over WebUSB the page counts the packages of a run, and <strong>Stop</strong> ends the run after the package in progress. If the USB cable comes out, the page connects again when the same phone is back and reads its package lists again. The page keeps its snapshots in the browser. In the <strong>Snapshots</strong> dialog, <strong>Restore</strong> puts the packages of a snapshot back and opens no confirmation dialog; the page asks first only when it does not know the snapshot as the connected phone's: by the hardware serial and the model when the snapshot and the bridge both name a hardware serial, else by the serial number that the page shows for the connected phone. <strong>Import JSON</strong> reads snapshot files of the web app, the CLI and the bridge.`,
  ),
  item(
    'web-app-checks',
    'What does the web app check before it changes a package?',
    'Before a Freeze or an Uninstall, the AI Phone Debloater web app makes three checks. It asks the phone for its home screen, keyboard, phone app and SMS app and skips them. Without a full answer, or with an answer that names no app at all, it changes nothing. It uninstalls only system apps; any other package can be frozen. A run stops when the phone is no longer reachable or refuses to uninstall system apps, which is reported for Android 17, and the activity log lists the packages after that point as &quot;Not attempted: the run stopped.&quot; Over WebUSB the page makes these checks itself; through the local bridge the bridge makes them. Through an older bridge that does not make the in-use check, the page switches Freeze and Uninstall off and keeps Restore. Through one that cannot list the system apps, it switches Uninstall off. A note above the table says how to update the bridge. These checks are not yet confirmed on a real phone.',
  ),
];
