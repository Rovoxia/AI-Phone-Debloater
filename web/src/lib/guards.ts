/**
 * The rules of cli/src/safety.py that the WebUSB client (./webadb.ts) applies itself: how the phone
 * is asked which apps are in use and how its answer is read, whether a pm command worked, and when
 * a run must end early. The command-line tool and the bridge apply the Python original. The two
 * rules at the end of the file have no original there: what a package name is, and whether a
 * snapshot is of the open phone.
 *
 * web/tests/guards.test.ts runs this file in Node as it is: the rules of safety.py on the cases of
 * cli/tests/safety_cases.json, which the Python side answers too, and the two others on cases of
 * its own. So this file imports nothing and holds only TypeScript that Node can strip: no enum, no
 * namespace, no parameter property.
 */

// The apps a phone cannot be used without, asked from the phone in one shell call, so a launcher or
// keyboard the user installed is covered as well as the stock one. Each entry is a role and its query.
const IN_USE_QUERIES = [
  ['home screen', 'cmd package resolve-activity --brief --user 0 -a android.intent.action.MAIN -c android.intent.category.HOME'],
  ['keyboard', 'settings --user 0 get secure default_input_method'],
  ['phone app', 'telecom get-default-dialer'],
  ['SMS app', 'settings --user 0 get secure sms_default_application'],
];
// A marker before each query and one after the last, so an answer that was cut off shows.
export const IN_USE_SCRIPT =
  IN_USE_QUERIES.map(([, query], index) => `echo @${index}; ${query} 2>&1`).join('; ') + `; echo @${IN_USE_QUERIES.length}`;

/**
 * What IN_USE_SCRIPT printed, as package -> role. null when the caller must change nothing: the
 * output lacks the line of the last marker (the phone gave no answer, or one that was cut off),
 * or it names no app for any role, which no phone in use does, so all four queries failed.
 * One query that failed or printed nothing useful protects nothing for its role. Every word that
 * looks like a package ("pkg" or "pkg/component") counts: a word that is no package on this phone
 * can never match a run.
 * ponytail: such a word in an error text (a Java class name, a permission) counts as an app too,
 * so four failed queries of which one prints it pass as an answer, and then only the Tier 4 list
 * applies. Counting only the names that `pm list packages` gives would close it.
 */
export function parseInUse(output: string): Map<string, string> | null {
  const found = new Map<string, string>();
  let complete = false;
  let role: string | undefined;
  for (const line of output.split('\n')) {
    const marker = /^@(\d+)$/.exec(line.trim());
    if (marker) {
      const index = Number(marker[1]);
      // The text, not the number: the script prints "@4", so "@04" is not its last line.
      complete ||= marker[1] === String(IN_USE_QUERIES.length);
      role = IN_USE_QUERIES[index]?.[0];
    } else if (role) {
      for (const word of line.split(/\s+/)) {
        const name = word.split('/', 1)[0];
        if (/^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$/.test(name) && !found.has(name)) found.set(name, role);
      }
    }
  }
  return complete && found.size > 0 ? found : null;
}

export interface ShellResult {
  output: string;
  /** null when the device lacks the shell protocol (Android < 7) and reports no exit code. */
  exitCode: number | null;
}

/** pm's own failure text. The words are wider than in cli/src/safety.py: "fail" and "error" in any word. */
export const PM_FAILED = /fail|error|exception|unknown package|not installed for/i;

/**
 * The rule of pm_succeeded in cli/src/safety.py: the exit code decides, then pm's own failure text.
 * Without an exit code, empty output is a failure because pm always prints on success.
 */
export function pmSucceeded(res: ShellResult, pkg: string): boolean {
  if (res.exitCode === null ? res.output === '' : res.exitCode !== 0) return false;
  return !PM_FAILED.test(res.output.replaceAll(pkg, ''));
}

const UNINSTALL_REFUSED =
  'This phone does not let adb uninstall system apps (reported for Android 17). Disable (freeze) them instead.';

/**
 * The rule of stop_reason in cli/src/safety.py: why the rest of a run cannot work after a package
 * that failed, or '' to go on. `output` is what the phone printed for that package, and `reachable`
 * says whether it answered at all. The output decides first: a refusal is the reason also when the
 * phone is gone.
 */
export function stopReason(output: string, reachable: boolean): string {
  if (/only root can delete system app/i.test(output)) return UNINSTALL_REFUSED;
  return reachable ? '' : 'The phone is no longer reachable.';
}

// Neither client takes an empty package list for an answer: see WebAdbClient.listPackages(). The
// sentence is here because both show it: the WebUSB client and the bridge's (./bridge-client.ts).
export const NO_PACKAGES = 'The phone did not list its packages. If it was just restarted, wait until it has started.';

/**
 * Whether `name` may go into a shell command as a package name: text of letters, digits, dots and
 * underscores, which is the bridge's rule (PACKAGE_RE in cli/src/bridge_server.py). The WebUSB
 * client puts a name into its commands as it is, so it sends nothing for a value that fails here.
 * A value that is no text fails: a bare RegExp test would take it as its text.
 */
export function isPackageName(name: unknown): name is string {
  return typeof name === 'string' && /^[a-zA-Z0-9._]+$/.test(name);
}

/** What ownSnapshot() compares. A snapshot and the open phone both have these. */
export interface PhoneId {
  /** adb's name for the phone: a USB serial number, a network address or an emulator name. */
  serial: string;
  model: string;
  /** The phone's own serial number as the bridge read it. Absent or '' when it read none. */
  hardwareSerial?: string;
}

/**
 * Whether a snapshot is of the open phone (`own`), and the two serials that decided it: `theirs`
 * is the snapshot's and `mine` the open phone's. The question before a Restore shows them when the
 * snapshot is not the phone's own.
 * When both have a hardware serial, those must be equal, and the models too: a phone keeps its
 * hardware serial on a cable and over Wi-Fi, where adb's serial is an address that the next phone
 * can get, and phones of two models can report one serial number.
 * In every other case adb's serials decide alone, as they did before the bridge read a hardware
 * serial. A snapshot of an older version has none, nor has one taken over WebUSB or a phone that
 * names no serial number. An emulator (`emulator`: the bridge lists the open phone as one) has
 * one that other emulators of its image can share, so there it does not count.
 * The command-line tool has a rule of its own for its snapshot files: _own_snapshot() in
 * cli/src/debloat_engine.py.
 */
export function ownSnapshot(
  snapshot: PhoneId,
  open: PhoneId,
  emulator: boolean
): { own: boolean; theirs: string; mine: string } {
  const theirs = snapshot.hardwareSerial;
  const mine = open.hardwareSerial;
  if (theirs && mine && !emulator) return { own: theirs === mine && snapshot.model === open.model, theirs, mine };
  return { own: snapshot.serial === open.serial, theirs: snapshot.serial, mine: open.serial };
}
