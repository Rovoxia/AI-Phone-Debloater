/**
 * WebADB & Local Bridge Client for AI-Phone-Debloater WebApp Workspace
 * ====================================================================
 * Dual-Mode Android ADB Connector:
 * 1. WebAdbClient: Direct in-browser WebUSB client via @yume-chan/adb.
 * 2. LocalBridgeClient: HTTP client connecting to local bridge_server.py (127.0.0.1:53123).
 *    Its code is in ./bridge-client.ts.
 */

import { Adb, AdbDaemonTransport } from '@yume-chan/adb';
import { AdbDaemonWebUsbDevice, AdbDaemonWebUsbDeviceManager } from '@yume-chan/adb-daemon-webusb';
import AdbWebCredentialStore from '@yume-chan/adb-credential-web';
import rulesData from '../data/rules-dataset.json';
import { IN_USE_SCRIPT, NO_PACKAGES, PM_FAILED, isPackageName, parseInUse, pmSucceeded, stopReason, type ShellResult } from './guards';

// The page and ./bridge-session.ts import the names of both clients from this file.
export * from './bridge-client';

export interface DeviceInfo {
  serial: string;
  manufacturer: string;
  model: string;
  androidVersion: string;
  sdkVersion?: string;
  /** The phone's own serial number, as the bridge read it when the phone was opened. Never over WebUSB. */
  hardwareSerial?: string;
  connectionType: 'webusb' | 'bridge';
}

export interface ExecutionResult {
  package: string;
  /** 'not_attempted': the run stopped before it was done with this package. */
  status: 'success' | 'failed' | 'skipped_protected' | 'not_attempted';
  output: string;
}

/** What a run over several packages returns, from either client. */
export interface BatchResult {
  results: ExecutionResult[];
  /** Why the run ended before its last package, as a sentence for the user. '' when it did not. */
  stopped: string;
}

/**
 * Inviolable Tier 4 core OS packages, derived from the generated dataset
 * (cli/rules/critical-do-not-touch.json) so it cannot drift from the CLI's list.
 */
export const CRITICAL_PACKAGES: Set<string> = new Set(
  rulesData.rules.filter((rule) => rule.tier === 4).map((rule) => rule.package)
);

// The guards of cli/src/safety.py, which the bridge applies on its side. The WebUSB client applies
// them here, with the same texts, so a run is refused the same things whichever way it travels.
export const NOT_SYSTEM_APP =
  'Not a system app: an uninstall could not be undone by restore. Disable (freeze) it, or uninstall it on the phone.';
export const NO_INSTALL_EXISTING =
  'This Android release cannot put an uninstalled app back (install-existing came with Android 8). Disable (freeze) it instead.';
/**
 * True for a phone that reports an SDK level below 26: Android 7.1 or older, which has no
 * install-existing. An SDK level that was not read names no release.
 */
export const noInstallExisting = (device: DeviceInfo | null): boolean => Number(device?.sdkVersion || NaN) < 26;

/**
 * Direct in-browser WebUSB ADB Client (Chrome, Edge, Brave, Opera)
 */
export class WebAdbClient {
  private adb: Adb | null = null;
  private currentDevice: DeviceInfo | null = null;

  /** Called when the connection is lost without disconnect() being called (cable unplugged). */
  public onDisconnect: (() => void) | null = null;

  public static isSupported(): boolean {
    return typeof navigator !== 'undefined' && 'usb' in navigator;
  }

  public isConnected(): boolean {
    return this.adb !== null;
  }

  /**
   * Opens the phone chosen in the browser's USB picker. `onChosen` gets its USB manufacturer name
   * as soon as it is chosen, before the phone has allowed this computer.
   */
  public async connect(onChosen?: (manufacturer: string) => void): Promise<DeviceInfo> {
    const manager = AdbDaemonWebUsbDeviceManager.BROWSER;
    if (!manager) {
      throw new Error(
        'WebUSB is not supported in this browser. Please use Chrome, Edge, Brave, Opera, or connect via our Local ADB Bridge.'
      );
    }

    // Triggers native browser USB device selector dialog
    const usbDevice = await manager.requestDevice();
    if (!usbDevice) {
      throw new Error('No device was selected in the USB picker.');
    }
    onChosen?.(usbDevice.raw.manufacturerName ?? '');
    return this.open(usbDevice);
  }

  /**
   * Opens the phone with this serial again without the picker. That works while it is plugged in
   * and the browser still holds the permission the picker gave for it. null: it is not there.
   */
  public async reconnect(serial: string): Promise<DeviceInfo | null> {
    const found = await AdbDaemonWebUsbDeviceManager.BROWSER?.getDevices({ filters: [{ serialNumber: serial }] });
    return found?.length ? this.open(found[0]) : null;
  }

