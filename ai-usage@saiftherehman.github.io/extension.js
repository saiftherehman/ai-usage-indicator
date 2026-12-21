import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import Soup from 'gi://Soup?version=3.0';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {
    STALE_SECONDS, SIGNIN_WARN_DAYS, NONE_FOUND, MARK_GUIDE,
    stateText, isShown, httpState, usageSummary, roundUsed, formatDuration,
    secondsUntil, markTone, leftTone, pace, newLevels,
} from './state.js';
import {PROVIDERS} from './providers.js';

Gio._promisify(Soup.Session.prototype, 'send_and_read_async', 'send_and_read_finish');
Gio._promisify(Gio.Subprocess.prototype, 'communicate_utf8_async', 'communicate_utf8_finish');
Gio._promisify(Gio.DataInputStream.prototype, 'read_line_async', 'read_line_finish');

const HOME = GLib.get_home_dir();
const NOTIFIED_PATH = GLib.build_filenamev([GLib.get_user_cache_dir(), 'ai-usage', 'notified.json']);
const ENV_NAMES = ['CODEX_HOME', 'GEMINI_CLI_HOME', 'XDG_CONFIG_HOME', 'GOOGLE_CLOUD_PROJECT', 'GOOGLE_CLOUD_PROJECT_ID'];
const STAR = '✱';           // heavy asterisk, the top-bar mark
const POLL_SECONDS = 300;        // background refresh every 5 minutes
const TICK_SECONDS = 60;         // keeps countdowns and "stale" dimming current
const MIN_REFETCH_SECONDS = 60;  // opening the menu refreshes if data is older than this
const PROCESS_SECONDS = 20;      // longest wait for `codex app-server` or `agy --version`
const CELLS = 10;                // battery cells, 10% each
const CELL_WIDTH = 16;           // must match .cu-cell in stylesheet.css

const OFFLINE_CODES = [
    Gio.IOErrorEnum.NETWORK_UNREACHABLE, Gio.IOErrorEnum.HOST_UNREACHABLE,
    Gio.IOErrorEnum.CONNECTION_REFUSED, Gio.IOErrorEnum.TIMED_OUT,
    Gio.IOErrorEnum.NOT_CONNECTED,
];

const decode = bytes => (bytes ? new TextDecoder().decode(bytes) : '');

function parseJson(text) {
    try {
        return JSON.parse(text);
    } catch (e) {
        return null;
    }
}

function readText(path) {
    try {
        const [, bytes] = GLib.file_get_contents(path);
        return decode(bytes);
    } catch (e) {
        return null;
    }
}

function isOfflineError(e) {
    if (e instanceof GLib.Error) {
        if (e.domain === Gio.resolver_error_quark()) return true;
        if (e.domain === Gio.io_error_quark() && OFFLINE_CODES.includes(e.code)) return true;
    }
    return !Gio.NetworkMonitor.get_default().network_available;
}

const isCancelled = e => e?.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED);

// A vertical box. GNOME 48 added St.BoxLayout's `orientation` and deprecated
// `vertical`; GNOME 45 to 47 only have `vertical`.
function vbox(params) {
    const box = new St.BoxLayout(params);
    if ('orientation' in box)
        box.orientation = Clutter.Orientation.VERTICAL;
    else
        box.vertical = true;
    return box;
}

function firstCommand(provider) {
    for (const name of provider.commands) {
        const path = GLib.find_program_in_path(name);
        if (path) return path;
    }
    return null;
}

// Stop a helper process that takes too long. Returns a function that cancels the timer.
function killAfter(proc, seconds) {
    let id = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, seconds, () => {
        id = 0;
        proc.force_exit();
        return GLib.SOURCE_REMOVE;
    });
    return () => {
        if (id) GLib.source_remove(id);
    };
}

