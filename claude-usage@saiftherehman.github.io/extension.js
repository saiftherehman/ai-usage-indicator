import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import St from 'gi://St';
import Clutter from 'gi://Clutter';
import Soup from 'gi://Soup?version=3.0';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {
    STATES, STALE_SECONDS, SIGNIN_WARN_DAYS,
    credsState, httpState, usageSummary, formatDuration,
    secondsUntil, starTone, leftTone, pace, newLevels, STAR_GUIDE, WINDOW_SECONDS,
} from './state.js';

Gio._promisify(Soup.Session.prototype, 'send_and_read_async', 'send_and_read_finish');

const USAGE_URL = 'https://api.anthropic.com/api/oauth/usage';
const USAGE_PAGE = 'https://claude.ai/settings/usage';
const CLAUDE_DIR = GLib.build_filenamev([GLib.get_home_dir(), '.claude']);
const CREDS_PATH = GLib.build_filenamev([CLAUDE_DIR, '.credentials.json']);
const ACCOUNT_PATH = GLib.build_filenamev([GLib.get_home_dir(), '.claude.json']);
const NOTIFIED_PATH = GLib.build_filenamev([GLib.get_user_cache_dir(), 'claude-usage', 'notified.json']);
const STAR = '✱';           // heavy asterisk, the Claude mark
const POLL_SECONDS = 300;        // background refresh every 5 minutes
const TICK_SECONDS = 60;         // keeps countdowns and "stale" dimming current
const MIN_REFETCH_SECONDS = 60;  // opening the menu refreshes if data is older than this
const CELLS = 10;                // battery cells, 10% each
const CELL_WIDTH = 16;           // must match .cu-cell in stylesheet.css

const OFFLINE_CODES = [
    Gio.IOErrorEnum.NETWORK_UNREACHABLE, Gio.IOErrorEnum.HOST_UNREACHABLE,
    Gio.IOErrorEnum.CONNECTION_REFUSED, Gio.IOErrorEnum.TIMED_OUT,
    Gio.IOErrorEnum.NOT_CONNECTED,
];

const SIGNIN_SCRIPT = `
echo "Signing in to Claude. A browser window will open, finish the sign-in there."
echo
claude auth login
echo
echo "All done. The top bar will update in a few seconds. You can close this window."
read -r _`;

const RECONNECT_SCRIPT = `
echo "Reconnecting the Claude usage indicator."
echo "When the top bar shows your numbers again, you can close this window."
echo
claude`;

function readText(path) {
    try {
        const [, bytes] = GLib.file_get_contents(path);
        return new TextDecoder().decode(bytes);
    } catch (e) {
        return null;
    }
}