  /** The adb handshake with a USB device, then the phone's properties. */
  private async open(usbDevice: AdbDaemonWebUsbDevice): Promise<DeviceInfo> {
    let transport: AdbDaemonTransport;
    try {
      const connection = await usbDevice.connect();
      transport = await AdbDaemonTransport.authenticate({
        serial: usbDevice.serial,
        connection,
        credentialStore: new AdbWebCredentialStore(),
      });
    } catch (err) {
      // Release the interface so the next attempt, or desktop adb, can claim it.
      await usbDevice.raw.close().catch(() => {});
      if (err instanceof AdbDaemonWebUsbDevice.DeviceBusyError) {
        throw new Error(
          'The phone is in use by another program, usually the adb server on this computer. Run `adb kill-server` and try again, or connect through the Local Bridge instead.'
        );
      }
      throw err;
    }

    const adb = new Adb(transport);
    this.adb = adb;
    // Settles on unplug as well as on close(). disconnect() clears this.adb first,
    // so only an unexpected loss reaches onDisconnect.
    const lost = () => {
      if (this.adb !== adb) return;
      this.adb = null;
      this.currentDevice = null;
      this.onDisconnect?.();
    };
    adb.disconnected.then(lost, lost);

    // Retrieve device properties
    let manufacturer = 'Android';
    let model = 'Device';
    let androidVersion = 'Unknown';
    let sdkVersion = '';

    try {
      manufacturer = (await this.getProp('ro.product.manufacturer')) || 'Android';
      model = (await this.getProp('ro.product.model')) || 'Device';
      androidVersion = (await this.getProp('ro.build.version.release')) || 'Unknown';
      sdkVersion = (await this.getProp('ro.build.version.sdk')) || '';
    } catch {
      // Fallback if getProp fails
    }

    this.currentDevice = {
      serial: usbDevice.serial,
      manufacturer,
      model,
      androidVersion,
      sdkVersion,
      connectionType: 'webusb',
    };

    return this.currentDevice;
  }

  public async disconnect(): Promise<void> {
    const adb = this.adb;
    this.adb = null;
    this.currentDevice = null;
    try {
      await adb?.close();
    } catch {
      // Ignore close errors
    }
  }

  /**
   * `work` on the open connection, ended with an error when the connection ends. Without that, a
   * command the phone has not begun to answer by then would never settle (the adb library drops
   * it without a word), and one it was answering would end as if the phone had printed nothing.
   */
  private async alive<T>(work: (adb: Adb) => Promise<T>): Promise<T> {
    const adb = this.adb;
    const gone = (): never => {
      throw new Error('The phone is not connected.');
    };
    return adb ? Promise.race([work(adb), adb.disconnected.then(gone, gone)]) : gone();
  }

  public getProp(key: string): Promise<string> {
    return this.alive(async (adb) => (await adb.getProp(key)).trim());
  }

  private run(command: string): Promise<ShellResult> {
    return this.alive(async (adb) => {
      const shell = adb.subprocess.shellProtocol;
      if (shell) {
        const res = await shell.spawnWaitText(command);
        return { output: (res.stdout || res.stderr || '').trim(), exitCode: res.exitCode };
      }
      return { output: (await adb.subprocess.noneProtocol.spawnWaitText(command)).trim(), exitCode: null };
    });
  }

  private async pmList(command: string): Promise<string[]> {
    const { output, exitCode } = await this.run(command);
    // Only pm's own lines, as the engine and the bridge read them: a line of an error text is no package.
    const packages = [...output.matchAll(/^\s*package:([a-zA-Z0-9._]+)\s*$/gm)].map((line) => line[1]);
    // A command that failed, or pm's failure text without one package (pm prints some errors with
    // exit code 0): no list of no packages. A warning alone, as an old linker prints, is no failure.
    if (exitCode || (packages.length === 0 && PM_FAILED.test(output))) throw new Error(NO_PACKAGES);
    return packages;
  }

  /**
   * Every package known for user 0, including ones uninstalled for that user (-u). Never empty: a
   * phone that lists no package could not say. The bridge's snapshot treats an empty list as a
   * failure for the same reason.
   */
  public async listPackages(): Promise<string[]> {
    const packages = await this.pmList('pm list packages -u --user 0');
    if (packages.length === 0) throw new Error(NO_PACKAGES);
    return packages;
  }

  /** Packages currently installed for user 0. Anything in listPackages() but not here is uninstalled. */
  public listInstalledPackages(): Promise<string[]> {
    return this.pmList('pm list packages --user 0').catch(() => []);
  }

  /** Throws when the phone does not answer: read as an empty list, that would say that no package is disabled. */
  public listDisabledPackages(): Promise<string[]> {
    return this.pmList('pm list packages -d --user 0');
  }

