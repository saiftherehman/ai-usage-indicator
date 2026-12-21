// Pure logic for the usage indicator: no GNOME Shell imports, so it can be
// tested on its own with `gjs -m`.

export const STALE_SECONDS = 15 * 60;        // numbers older than this are shown dimmed
export const SIGNIN_WARN_DAYS = 5;           // warn this long before the sign-in runs out
export const NOTIFY_LEVELS = [80, 95, 100];  // used-% levels that trigger a notification

// What the menu should say about one tool. Each state has a short panel text,
// a headline and a plain "what to do" line; {name} is the tool's name.
export const STATES = {
    ok:          {panel: null,             headline: 'Connected',                 todo: ''},
    limit:       {panel: null,             headline: 'Limit reached',             todo: 'Wait for the reset time below, or use extra usage if it is on.'},
    signin:      {panel: 'Sign in',        headline: 'Signed out of {name}',      todo: 'Click "Sign in to {name}" below and finish the sign-in in your browser.'},
    reconnect:   {panel: 'Reconnect',      headline: 'Needs a quick reconnect',   todo: 'Click "Open {name} in terminal". It reconnects in a few seconds, then you can close that window.'},
    offline:     {panel: 'Offline',        headline: 'No internet connection',    todo: 'Numbers below are from the last check. It updates by itself when the internet is back.'},
    server:      {panel: null,             headline: '{name} servers not answering', todo: 'Nothing to do. It retries by itself every few minutes.'},
    loading:     {panel: '...',            headline: 'Checking...',               todo: ''},
};

// Shown when none of the supported tools is on this computer.
export const NONE_FOUND = {
    headline: 'No AI tool found',
    todo: 'Install and sign in to Claude Code, Codex, Antigravity, Gemini CLI or Cursor. It shows up here by itself.',
};

export function stateText(state, name) {
    const s = STATES[state] ?? STATES.loading;
    const fill = t => t.replaceAll('{name}', name);
    return {panel: s.panel, headline: fill(s.headline), todo: fill(s.todo)};
}

// Whether to show a tool: installed or signed in. Tools marked needsLogin
// (Gemini CLI, which most people now run with an API key) only show once
// their login file exists. A login that says "hidden" is never shown.
export function isShown(provider, installed, loginFound, loginState) {
    if (loginState === 'hidden') return false;
    return provider.needsLogin ? loginFound : installed || loginFound;
}

export function severity(usedPct) {
    if (usedPct >= 90) return 'crit';
    if (usedPct >= 70) return 'warn';
    return 'ok';
}

// Map an HTTP status from the usage endpoint to a state.
export function httpState(status, tokenExpired) {
    if (status === 200) return 'ok';
    if (status === 401 || status === 403) return tokenExpired ? 'reconnect' : 'signin';
    return 'server';
}

export function roundUsed(used) {
    return typeof used === 'number' ? Math.round(used) : null;
}

// The first window's used %, the highest of all, and the full window that
// refills last (the one actually blocking), from a provider's reading.
export function usageSummary(reading) {
    const windows = (reading?.windows ?? []).filter(w => roundUsed(w.used) !== null);
    const first = roundUsed(windows[0]?.used);
    const worst = Math.max(0, ...windows.map(w => roundUsed(w.used)));
    let blocking = null;
    for (const w of windows.filter(x => roundUsed(x.used) >= 100)) {
        if (!blocking || (w.seconds ?? 0) > (blocking.seconds ?? 0))
            blocking = w;
    }
    return {first, worst, blocking: blocking && {name: blocking.title, resetsAt: blocking.resetsAt, seconds: blocking.seconds}};
}

export function formatDuration(secs) {
    secs = Math.max(0, Math.floor(secs));
    const days = Math.floor(secs / 86400); secs -= days * 86400;
    const hours = Math.floor(secs / 3600); secs -= hours * 3600;
    const mins = Math.floor(secs / 60);
    if (days > 0) return `${days}d ${hours}h`;
    if (hours > 0) return `${hours}h ${mins}m`;
    return `${mins}m`;
}

export function secondsUntil(iso, nowMs) {
    const t = Date.parse(iso ?? '');
    return Number.isNaN(t) ? null : (t - nowMs) / 1000;
}

// Colour of a tool's mark in the top bar, from its first window's "% left":
// green >75, blue >50, yellow >25, orange >0, red when signed out or a
// limit is full, grey when the numbers are missing or old.
export const STAR_GUIDE = [
    ['green', 'More than 75% of the main limit left'],
    ['blue', 'More than 50% left'],
    ['yellow', 'More than 25% left'],
    ['orange', 'Less than 25% left'],
    ['red', 'Signed out, or a limit is used up'],
    ['grey', 'Numbers are old, offline, or needs reconnecting'],
];

export function starTone(state, reading, stale) {
    if (state === 'signin') return 'red';
    if (!reading || stale) return 'grey';
    const {first, blocking} = usageSummary(reading);
    if (blocking) return 'red';
    if (first === null) return 'grey';
    return leftTone(100 - first);
}

// Colour for a given "% left", shared by the star and the battery bars.
export function leftTone(left) {
    if (left > 75) return 'green';
    if (left > 50) return 'blue';
    if (left > 25) return 'yellow';
    if (left > 0) return 'orange';
    return 'red';
}

const MIN_PACE_SECONDS = 10 * 60;  // too little history before this to guess a pace

// Compare what is left with how much time is left before the refill.
// verdict: 'idle' (window not started), 'fine' (lasts until the refill),
// 'fast' (runs out first, emptyIn says when), 'empty' (nothing left).
export function pace(usedPct, resetsAt, windowSecs, nowMs) {
    if (usedPct === null || usedPct === undefined) return null;
    const used = Math.min(100, Math.max(0, usedPct));
    const until = secondsUntil(resetsAt, nowMs);
    if (until === null)
        return {timeLeftPct: null, until: null, emptyIn: null, verdict: used >= 100 ? 'empty' : 'idle'};
    // Without a known window length there is no pace to work out.
    const untilC = Math.min(windowSecs ?? Infinity, Math.max(0, until));
    const elapsed = windowSecs ? windowSecs - untilC : 0;
    const out = {timeLeftPct: windowSecs ? 100 * untilC / windowSecs : null, until: untilC, emptyIn: null, verdict: 'fine'};
    if (used >= 100) {
        out.verdict = 'empty';
    } else if (used > 0 && elapsed >= MIN_PACE_SECONDS) {
        out.emptyIn = (100 - used) * elapsed / used;
        if (out.emptyIn < untilC) out.verdict = 'fast';
    }
    return out;
}

// Which notification levels were newly crossed. `seen` maps
// "<tool:window>|<resets_at>" to the highest level already announced.
export function newLevels(seen, window, used, resetsAt) {
    if (used === null || used === undefined) return [];
    const key = `${window}|${resetsAt}`;
    const already = seen[key] ?? 0;
    const crossed = NOTIFY_LEVELS.filter(l => used >= l && l > already);
    if (crossed.length) seen[key] = crossed[crossed.length - 1];
    return crossed;
}