function readEmail() {
    try {
        return JSON.parse(readText(ACCOUNT_PATH) ?? '{}').oauthAccount?.emailAddress ?? null;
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

function formatReset(iso) {
    const secs = secondsUntil(iso, Date.now());
    if (secs === null) return '';
    const local = GLib.DateTime.new_from_iso8601(iso, null)?.to_local();
    if (!local) return '';
    const now = GLib.DateTime.new_now_local();
    const sameDay = local.get_day_of_year() === now.get_day_of_year() && local.get_year() === now.get_year();
    const when = sameDay ? local.format('%H:%M') : local.format('%a %d %b, %H:%M');
    return `Resets in ${formatDuration(secs)} (${when})`;
}

function clockTime(iso) {
    const local = GLib.DateTime.new_from_iso8601(iso ?? '', null)?.to_local();
    if (!local) return '';
    const now = GLib.DateTime.new_now_local();
    const sameDay = local.get_day_of_year() === now.get_day_of_year() && local.get_year() === now.get_year();
    return sameDay ? local.format('%H:%M') : local.format('%a %H:%M');
}

// One limit in two lines: name, a battery that drains as you use Claude and
// the % left; then when it refills and whether it lasts until then.
const UsageSection = GObject.registerClass(
class UsageSection extends PopupMenu.PopupBaseMenuItem {
    _init(title, windowKey) {
        super._init({reactive: false, can_focus: false});
        this._windowSecs = WINDOW_SECONDS[windowKey];
        const box = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, style_class: 'cu-section', x_expand: true});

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
        if (usedPct === null || usedPct === undefined) {
            this._pct.text = '-';
            this._setBattery(0, 'grey');
            this._time.text = 'No data';
            this._pace.text = '';
            return;
        }
        const used = Math.min(100, Math.round(usedPct));
        const left = 100 - used;
        const tone = dim ? 'grey' : leftTone(left);
        this._pct.text = `${left}% left`;
        this._pct.style_class = `cu-big cu-text-${tone}`;
        this._setBattery(left, tone);

        const p = pace(used, resetsAt, this._windowSecs, Date.now());
        this._time.text = p.until === null
            ? 'Not started yet'
            : `Refills in ${formatDuration(p.until)} (${clockTime(resetsAt)})`;
        const [paceTone, paceText] = {
            idle: ['ok', '✓ Full'],
            fine: ['ok', '✓ Lasts till then'],
            fast: ['warn', `⚠ Runs out ${formatDuration((p.until ?? 0) - (p.emptyIn ?? 0))} early`],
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

const UsageIndicator = GObject.registerClass(
class UsageIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(0.0, 'Claude Usage');
        this._ext = ext;
        this._session = new Soup.Session({timeout: 20});
        this._cancellable = new Gio.Cancellable();
        this._lastFetch = 0;
        this._data = null;
        this._state = 'loading';
        this._detail = '';
        this._busy = false;
        this._plan = null;
        this._signinUntil = null;
        this._waitingForFix = false;
        this._notified = this._loadNotified();

        this._star = new St.Label({text: STAR, y_align: Clutter.ActorAlign.CENTER, style_class: 'cu-star cu-star-grey'});
        this.add_child(this._star);

        this._buildMenu();

        this.menu.connect('open-state-changed', (_m, isOpen) => {
            if (!isOpen) return;
            this._render();
            if (Date.now() / 1000 - this._lastFetch > MIN_REFETCH_SECONDS)
                this._fetch();
        });

        // Claude Code rewrites the login file whenever it renews the token,
        // so react straight away instead of waiting for the next poll.
        try {
            this._dirMonitor = Gio.File.new_for_path(CLAUDE_DIR)
                .monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
            this._dirMonitor.connect('changed', (_m, file, other) => {
                const names = [file?.get_basename(), other?.get_basename()];
                if (names.includes('.credentials.json'))
                    this._fetchSoon();
            });
        } catch (e) {
            this._dirMonitor = null;
        }

        this._netMonitor = Gio.NetworkMonitor.get_default();
        this._netId = this._netMonitor.connect('network-changed', (_m, available) => {
            if (available && (this._state === 'offline' || this._state === 'server'))
                this._fetchSoon();
        });

        this._fetch();
        this._pollTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, POLL_SECONDS, () => {
            this._fetch();
            return GLib.SOURCE_CONTINUE;
        });
        this._tickTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, TICK_SECONDS, () => {
            this._render();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _buildMenu() {
        const header = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
        const hbox = new St.BoxLayout({x_expand: true});
        hbox.add_child(new St.Label({text: `${STAR}  Claude limits`, style_class: 'cu-title cu-header'}));
        this._account = new St.Label({
            text: '', style_class: 'cu-sub', x_expand: true,
            x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.CENTER,
        });
        hbox.add_child(this._account);
        header.add_child(hbox);
        this.menu.addMenuItem(header);

        // "What's wrong / what to do" box, only shown when something needs attention.
        this._banner = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
        this._bannerBox = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL, style_class: 'cu-banner', x_expand: true});
        this._bannerHead = new St.Label({text: '', style_class: 'cu-banner-head'});
        this._bannerTodo = new St.Label({text: '', style_class: 'cu-banner-todo'});
        this._bannerTodo.clutter_text.line_wrap = true;
        this._bannerBox.add_child(this._bannerHead);
        this._bannerBox.add_child(this._bannerTodo);
        this._banner.add_child(this._bannerBox);
        this.menu.addMenuItem(this._banner);

        this._actionItem = new PopupMenu.PopupMenuItem('');
        this._actionItem.label.style_class = 'cu-action';
        this._actionItem.connect('activate', () => this._runAction());
        this.menu.addMenuItem(this._actionItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._sessionItem = new UsageSection('Session', 'five_hour');
        this._weekItem = new UsageSection('Week', 'seven_day');
        this.menu.addMenuItem(this._sessionItem);
        this.menu.addMenuItem(this._weekItem);

        this._breakdown = this._addInfoLine();
        this._extra = this._addInfoLine();
        this._signinNote = this._addInfoLine();
        this._status = this._addInfoLine();

        // What each star colour means; the current one is in bold
        const guide = new PopupMenu.PopupSubMenuMenuItem('Star colours');
        guide.label.style_class = 'cu-sub';
        this._guideRows = {};
        for (const [tone, text] of STAR_GUIDE) {
            const row = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false});
            row.add_child(new St.Label({text: STAR, style_class: `cu-star cu-star-${tone}`, y_align: Clutter.ActorAlign.CENTER}));
            const label = new St.Label({text, style_class: 'cu-guide', y_align: Clutter.ActorAlign.CENTER});
            row.add_child(label);
            guide.menu.addMenuItem(row);
            this._guideRows[tone] = label;
        }
        this.menu.addMenuItem(guide);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const refresh = new PopupMenu.PopupMenuItem('Refresh now');
        refresh.connect('activate', () => this._fetch());
        this.menu.addMenuItem(refresh);
        this._terminalItem = new PopupMenu.PopupMenuItem('Open Claude in terminal');
        this._terminalItem.connect('activate', () => openTerminal(RECONNECT_SCRIPT));
        this.menu.addMenuItem(this._terminalItem);
        const open = new PopupMenu.PopupMenuItem('Open usage page in browser');
        open.connect('activate', () => Gio.AppInfo.launch_default_for_uri(USAGE_PAGE, null));
        this.menu.addMenuItem(open);
    }

    _addInfoLine() {
        const item = new PopupMenu.PopupMenuItem('', {reactive: false});
        item.label.style_class = 'cu-sub';
        item.label.clutter_text.line_wrap = true;
        this.menu.addMenuItem(item);
        return item;
    }

    _runAction() {
        if (this._state === 'signin') {
            this._waitingForFix = true;
            if (!openTerminal(SIGNIN_SCRIPT))
                Gio.AppInfo.launch_default_for_uri('https://claude.ai/login', null);
        } else if (this._state === 'reconnect') {
            this._waitingForFix = true;
            openTerminal(RECONNECT_SCRIPT);
        } else if (this._state === 'notinstalled') {
            Gio.AppInfo.launch_default_for_uri('https://claude.com/claude-code', null);
        } else {
            this._fetch();
        }
    }

    _fetchSoon() {
        if (this._soonId) return;
        this._soonId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            this._soonId = null;
            this._fetch();
            return GLib.SOURCE_REMOVE;
        });
    }

    async _fetch() {
        if (this._busy) return;
        this._busy = true;
        const before = this._state;
        let state = 'ok';
        this._detail = '';
        try {
            if (!GLib.find_program_in_path('claude')) {
                state = 'notinstalled';
                return;
            }
            const c = credsState(readText(CREDS_PATH) ?? '', Date.now());
            this._plan = c.plan ?? this._plan;
            this._signinUntil = c.signinUntil ?? null;
            if (c.state !== 'ok') {
                state = c.state;
                return;
            }
            const msg = Soup.Message.new('GET', USAGE_URL);
            msg.request_headers.append('Authorization', `Bearer ${c.token}`);
            msg.request_headers.append('anthropic-beta', 'oauth-2025-04-20');
            msg.request_headers.append('Content-Type', 'application/json');
            const bytes = await this._session.send_and_read_async(msg, GLib.PRIORITY_DEFAULT, this._cancellable);
            const status = msg.get_status();
            state = httpState(status, false);
            if (state === 'server') {
                this._detail = status === 429 ? 'Too many checks, waiting a bit.' : `Server answered with code ${status}.`;
                return;
            }
            if (state !== 'ok') return;
            this._data = JSON.parse(new TextDecoder().decode(bytes.get_data()));
            this._lastFetch = Date.now() / 1000;
            if (usageSummary(this._data).blocking) state = 'limit';
        } catch (e) {
            if (e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED)) {
                state = before;
                return;
            }
            state = isOfflineError(e) ? 'offline' : 'server';
            this._detail = e.message ?? String(e);
        } finally {
            this._busy = false;
            if (state === 'signin') this._data = null; // never show old numbers once signed out
            this._state = state;
            this._notifyChanges(before, state);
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

    _notifyChanges(before, after) {
        if (before !== after && ['signin', 'reconnect', 'notinstalled'].includes(after))
            this._notify(STATES[after].headline, STATES[after].todo);

        const wasBroken = ['signin', 'reconnect'].includes(before);
        if (wasBroken && (after === 'ok' || after === 'limit')) {
            this._notify('Claude usage connected again',
                this._waitingForFix ? 'You can close the terminal window now.' : 'Numbers are up to date.');
            this._waitingForFix = false;
        }

        if (before === 'limit' && after === 'ok')
            this._notify('Claude is available again', 'Your usage limit has reset.');

        const d = this._data;
        if (!d || (after !== 'ok' && after !== 'limit')) return;
        let changed = false;
        for (const [key, name, part] of [['five_hour', 'Session', d.five_hour], ['seven_day', 'Weekly', d.seven_day]]) {
            if (!part) continue;
            const levels = newLevels(this._notified, key, Math.round(part.utilization), part.resets_at);
            if (!levels.length) continue;
            changed = true;
            const top = levels[levels.length - 1];
            if (top >= 100)
                this._notify(`${name} limit reached`, formatReset(part.resets_at));
            else
                this._notify(`${name} usage at ${top}%`, `${100 - Math.round(part.utilization)}% left. ${formatReset(part.resets_at)}`);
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
        const keys = Object.keys(this._notified).slice(-10);
        this._notified = Object.fromEntries(keys.map(k => [k, this._notified[k]]));
        try {
            GLib.mkdir_with_parents(GLib.path_get_dirname(NOTIFIED_PATH), 0o700);
            GLib.file_set_contents(NOTIFIED_PATH, JSON.stringify(this._notified));
        } catch (e) {
            // not fatal
        }
    }

    _render() {
        const d = this._data;
        const st = this._state;
        const now = Date.now();
        const age = this._lastFetch ? now / 1000 - this._lastFetch : Infinity;
        const stale = !!d && (age > STALE_SECONDS || ['offline', 'server', 'reconnect'].includes(st));

        // Top bar: just the star, coloured by how much of the session is left
        const tone = starTone(st, d, stale);
        this._star.style_class = `cu-star cu-star-${tone}`;
        for (const [t, label] of Object.entries(this._guideRows))
            label.style_class = t === tone ? 'cu-guide cu-guide-now' : 'cu-guide';

        // Plan and account in the header
        const plan = this._plan ? this._plan[0].toUpperCase() + this._plan.slice(1) : null;
        this._account.text = [plan && `${plan} plan`, readEmail()].filter(Boolean).join(' · ');

        // Banner and main action
        const info = STATES[st] ?? STATES.loading;
        const showBanner = !['ok', 'loading'].includes(st);
        this._banner.visible = showBanner;
        if (showBanner) {
            this._bannerHead.text = info.headline;
            this._bannerTodo.text = info.todo + (this._detail && st === 'server' ? `\n${this._detail}` : '');
            let tone = 'dim';
            if (['signin', 'notinstalled', 'limit'].includes(st)) tone = 'crit';
            else if (st === 'reconnect') tone = 'warn';
            this._bannerBox.style_class = `cu-banner cu-banner-${tone}`;
        }
        const actions = {signin: 'Sign in to Claude', reconnect: 'Open Claude in terminal', notinstalled: 'How to install Claude Code'};
        this._actionItem.visible = !!actions[st];
        this._actionItem.label.text = actions[st] ?? '';
        this._terminalItem.visible = !actions[st];

        // Usage sections
        this._sessionItem.visible = !!d;
        this._weekItem.visible = !!d;
        this._sessionItem.update(d?.five_hour?.utilization, d?.five_hour?.resets_at, stale);
        this._weekItem.update(d?.seven_day?.utilization, d?.seven_day?.resets_at, stale);

        const rows = d?.seven_day_breakdown?.rows?.filter(r => r.percent > 0) ?? [];
        this._breakdown.visible = rows.length > 0;
        if (rows.length)
            this._breakdown.label.text = 'Weekly use by: ' + rows.map(r => `${r.display_name} ${r.percent}%`).join(', ');

        const x = d?.extra_usage;
        this._extra.visible = !!x?.is_enabled;
        if (x?.is_enabled) {
            const dp = x.decimal_places ?? 2;
            const used = Number(x.used_credits ?? 0).toFixed(dp);
            const limit = x.monthly_limit !== null && x.monthly_limit !== undefined ? ` of ${Number(x.monthly_limit).toFixed(dp)}` : '';
            this._extra.label.text = `Extra usage this month: ${used}${limit} ${x.currency ?? ''}`.trim();
        }

        // Warn before the saved sign-in runs out
        const signinLeft = this._signinUntil ? (this._signinUntil - now) / 1000 : null;
        this._signinNote.visible = signinLeft !== null && signinLeft > 0 && signinLeft < SIGNIN_WARN_DAYS * 86400;
        if (this._signinNote.visible) {
            this._signinNote.label.text = `Sign-in runs out in ${formatDuration(signinLeft)}. Open Claude in the terminal before then to keep it.`;
            this._signinNote.label.style_class = 'cu-warn-text';
        }

        // Last update line
        if (this._lastFetch) {
            const t = GLib.DateTime.new_from_unix_local(Math.floor(this._lastFetch)).format('%H:%M');
            this._status.label.text = stale ? `Last updated at ${t} (${formatDuration(age)} ago)` : `Updated at ${t}`;
        } else {
            this._status.label.text = st === 'loading' ? 'Loading...' : 'No numbers yet';
        }
    }

    destroy() {
        for (const id of [this._pollTimer, this._tickTimer, this._soonId])
            if (id) GLib.source_remove(id);
        this._pollTimer = this._tickTimer = this._soonId = null;
        this._dirMonitor?.cancel();
        this._dirMonitor = null;
        if (this._netId) this._netMonitor.disconnect(this._netId);
        this._cancellable.cancel();
        this._session.abort();
        super.destroy();
    }
});

export default class ClaudeUsageExtension extends Extension {
    enable() {
        this._indicator = new UsageIndicator(this);
        Main.panel.addToStatusArea(this.uuid, this._indicator, 0, 'right');
    }

    disable() {
        this._indicator?.destroy();
        this._indicator = null;
    }
}