  /** The system apps (`pm list packages -s`), uninstalled ones included. Empty when the phone could not tell. */
  public listSystemPackages(): Promise<string[]> {
    return this.pmList('pm list packages -s -u --user 0').catch(() => []);
  }

  /**
   * Changes the phone, one package after the other, under the bridge's rules: nothing in use as
   * the home screen, keyboard, phone app or SMS app is turned off, only a system app is
   * uninstalled (restore could not bring another one back) and none on a release before
   * Android 8.0 (it has no install-existing), and the run stops when going on
   * cannot work or when `signal` aborts. The packages after that point are 'not_attempted'.
   * A name that isPackageName() refuses gets no command: its result is 'failed'.
   * Throws before any package is touched when the phone does not say which apps are in use or,
   * for an uninstall, which apps are system apps.
   * `onProgress` is called before each package that is sent to the phone, with its place in
   * `packages`, counted from 1. `leaveOff` names the packages that 'enable' puts back for user 0
   * without enabling them: the ones that were disabled before the snapshot that is restored. A
   * release without install-existing has no command for such a package: the caller leaves it out.
   */
  public async execute(
    action: 'disable' | 'uninstall' | 'enable',
    packages: string[],
    signal?: AbortSignal,
    onProgress?: (place: number) => void,
    leaveOff: ReadonlySet<string> = new Set()
  ): Promise<BatchResult> {
    let inUse: Map<string, string> | null = new Map();
    let system: Set<string> | null = null;
    const tooOld = action === 'uninstall' && noInstallExisting(this.currentDevice);
    // A shell call that fails is no answer either.
    if (action !== 'enable') {
      inUse = await this.run(IN_USE_SCRIPT).then((res) => parseInUse(res.output), () => null);
      if (!inUse) {
        throw new Error('Could not ask the phone which apps are in use (home screen, keyboard, phone app, SMS app). Nothing was changed.');
      }
      if (action === 'uninstall') {
        system = new Set(await this.listSystemPackages());
        if (system.size === 0) throw new Error('Nothing was changed: the phone did not say which apps are system apps.');
      }
    }
    const results: ExecutionResult[] = [];
    let stopped = '';
    for (const pkg of packages) {
      // The last check before the phone's shell, as the engine and the bridge have one of their
      // own. The bridge answers the same for such a name, and the run goes on.
      if (!isPackageName(pkg)) {
        results.push({ package: String(pkg), status: 'failed', output: 'invalid package name' });
        continue;
      }
      const role = inUse.get(pkg);
      const reason = role
        ? `In use as the phone's ${role}.`
        : system && !system.has(pkg)
          ? NOT_SYSTEM_APP
          : tooOld
            ? NO_INSTALL_EXISTING
            : '';
      if (reason) {
        results.push({ package: pkg, status: 'skipped_protected', output: reason });
      } else if (stopped || signal?.aborted) {
        // Stop is asked between two packages only: the one in progress is always finished. It
        // counts where it leaves a package out, not before one that is skipped anyway.
        stopped ||= 'You stopped the run.';
        results.push({ package: pkg, status: 'not_attempted', output: 'Not attempted: the run stopped.' });
      } else {
        onProgress?.(results.length + 1);
        // Read before the command: one that could not start has changed nothing.
        const open = this.adb !== null;
        try {
          const result = await this.executeOne(action, pkg, !leaveOff.has(pkg));
          results.push(result);
          // Going on cannot work when the phone refuses every uninstall of a system app.
          if (result.status === 'failed') stopped = stopReason(result.output, true);
        } catch (err) {
          // Nor when a command gets no answer: it could not be sent, or the connection ended
          // first. The phone may have carried it out all the same, so the result says so.
          const why = err instanceof Error ? err.message : String(err);
          results.push({
            package: pkg,
            status: 'failed',
            output: open ? `No answer from the phone (${why.replace(/\.$/, '')}). It may or may not have been changed.` : why,
          });
          stopped = stopReason('', false);
        }
      }
    }
    return { results, stopped };
  }

