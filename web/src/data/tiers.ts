/**
 * Safety tiers: the single source for tier names, descriptions and counts.
 *
 * Names match the CLI (`debloat_engine.py`: Tier 1 Safe, Tier 2 Advanced, Tier 3 Extreme,
 * Tier 4 Critical). Counts are read from rules-dataset.json and never typed. Use this module for
 * every tier label, badge, card and sentence on the site, and for any JSON-LD that names a tier.
 * A sentence that names an app or a package as an example of a tier, here or in another file,
 * takes it from namedRule(), so the build stops when the rule set no longer agrees with it.
 *
 * This file imports the full rules dataset. Server-side (frontmatter) use is free; in a client
 * <script> only import it where the dataset is bundled already (the /app script).
 */
import rulesData from './rules-dataset.json';
import { ICONS, iconSvg } from '../lib/icons';

export type TierId = 1 | 2 | 3 | 4;

/** Icon names from src/lib/icons.ts. The icon is the badge's non-colour cue. */
export type TierIcon = 'circle-check' | 'circle-alert' | 'triangle-alert' | 'lock';

export interface Tier {
  id: TierId;
  /** "Tier 1" */
  label: string;
  /** "Safe" */
  name: string;
  /** "Tier 1 · Safe" */
  title: string;
  /** CSS class for badges and accents: "tier-1" ... "tier-4". */
  className: string;
  icon: TierIcon;
  /** Number of rules in this tier, from the dataset. */
  count: number;
  /** False for Tier 4: no code path may disable or uninstall these packages. */
  removable: boolean;
  /** One short line: who the tier is for. */
  audience: string;
  /** Two or three sentences, plain text, safe to quote on its own. */
  description: string;
}

const { stats, rules } = rulesData;

/**
 * A rule that a sentence on the site names as an example of its tier. Take the app's name and
 * package from what this returns. If the rule set no longer has the package in that tier, the
 * build fails, so the sentence is rewritten instead of going stale.
 */
export function namedRule(pkg: string, tierId: TierId) {
  const rule = rules.find((r) => r.package === pkg);
  if (!rule || rule.tier !== tierId) {
    const now = rule ? `the rule set has it in Tier ${rule.tier}` : 'the rule set has no such package';
    throw new Error(
      `src/data/tiers.ts: the site names ${pkg} as an example of Tier ${tierId}, but ${now}. ` +
        'Rewrite the sentence that names it: search src/ for the package name.',
    );
  }
  return rule;
}

// The rules the tier descriptions below name, by tier.
const FACEBOOK = namedRule('com.facebook.katana', 1);
const NETFLIX = namedRule('com.netflix.mediaclient', 1);
const AMAZON_SHOPPING = namedRule('com.amazon.mShop.android.shopping', 1);
const BIXBY_VOICE = namedRule('com.samsung.android.bixby.agent', 1);
const AR_ZONE = namedRule('com.samsung.android.arzone', 1);

const SAMSUNG_WALLET = namedRule('com.samsung.android.spay', 2);
const SAMSUNG_PASS = namedRule('com.samsung.android.samsungpass', 2);
const DEX_ON_PC = namedRule('com.sec.android.app.dexonpc', 2);
const LINK_TO_WINDOWS = namedRule('com.samsung.android.mdx', 2);
const GALAXY_THEMES = namedRule('com.samsung.android.themestore', 2);
const ANDROID_AUTO = namedRule('com.google.android.projection.gearhead', 2);
const DIGITAL_WELLBEING = namedRule('com.google.android.apps.wellbeing', 2);

/** The Tier 3 rule that stops system updates. The OTA answer in faq.ts is about it. */
export const OTA_RULE = namedRule('com.transsion.otaupdate', 3);
const GALAXY_STORE = namedRule('com.sec.android.app.samsungapps', 3);
const DEVICE_HEALTH = namedRule('com.google.android.apps.turbo', 3);

// One stock app of each kind the Tier 4 description speaks of: home screen, keyboard, phone, SMS,
// contacts. The home page, the critical entry in brands.ts and the protected-list page
// (pages/oems/[brand].astro) say the same about these kinds without naming an app.
const PIXEL_LAUNCHER = namedRule('com.google.android.apps.nexuslauncher', 4);
const SAMSUNG_KEYBOARD = namedRule('com.samsung.android.honeyboard', 4);
const SAMSUNG_PHONE = namedRule('com.samsung.android.dialer', 4);
const GOOGLE_MESSAGES = namedRule('com.google.android.apps.messaging', 4);
const GOOGLE_CONTACTS = namedRule('com.google.android.contacts', 4);
// The parts of Android that the same description, and the home page, name in their own words.
const CORE_PACKAGES = [
  'android',
  'com.android.systemui',
  'com.android.phone',
  'com.android.settings',
  'com.android.packageinstaller',
  'com.google.android.gms',
];
for (const pkg of CORE_PACKAGES) namedRule(pkg, 4);

function tier(id: TierId, name: string, icon: TierIcon, count: number, audience: string, description: string): Tier {
  return {
    id,
    label: `Tier ${id}`,
    name,
    title: `Tier ${id} · ${name}`,
    className: `tier-${id}`,
    icon,
    count,
    removable: id !== 4,
    audience,
    description,
  };
}