// What providers.js may use: HTTP requests, one JSON-RPC call to a tool's
// own helper process (Codex), a tool's version, and a few environment values.
class ProviderIo {
    constructor(cancellable) {
        this._cancellable = cancellable;
        this._session = new Soup.Session({timeout: 20});
        this._versions = new Map();
        this.env = Object.fromEntries(ENV_NAMES.map(n => [n, GLib.getenv(n)]).filter(([, v]) => v));
    }

    async request({method, url, headers, body}) {
        const msg = Soup.Message.new(method, url);
        if (body !== undefined)
            msg.set_request_body_from_bytes('application/json', new GLib.Bytes(new TextEncoder().encode(JSON.stringify(body))));
        for (const [k, v] of Object.entries(headers ?? {}))
            msg.request_headers.replace(k, v);
        const bytes = await this._session.send_and_read_async(msg, GLib.PRIORITY_DEFAULT, this._cancellable);
        const status = msg.get_status();
        return {status, data: status === 200 ? parseJson(decode(bytes.get_data())) : null};
    }

    // Start `command args`, say hello, ask one question, stop it. Null when
    // the tool is missing, does not answer in time or answers with an error.
    async rpc(command, args, method) {
        const path = GLib.find_program_in_path(command);
        if (!path) return null;
        const proc = Gio.Subprocess.new([path, ...args],
            Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
        const stopTimer = killAfter(proc, PROCESS_SECONDS);
        const out = new Gio.DataInputStream({base_stream: proc.get_stdout_pipe()});
        const send = msg => proc.get_stdin_pipe().write_all(new TextEncoder().encode(`${JSON.stringify(msg)}\n`), null);
        const reply = async id => {
            for (;;) {
                const [line] = await out.read_line_async(GLib.PRIORITY_DEFAULT, this._cancellable);
                if (line === null) return null;
                const msg = parseJson(decode(line));
                if (msg?.id === id) return msg;
            }
        };
        try {
            send({method: 'initialize', id: 1, params: {clientInfo: {name: 'ai_usage_indicator', title: 'AI Usage Indicator', version: '1'}}});
            if (!(await reply(1))?.result) return null;
            send({method: 'initialized'});
            send({method, id: 2});
            return (await reply(2))?.result ?? null;
        } catch (e) {
            if (isCancelled(e)) throw e;
            return null;
        } finally {
            stopTimer();
            proc.force_exit();
        }
    }

    // A tool's version, read once per session.
    async version(command) {
        const path = GLib.find_program_in_path(command);
        if (!path) return null;
        if (!this._versions.has(path)) {
            let found = null;
            try {
                const proc = Gio.Subprocess.new([path, '--version'], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
                const stopTimer = killAfter(proc, PROCESS_SECONDS);
                const [stdout] = await proc.communicate_utf8_async(null, this._cancellable);
                stopTimer();
                found = stdout?.match(/\d+\.\d+\.\d+/)?.[0] ?? null;
            } catch (e) {
                if (isCancelled(e)) throw e;
            }
            this._versions.set(path, found);
        }
        return this._versions.get(path);
    }

    destroy() {
        this._session.abort();
    }
}

function terminalScript(name, argv, signin) {
    const cmd = argv.map(a => GLib.shell_quote(a)).join(' ');
    if (signin) {
        return `echo "Signing in to ${name}. Finish the sign-in in the browser window that opens."
echo
${cmd}
echo
echo "All done. The top bar will update in a few seconds. You can close this window."
read -r _`;
    }
    return `echo "Reconnecting ${name} for the usage indicator."
echo "When the top bar shows its numbers again, you can close this window."
echo
${cmd}`;
}

function openTerminal(script) {
    const terminals = [
        ['gnome-terminal', '--', 'bash', '-c', script],
        ['ptyxis', '--', 'bash', '-c', script],
    ];
    for (const argv of terminals) {
        if (!GLib.find_program_in_path(argv[0])) continue;
        try {
            GLib.spawn_async(null, argv, null, GLib.SpawnFlags.SEARCH_PATH, null);
            return true;
        } catch (e) {
            // try the next terminal
        }
    }
    return false;
}

function localTime(iso) {
    const local = GLib.DateTime.new_from_iso8601(iso ?? '', null)?.to_local();
    if (!local) return null;
    const now = GLib.DateTime.new_now_local();
    const sameDay = local.get_day_of_year() === now.get_day_of_year() && local.get_year() === now.get_year();
    return {local, sameDay};
}

function formatReset(iso) {
    const secs = secondsUntil(iso, Date.now());
    const t = localTime(iso);
    if (secs === null || !t) return '';
    return `Resets in ${formatDuration(secs)} (${t.local.format(t.sameDay ? '%H:%M' : '%a %d %b, %H:%M')})`;
}

function clockTime(iso) {
    const t = localTime(iso);
    return t ? t.local.format(t.sameDay ? '%H:%M' : '%a %H:%M') : '';
}

// One limit in two lines: name, a battery that drains as it is used and the
// % left; then when it refills and whether it lasts until then.
const UsageRow = GObject.registerClass(
class UsageRow extends PopupMenu.PopupBaseMenuItem {
    _init(title, windowSecs) {
        super._init({reactive: false, can_focus: false});
        this._windowSecs = windowSecs;
        const box = vbox({style_class: 'cu-section', x_expand: true});

        const top = new St.BoxLayout({x_expand: true, style_class: 'cu-row'});
        top.add_child(new St.Label({text: title, style_class: 'cu-title cu-name', y_align: Clutter.ActorAlign.CENTER}));
        this._batt = new St.BoxLayout({style_class: 'cu-batt', y_align: Clutter.ActorAlign.CENTER});
        this._cells = [];
        for (let i = 0; i < CELLS; i++) {
            const cell = new St.Widget({style_class: 'cu-cell', layout_manager: new Clutter.BinLayout()});
            const fill = new St.Widget({style_class: 'cu-cell-fill', x_align: Clutter.ActorAlign.START, y_expand: true});
            fill.width = 0;
            cell.add_child(fill);
            this._batt.add_child(cell);
            this._cells.push(fill);
        }
        top.add_child(this._batt);
        this._nub = new St.Widget({style_class: 'cu-batt-nub', y_align: Clutter.ActorAlign.CENTER});
        top.add_child(this._nub);
        top.add_child(new St.Widget({x_expand: true}));
        this._pct = new St.Label({text: '…', style_class: 'cu-big', y_align: Clutter.ActorAlign.CENTER});
        top.add_child(this._pct);

        const bottom = new St.BoxLayout({x_expand: true});
        this._time = new St.Label({text: '', style_class: 'cu-sub', y_align: Clutter.ActorAlign.CENTER});
        this._pace = new St.Label({text: '', style_class: 'cu-pace', y_align: Clutter.ActorAlign.CENTER});
        bottom.add_child(this._time);
        bottom.add_child(new St.Widget({x_expand: true}));
        bottom.add_child(this._pace);

        box.add_child(top);
        box.add_child(bottom);
        this.add_child(box);
    }

    update(usedPct, resetsAt, dim) {
        const used = roundUsed(usedPct);
        if (used === null) {
            this._pct.text = '-';
            this._setBattery(0, 'grey');
            this._time.text = 'No data';
            this._pace.text = '';
            return;
        }
        const left = 100 - Math.min(100, used);
        const tone = dim ? 'grey' : leftTone(left);
        this._pct.text = `${left}% left`;
        this._pct.style_class = `cu-big cu-text-${tone}`;
        this._setBattery(left, tone);

        const p = pace(Math.min(100, used), resetsAt, this._windowSecs, Date.now());
        this._time.text = p.until === null
            ? 'Not started yet'
            : `Refills in ${formatDuration(p.until)} (${clockTime(resetsAt)})`;
        const [paceTone, paceText] = {
            idle: ['ok', '✓ Full'],
            fine: ['ok', '✓ Lasts till then'],
            fast: ['warn', `! Runs out ${formatDuration((p.until ?? 0) - (p.emptyIn ?? 0))} early`],
            empty: ['crit', '✕ Empty'],
        }[p.verdict];
        this._pace.text = paceText;
        this._pace.style_class = `cu-pace cu-${dim ? 'dim' : paceTone}`;
    }

    _setBattery(left, tone) {
        this._batt.style_class = `cu-batt cu-batt-${tone}`;
        this._nub.style_class = `cu-batt-nub cu-batt-${tone}`;
        const perCell = 100 / CELLS;
        this._cells.forEach((fill, i) => {
            const part = Math.min(1, Math.max(0, (left - i * perCell) / perCell));
            fill.width = Math.round(CELL_WIDTH * part);
            fill.style_class = `cu-cell-fill cu-fill-${tone}`;
        });
    }
});

// Labels that wrap instead of ending in "...".
function wrap(label) {
    label.clutter_text.line_wrap = true;
    label.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    return label;
}

// One tool in the menu: a row with its mark, name and "% left" that opens to
// show plan and account, what is wrong and what to do, one battery per limit
// and any extra lines. Only one tool is open at a time, so the menu fits.
const ToolItem = GObject.registerClass(
class ToolItem extends PopupMenu.PopupSubMenuMenuItem {
    _init(tool, onAction) {
        super._init(tool.p.name, false);
        this._tool = tool;
        this._rowsKey = null;
        this._rows = [];
        this.label.style_class = 'cu-title cu-header';
        this._mark = new St.Label({text: STAR, style_class: 'cu-star cu-star-grey cu-item-mark', y_align: Clutter.ActorAlign.CENTER});
        this.insert_child_below(this._mark, this.label);
        this._summary = new St.Label({text: '', style_class: 'cu-summary', y_align: Clutter.ActorAlign.CENTER});
        this.insert_child_below(this._summary, this._triangleBin);

        this._account = this._addLine('cu-sub');

        // "What's wrong / what to do" box, only shown when something needs attention.
        this._banner = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
        this._bannerBox = vbox({style_class: 'cu-banner', x_expand: true});
        this._bannerHead = new St.Label({text: '', style_class: 'cu-banner-head'});
        this._bannerTodo = wrap(new St.Label({text: '', style_class: 'cu-banner-todo'}));
        this._bannerBox.add_child(this._bannerHead);
        this._bannerBox.add_child(this._bannerTodo);
        this._banner.add_child(this._bannerBox);
        this.menu.addMenuItem(this._banner);

        this._action = new PopupMenu.PopupMenuItem('');
        this._action.label.style_class = 'cu-action';
        this._action.connect('activate', () => onAction(tool));
        this.menu.addMenuItem(this._action);

        this._rowsSection = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._rowsSection);

        this._info = this._addLine('cu-sub');
        this._note = this._addLine('cu-warn-text');
        this._status = this._addLine('cu-sub');

        this._terminal = new PopupMenu.PopupMenuItem(`Open ${tool.p.name} in terminal`);
        this._terminal.label.style_class = 'cu-sub';
        this._terminal.connect('activate', () => onAction(tool));
        this.menu.addMenuItem(this._terminal);

        this._usagePage = new PopupMenu.PopupMenuItem(`Open ${tool.p.name} usage page`);
        this._usagePage.label.style_class = 'cu-sub';
        this._usagePage.connect('activate', () => Gio.AppInfo.launch_default_for_uri(tool.p.usagePage, null));
        this._usagePage.visible = !!tool.p.usagePage;
        this.menu.addMenuItem(this._usagePage);
    }

    _addLine(style) {
        const item = new PopupMenu.PopupMenuItem('', {reactive: false});
        item.label.style_class = style;
        wrap(item.label);
        this.menu.addMenuItem(item);
        return item;
    }

    // Rebuild the battery rows only when the set of limits changes.
    _setRows(windows) {
        const key = windows.map(w => `${w.group ?? ''}|${w.key}`).join(',');
        if (key === this._rowsKey) return;
        this._rowsKey = key;
        this._rowsSection.removeAll();
        this._rows = [];
        let group = null;
        for (const w of windows) {
            if (w.group && w.group !== group) {
                const head = new PopupMenu.PopupMenuItem(w.group, {reactive: false});
                head.label.style_class = 'cu-group';
                this._rowsSection.addMenuItem(head);
            }
            group = w.group;
            const row = new UsageRow(w.title, w.seconds);
            this._rowsSection.addMenuItem(row);
            this._rows.push(row);
        }
    }

    render(tone, stale, now) {
        const t = this._tool, st = t.state, r = t.reading;
        this._mark.style_class = `cu-star cu-star-${tone} cu-item-mark`;

        // The closed row: "% left" of the main limit, or what needs doing.
        const info = stateText(st, t.p.name);
        const first = usageSummary(r).first;
        this._summary.text = info.panel ?? (first === null ? '' : `${100 - Math.min(100, first)}% left`);
        this._summary.style_class = `cu-summary cu-text-${tone}`;

        const planName = t.login.plan ?? r?.plan;
        const plan = planName ? `${planName[0].toUpperCase()}${planName.slice(1)} plan` : null;
        this._account.label.text = [plan, t.login.email].filter(Boolean).join(' · ');
        this._account.visible = !!this._account.label.text;

        this._banner.visible = !['ok', 'loading'].includes(st);
        if (this._banner.visible) {
            this._bannerHead.text = info.headline;
            this._bannerTodo.text = info.todo + (t.detail && st === 'server' ? `\n${t.detail}` : '');
            let bannerTone = 'dim';
            if (['signin', 'limit'].includes(st)) bannerTone = 'crit';
            else if (st === 'reconnect') bannerTone = 'warn';
            this._bannerBox.style_class = `cu-banner cu-banner-${bannerTone}`;
        }
        // Sign in, or reconnect, next to the warning when that is needed;
        // otherwise the tool can still be opened in a terminal from the bottom
        // (it also renews the tool's login).
        const urgent = st === 'signin' || (st === 'reconnect' && t.installed);
        this._action.visible = urgent;
        this._action.label.text = st === 'signin' ? `Sign in to ${t.p.name}` : `Open ${t.p.name} in terminal`;
        this._terminal.visible = !urgent && t.installed;

        const windows = r?.windows ?? [];
        this._setRows(windows);
        windows.forEach((w, i) => this._rows[i].update(w.used, w.resetsAt, stale));

        const extras = r?.extras ?? [];
        this._info.visible = extras.length > 0;
        this._info.label.text = extras.join('\n');

        // Warn before the saved sign-in runs out (only Claude says when).
        const signinLeft = t.login.signinUntil ? (t.login.signinUntil - now) / 1000 : null;
        this._note.visible = signinLeft !== null && signinLeft > 0 && signinLeft < SIGNIN_WARN_DAYS * 86400;
        if (this._note.visible)
            this._note.label.text = `Sign-in runs out in ${formatDuration(signinLeft)}. Open ${t.p.name} in the terminal before then to keep it.`;

        const age = t.fetchedAt ? now / 1000 - t.fetchedAt : Infinity;
        if (t.fetchedAt) {
            const time = GLib.DateTime.new_from_unix_local(Math.floor(t.fetchedAt)).format('%H:%M');
            this._status.label.text = stale ? `Last updated at ${time} (${formatDuration(age)} ago)` : `Updated at ${time}`;
        } else {
            this._status.label.text = st === 'loading' ? 'Loading...' : 'No numbers yet';
        }
    }
});

const UsageIndicator = GObject.registerClass(
class UsageIndicator extends PanelMenu.Button {
    _init() {
        super._init(0.0, 'AI Usage');
        this._cancellable = new Gio.Cancellable();
        this._io = new ProviderIo(this._cancellable);
        this._notified = this._loadNotified();
        this._checkedOnce = false;
        this._tools = PROVIDERS.map(p => ({
            p, files: p.files(HOME, this._io.env), state: 'loading', reading: null, login: {},
            fetchedAt: 0, detail: '', shown: false, installed: false, busy: false, waitingForFix: false, soonId: null,
        }));

        // Top bar: one mark per tool found, with a short tag when there is more than one.
        const bar = new St.BoxLayout({style_class: 'cu-bar'});
        this._noneMark = new St.Label({text: STAR, y_align: Clutter.ActorAlign.CENTER, style_class: 'cu-star cu-star-grey'});
        bar.add_child(this._noneMark);
        for (const tool of this._tools) {
            tool.box = new St.BoxLayout({visible: false, style_class: 'cu-bar-tool'});
            tool.mark = new St.Label({text: STAR, y_align: Clutter.ActorAlign.CENTER, style_class: 'cu-star cu-star-grey'});
            tool.tag = new St.Label({text: tool.p.tag, y_align: Clutter.ActorAlign.CENTER, style_class: 'cu-tag'});
            tool.box.add_child(tool.mark);
            tool.box.add_child(tool.tag);
            bar.add_child(tool.box);
        }
        this.add_child(bar);

        this._buildMenu();

        this.menu.connect('open-state-changed', (_m, isOpen) => {
            if (!isOpen) return;
            this._render();
            this._openLastTool();
            for (const tool of this._tools) {
                if (Date.now() / 1000 - tool.fetchedAt > MIN_REFETCH_SECONDS)
                    this._check(tool);
            }
        });

        // The tools rewrite their login files when they renew a token, so
        // react straight away instead of waiting for the next poll.
        this._dirMonitors = [];
        for (const tool of this._tools) {
            const dirs = new Set(Object.values(tool.files).map(f => GLib.path_get_dirname(f)));
            const names = Object.values(tool.files).map(f => GLib.path_get_basename(f));
            for (const dir of dirs) {
                if (!GLib.file_test(dir, GLib.FileTest.IS_DIR)) continue;
                try {
                    const monitor = Gio.File.new_for_path(dir).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
                    monitor.connect('changed', (_m, file, other) => {
                        if ([file?.get_basename(), other?.get_basename()].some(n => names.includes(n)))
                            this._checkSoon(tool);
                    });
                    this._dirMonitors.push(monitor);
                } catch (e) {
                    // the regular poll still catches the change
                }
            }
        }

        this._netMonitor = Gio.NetworkMonitor.get_default();
        this._netId = this._netMonitor.connect('network-changed', (_m, available) => {
            if (!available) return;
            for (const tool of this._tools.filter(t => ['offline', 'server'].includes(t.state)))
                this._checkSoon(tool);
        });

        this._checkAll();
        this._pollTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, POLL_SECONDS, () => {
            this._checkAll();
            return GLib.SOURCE_CONTINUE;
        });
        this._tickTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, TICK_SECONDS, () => {
            this._render();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _buildMenu() {
        const header = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
        header.add_child(new St.Label({text: 'AI limits', style_class: 'cu-title cu-header'}));
        this.menu.addMenuItem(header);
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._none = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
        const noneBox = vbox({style_class: 'cu-banner cu-banner-dim', x_expand: true});
        noneBox.add_child(new St.Label({text: NONE_FOUND.headline, style_class: 'cu-banner-head'}));
        noneBox.add_child(wrap(new St.Label({text: NONE_FOUND.todo, style_class: 'cu-banner-todo'})));
        this._none.add_child(noneBox);
        this.menu.addMenuItem(this._none);

        this._lastOpen = null;
        for (const tool of this._tools) {
            tool.item = new ToolItem(tool, t => this._runAction(t));
            tool.item.menu.connect('open-state-changed', (_m, open) => {
                if (open) this._lastOpen = tool;
            });
            this.menu.addMenuItem(tool.item);
        }

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        // What each mark colour means; the ones showing now are in bold.
        const guide = new PopupMenu.PopupSubMenuMenuItem('Mark colours');
        guide.label.style_class = 'cu-sub';
        this._guideRows = {};
        for (const [tone, text] of MARK_GUIDE) {
            const row = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
            row.add_child(new St.Label({text: STAR, style_class: `cu-star cu-star-${tone}`, y_align: Clutter.ActorAlign.CENTER}));
            const label = new St.Label({text, style_class: 'cu-guide', y_align: Clutter.ActorAlign.CENTER});
            row.add_child(label);
            guide.menu.addMenuItem(row);
            this._guideRows[tone] = label;
        }
        this.menu.addMenuItem(guide);
        const refresh = new PopupMenu.PopupMenuItem('Refresh now');
        refresh.connect('activate', () => this._checkAll());
        this.menu.addMenuItem(refresh);
    }

    // Open the tool looked at last time, else the first one found.
    _openLastTool() {
        const shown = this._tools.filter(t => t.shown);
        if (!shown.length || shown.some(t => t.item.menu.isOpen)) return;
        (shown.includes(this._lastOpen) ? this._lastOpen : shown[0]).item.setSubmenuShown(true);
    }

    _runAction(tool) {
        const command = firstCommand(tool.p);
        if (!command) {
            Gio.AppInfo.launch_default_for_uri(tool.p.installPage, null);
            return;
        }
        tool.waitingForFix = true;
        const signin = tool.state === 'signin';
        const argv = signin ? [command, ...tool.p.signin] : [command];
        if (!openTerminal(terminalScript(tool.p.name, argv, signin)))
            Gio.AppInfo.launch_default_for_uri(tool.p.installPage, null);
    }

    _checkSoon(tool) {
        if (tool.soonId) return;
        tool.soonId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            tool.soonId = null;
            this._check(tool);
            return GLib.SOURCE_REMOVE;
        });
    }

    async _checkAll() {
        await Promise.all(this._tools.map(t => this._check(t)));
        this._checkedOnce = true;
        this._render();
    }

    async _check(tool) {
        if (tool.busy) return;
        tool.busy = true;
        const before = tool.state;
        let state = 'ok';
        tool.detail = '';
        try {
            const text = Object.fromEntries(Object.entries(tool.files).map(([k, path]) => [k, readText(path)]));
            const loginFound = Object.values(text)[0] !== null;
            const login = tool.p.login(text, Date.now());
            tool.login = login;
            tool.installed = !!firstCommand(tool.p);
            tool.shown = isShown(tool.p, tool.installed, loginFound, login.state);
            if (!tool.shown) {
                state = 'loading';
                tool.reading = null;
                return;
            }
            if (login.state !== 'ok') {
                state = login.state;
                return;
            }
            const res = await tool.p.fetch(login, this._io);
            state = res.status ? httpState(res.status) : 'server';
            if (state === 'server') {
                tool.detail = res.status === 429 ? 'Too many checks, waiting a bit.'
                    : res.status ? `Server answered with code ${res.status}.` : res.error ?? '';
                return;
            }
            if (state !== 'ok') return;
            tool.reading = tool.p.parse(res.data);
            tool.fetchedAt = Date.now() / 1000;
            if (usageSummary(tool.reading).blocking) state = 'limit';
        } catch (e) {
            if (isCancelled(e)) {
                state = before;
                return;
            }
            state = isOfflineError(e) ? 'offline' : 'server';
            tool.detail = e.message ?? String(e);
        } finally {
            tool.busy = false;
            if (state === 'signin') tool.reading = null; // never show old numbers once signed out
            tool.state = state;
            if (tool.shown) this._notifyChanges(tool, before, state);
            this._render();
        }
    }

    _notify(title, body) {
        try {
            Main.notify(`${STAR} ${title}`, body);
        } catch (e) {
            // notifications are a nice-to-have
        }
    }

    _notifyChanges(tool, before, after) {
        const name = tool.p.name;
        if (before !== after && ['signin', 'reconnect'].includes(after)) {
            const info = stateText(after, name);
            this._notify(info.headline.includes(name) ? info.headline : `${name}: ${info.headline}`, info.todo);
        }

        const wasBroken = ['signin', 'reconnect'].includes(before);
        if (wasBroken && (after === 'ok' || after === 'limit')) {
            this._notify(`${name} usage connected again`,
                tool.waitingForFix ? 'You can close the terminal window now.' : 'Numbers are up to date.');
            tool.waitingForFix = false;
        }

        if (before === 'limit' && after === 'ok')
            this._notify(`${name} is available again`, 'Your usage limit has refilled.');

        if (!tool.reading || (after !== 'ok' && after !== 'limit')) return;
        let changed = false;
        for (const w of tool.reading.windows) {
            const used = roundUsed(w.used);
            const levels = newLevels(this._notified, `${tool.p.id}:${w.key}`, used, w.resetsAt);
            if (!levels.length) continue;
            changed = true;
            const top = levels[levels.length - 1];
            const label = [name, w.group, w.title].filter(Boolean).join(' ');
            if (top >= 100)
                this._notify(`${label} limit reached`, formatReset(w.resetsAt));
            else
                this._notify(`${label} usage at ${top}%`, `${100 - used}% left. ${formatReset(w.resetsAt)}`);
        }
        if (changed) this._saveNotified();
    }

    _loadNotified() {
        try {
            return JSON.parse(readText(NOTIFIED_PATH) ?? '{}');
        } catch (e) {
            return {};
        }
    }

    _saveNotified() {
        // Keep only the recent windows so the file stays tiny.
        const keys = Object.keys(this._notified).slice(-40);
        this._notified = Object.fromEntries(keys.map(k => [k, this._notified[k]]));
        try {
            GLib.mkdir_with_parents(GLib.path_get_dirname(NOTIFIED_PATH), 0o700);
            GLib.file_set_contents(NOTIFIED_PATH, JSON.stringify(this._notified));
        } catch (e) {
            // not fatal
        }
    }

    _render() {
        const now = Date.now();
        const shown = this._tools.filter(t => t.shown);
        const tones = new Set();
        for (const tool of this._tools) {
            const age = tool.fetchedAt ? now / 1000 - tool.fetchedAt : Infinity;
            const stale = !!tool.reading && (age > STALE_SECONDS || ['offline', 'server', 'reconnect'].includes(tool.state));
            const tone = markTone(tool.state, tool.reading, stale);
            tool.box.visible = tool.item.visible = tool.shown;
            tool.tag.visible = shown.length > 1;
            if (!tool.shown) continue;
            tones.add(tone);
            tool.mark.style_class = `cu-star cu-star-${tone}`;
            tool.item.render(tone, stale, now);
        }
        this._noneMark.visible = shown.length === 0;
        this._none.visible = shown.length === 0 && this._checkedOnce;
        for (const [t, label] of Object.entries(this._guideRows))
            label.style_class = tones.has(t) ? 'cu-guide cu-guide-now' : 'cu-guide';
    }

    destroy() {
        for (const id of [this._pollTimer, this._tickTimer, ...this._tools.map(t => t.soonId)])
            if (id) GLib.source_remove(id);
        this._pollTimer = this._tickTimer = null;
        for (const m of this._dirMonitors) m.cancel();
        this._dirMonitors = [];
        if (this._netId) this._netMonitor.disconnect(this._netId);
        this._cancellable.cancel();
        this._io.destroy();
        super.destroy();
    }
});

export default class UsageExtension extends Extension {
    enable() {
        this._indicator = new UsageIndicator();
        Main.panel.addToStatusArea(this.uuid, this._indicator, 0, 'right');
    }

    disable() {
        this._indicator?.destroy();
        this._indicator = null;
    }
}