  /** One package. Throws when a command gets no answer from the phone. `enable` false: 'enable' only puts the package back. */
  private async executeOne(
    action: 'disable' | 'uninstall' | 'enable',
    pkg: string,
    enable: boolean
  ): Promise<ExecutionResult> {
    if ((action === 'disable' || action === 'uninstall') && CRITICAL_PACKAGES.has(pkg)) {
      return {
        package: pkg,
        status: 'skipped_protected',
        output: `BLOCKED: Inviolable Tier 4 critical package (${pkg}). Protection invariant enforced.`,
      };
    }

    if (action === 'enable') {
      // Same order as the CLI's restore_package: put the package back for user 0, then
      // enable it. `pm enable` alone does not bring back a package uninstalled for the user.
      // A release without install-existing gets the second command only: no uninstall is run there.
      const steps: ShellResult[] = [];
      if (!noInstallExisting(this.currentDevice)) steps.push(await this.run(`cmd package install-existing --user 0 ${pkg}`));
      if (enable) steps.push(await this.run(`pm enable --user 0 ${pkg}`));
      return {
        package: pkg,
        status: steps.every((step) => pmSucceeded(step, pkg)) ? 'success' : 'failed',
        output: steps.map((step) => step.output).join('\n').trim(),
      };
    }

    const res = await this.run(
      action === 'disable' ? `pm disable-user --user 0 ${pkg}` : `pm uninstall -k --user 0 ${pkg}`
    );
    return {
      package: pkg,
      status: pmSucceeded(res, pkg) ? 'success' : 'failed',
      output: res.output,
    };
  }
}

/**
 * Snapshot representation for state backup and rollbacks
 */
export interface DebloatSnapshot {
  id: string;
  timestamp: string;
  model: string;
  manufacturer: string;
  serial: string;
  /** The phone's own serial number, when it was known: by it ownSnapshot() of ./guards.ts knows the phone. */
  hardwareSerial?: string;
  // The page saves no snapshot before a Restore now. 'enable' is found in snapshots that older
  // versions stored and in imported files.
  action: 'disable' | 'uninstall' | 'enable';
  // Always 'apply' now. 'dry-run' is only found in snapshots stored by older versions.
  mode: 'dry-run' | 'apply';
  packages: string[];
  disabledPackagesBefore: string[];
  results?: ExecutionResult[];
}

/**
 * The content of a snapshot file in this app's shape, for the import. The command-line tool and
 * the bridge write the phone under `device` and each package as an object with its state before
 * the change; this app lists names, and the ones that were already disabled apart. A file that
 * is already in this app's shape is returned as it is, and null means no snapshot at all. Throws
 * for a snapshot of an Android user other than 0: this app works on user 0 only.
 */
export function toWebSnapshot(file: any): Partial<DebloatSnapshot> | null {
  if (!Array.isArray(file?.packages)) return null;
  // The bridge writes no `user`: its snapshots are of user 0.
  if (String(file.user ?? 0) !== '0') {
    throw new Error(
      `Nothing was imported. That snapshot is for Android user ${file.user}, and this app works on user 0 only. Restore it with the command-line tool.`
    );
  }
  const entries: any[] = file.packages.filter((entry: any) => typeof entry?.name === 'string');
  if (entries.length === 0) return file;
  // A scan export of the command-line tool lists every package of the phone in the same shape and
  // records no change. It has no `created_at`, which every snapshot file carries.
  if (typeof file.created_at !== 'string') return null;
  return {
    timestamp: file.created_at,
    model: file.device?.model,
    manufacturer: file.device?.manufacturer,
    serial: file.device?.serial,
    hardwareSerial: file.device?.hardware_serial,
    action: file.action,
    // A package that was not installed for the user before the change is not put back.
    packages: entries.filter((entry) => entry.installed_user0 !== false).map((entry) => entry.name),
    disabledPackagesBefore: entries.filter((entry) => entry.enabled === false).map((entry) => entry.name),
  };
}

const STORAGE_KEY = 'ai_phone_debloater_snapshots_v1';

export function getLocalSnapshots(): DebloatSnapshot[] {
  if (typeof window === 'undefined') return [];
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
    return Array.isArray(parsed) ? parsed.filter((s) => s && Array.isArray(s.packages)) : [];
  } catch {
    return [];
  }
}

/** Adds the snapshot, or replaces the stored one with the same id. False when it could not be written. */
export function saveLocalSnapshot(snapshot: DebloatSnapshot): boolean {
  if (typeof window === 'undefined') return false;
  try {
    const current = getLocalSnapshots();
    const updated = [snapshot, ...current.filter((s) => s.id !== snapshot.id)].slice(0, 50);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
    return true;
  } catch {
    // Storage quota exceeded or storage blocked
    return false;
  }
}

export function deleteLocalSnapshot(id: string): void {
  if (typeof window === 'undefined') return;
  try {
    const current = getLocalSnapshots();
    const updated = current.filter((s) => s.id !== id);
    localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
  } catch {
    // Ignore
  }
}

export function downloadFile(filename: string, content: string, type: string): void {
  if (typeof window === 'undefined') return;
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function exportSnapshotFile(snapshot: DebloatSnapshot): void {
  downloadFile(
    `snapshot_${snapshot.model.replace(/[^a-zA-Z0-9_-]/g, '_')}_${snapshot.timestamp}.json`,
    JSON.stringify(snapshot, null, 2),
    'application/json'
  );
}