export const TIERS: Tier[] = [
  tier(
    1,
    'Safe',
    'circle-check',
    stats.tier1Count,
    'The default. For any user.',
    `Carrier apps, preloaded partner apps such as ${FACEBOOK.name}, ${NETFLIX.name} and ${AMAZON_SHOPPING.name}, OEM ad services and telemetry, and OEM extras such as ${BIXBY_VOICE.name} and ${AR_ZONE.name}. The project classifies these as safe to disable.`,
  ),
  tier(
    2,
    'Advanced',
    'circle-alert',
    stats.tier2Count,
    'Review each one first.',
    `Optional OEM and Google features that some people use, such as ${SAMSUNG_WALLET.name}, ${SAMSUNG_PASS.name}, ${DEX_ON_PC.name}, ${LINK_TO_WINDOWS.name}, ${GALAXY_THEMES.name}, ${ANDROID_AUTO.name} and ${DIGITAL_WELLBEING.name}. The project classifies these as safe to disable if you do not use the feature.`,
  ),
  tier(
    3,
    'Extreme',
    'triangle-alert',
    stats.tier3Count,
    'Experts only.',
    `Packages whose loss also reaches people who never open them, such as the Transsion system updater (${OTA_RULE.package}, no system updates while it is off), ${GALAXY_STORE.name} on Samsung phones and ${DEVICE_HEALTH.name} on Pixel phones. Each rule says what stops working.`,
  ),
  tier(
    4,
    'Critical',
    'lock',
    stats.tier4CriticalCount,
    'Nobody. Hard-blocked.',
    `Core Android packages such as the Android framework, System UI, telephony, Settings, the package installer and Google Play services, plus time zone packages and security packages of Samsung and Xiaomi. Also stock home screen, keyboard, phone, SMS and contacts apps of several brands, for example ${PIXEL_LAUNCHER.name}, ${SAMSUNG_KEYBOARD.name}, ${SAMSUNG_PHONE.name}, ${GOOGLE_MESSAGES.name} and ${GOOGLE_CONTACTS.name}. AI Phone Debloater never disables or uninstalls them, whatever tier, flag or prompt is used.`,
  ),
];

export const TIER_BY_ID: Record<TierId, Tier> = {
  1: TIERS[0],
  2: TIERS[1],
  3: TIERS[2],
  4: TIERS[3],
};

/** Tiers 1 to 3: the ones a plan can act on. */
export const REMOVABLE_TIERS: Tier[] = TIERS.filter((t) => t.removable);

/** Tier for a rule's `tier` value. Anything that is not 1, 2 or 3 is treated as Tier 4. */
export function tierFor(value: number | null | undefined): Tier {
  return value === 1 || value === 2 || value === 3 ? TIER_BY_ID[value] : TIER_BY_ID[4];
}

/** Rule counts for copy and structured data. Read them from here, never type them. */
export const RULE_STATS = {
  /** Every rule, including the critical list. */
  total: stats.totalRules,
  /** Rules a plan can act on: tiers 1 to 3. */
  removable: stats.tier1Count + stats.tier2Count + stats.tier3Count,
  /** Protected packages: Tier 4. */
  critical: stats.tier4CriticalCount,
  tier1: stats.tier1Count,
  tier2: stats.tier2Count,
  tier3: stats.tier3Count,
} as const;

if (RULE_STATS.removable + RULE_STATS.critical !== RULE_STATS.total) {
  throw new Error('src/data/tiers.ts: tier counts in rules-dataset.json do not add up to totalRules.');
}

/* ---- Tier badge -------------------------------------------------------- */

export interface TierBadgeOptions {
  /** Show "Tier 1" only, without the name. For dense tables. */
  compact?: boolean;
  /**
   * Draw the icon as a <use> of the page's tier sprite instead of a full inline <svg>. For tables
   * with hundreds of rows. The page must render <TierSprite /> once (it calls tierSpriteHtml()).
   */
  sprite?: boolean;
}

/** id of a tier's <symbol> in the sprite written by tierSpriteHtml(). */
const spriteId = (id: TierId): string => `tier-icon-${id}`;

/**
 * The tier badge markup, as a string, for the build only: use <TierBadge tier={n} /> (it calls
 * this). A client script cannot give the string to innerHTML, because the Content-Security-Policy
 * enforces Trusted Types (astro.config.mjs). It clones a <template> that the build wrote, as
 * app.astro does.
 *
 * The text is always "Tier 1: Safe". The ": " is real text for screen readers, textContent and
 * copy/paste; it is visually hidden, and the full badge draws a middle dot in its place (CSS,
 * .tier-name::before). The compact badge hides the name as well.
 */
export function tierBadgeHtml(value: number | null | undefined, options: TierBadgeOptions = {}): string {
  const t = tierFor(value);
  const icon = options.sprite
    ? `<svg class="icon" aria-hidden="true"><use href="#${spriteId(t.id)}"/></svg>`
    : iconSvg(t.icon);
  const name = options.compact
    ? `<span class="sr-only">: ${t.name}</span>`
    : `<span class="sr-only">: </span><span class="tier-name">${t.name}</span>`;
  return `<span class="tier ${t.className}">${icon}<span>${t.label}</span>${name}</span>`;
}

/**
 * The four tier icons as <symbol>s in one hidden <svg>, for badges drawn with `sprite: true`.
 * Server-side, use <TierSprite /> once per page. The stroke styling of the <use> copies is in
 * global.css (.tier .icon).
 */
export function tierSpriteHtml(): string {
  const symbols = TIERS.map((t) => `<symbol id="${spriteId(t.id)}" viewBox="0 0 24 24">${ICONS[t.icon]}</symbol>`);
  return `<svg class="hidden" aria-hidden="true">${symbols.join('')}</svg>`;
}
