// Pure logic for the usage indicator: no GNOME Shell imports, so it can be
// tested on its own with `gjs -m`.

export const STALE_SECONDS = 15 * 60;        // numbers older than this are shown dimmed
export const SIGNIN_WARN_DAYS = 5;           // warn this long before the sign-in runs out
export const NOTIFY_LEVELS = [80, 95, 100];  // used-% levels that trigger a notification

// What the panel should say. Each state has a short panel text, a headline
// for the menu and a plain "what to do" line.
export const STATES = {
    ok:          {panel: null,             headline: 'Connected',                 todo: ''},
    limit:       {panel: null,             headline: 'Limit reached',             todo: 'Wait for the reset time below, or use extra usage if it is on.'},
    signin:      {panel: 'Sign in',        headline: 'Signed out of Claude',      todo: 'Click "Sign in to Claude" below and finish the sign-in in your browser.'},
    reconnect:   {panel: 'Open Claude',    headline: 'Needs a quick reconnect',   todo: 'Click "Open Claude in terminal". It reconnects in a few seconds, then you can close that window.'},
    offline:     {panel: 'Offline',        headline: 'No internet connection',    todo: 'Numbers below are from the last check. It updates by itself when the internet is back.'},
    server:      {panel: null,             headline: 'Claude servers not answering', todo: 'Nothing to do. It retries by itself every few minutes.'},
    notinstalled:{panel: 'Not installed',  headline: 'Claude Code is not installed', todo: 'Claude Code needs to be installed on this computer for the indicator to work.'},
    loading:     {panel: '...',            headline: 'Checking...',               todo: ''},
};

export function severity(usedPct) {
    if (usedPct >= 90) return 'crit';
    if (usedPct >= 70) return 'warn';
    return 'ok';
}

// Look at the saved login before calling the server. Returns
// {state: 'ok', token} or {state: 'signin'|'reconnect'}.
export function credsState(text, nowMs) {
    let c = null;
    try {
        c = JSON.parse(text)?.claudeAiOauth ?? null;
    } catch (e) {
        c = null;
    }
    if (!c?.accessToken)
        return {state: 'signin'};
    if (c.refreshTokenExpiresAt && c.refreshTokenExpiresAt < nowMs)
        return {state: 'signin'};
    // The short-lived token only gets renewed while Claude Code runs.
    if (c.expiresAt && c.expiresAt < nowMs)
        return {state: 'reconnect', plan: c.subscriptionType, signinUntil: c.refreshTokenExpiresAt};
    return {state: 'ok', token: c.accessToken, plan: c.subscriptionType, signinUntil: c.refreshTokenExpiresAt};
}

// Map an HTTP status from the usage endpoint to a state.
export function httpState(status, tokenExpired) {
    if (status === 200) return 'ok';
    if (status === 401 || status === 403) return tokenExpired ? 'reconnect' : 'signin';
    return 'server';
}

// Highest used % across session and week, and whether a limit is maxed out.
export function usageSummary(data) {
    const s = data?.five_hour, w = data?.seven_day;
    const sUsed = s ? Math.round(s.utilization) : null;
    const wUsed = w ? Math.round(w.utilization) : null;
    const worst = Math.max(sUsed ?? 0, wUsed ?? 0);
    let blocking = null;
    if (wUsed !== null && wUsed >= 100) blocking = {name: 'Weekly', resetsAt: w.resets_at};
    else if (sUsed !== null && sUsed >= 100) blocking = {name: 'Session', resetsAt: s.resets_at};
    return {sUsed, wUsed, worst, blocking};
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

// Colour of the star in the top bar, from the session's "% left":
// green >75, blue >50, yellow >25, orange >0, red when signed out or a
// limit is full, grey when the numbers are missing or old.
export const STAR_GUIDE = [
    ['green', 'More than 75% of the session left'],
    ['blue', 'More than 50% left'],
    ['yellow', 'More than 25% left'],
    ['orange', 'Less than 25% left'],
    ['red', 'Signed out, or a limit is used up'],
    ['grey', 'Numbers are old, offline, or needs reconnecting'],
];

export function starTone(state, data, stale) {
    if (['signin', 'notinstalled'].includes(state)) return 'red';
    if (!data || stale) return 'grey';
    const {sUsed, blocking} = usageSummary(data);
    if (blocking) return 'red';
    if (sUsed === null) return 'grey';
    return leftTone(100 - sUsed);
}

// Colour for a given "% left", shared by the star and the battery bars.
export function leftTone(left) {
    if (left > 75) return 'green';
    if (left > 50) return 'blue';
    if (left > 25) return 'yellow';
    if (left > 0) return 'orange';
    return 'red';
}

export const WINDOW_SECONDS = {five_hour: 5 * 3600, seven_day: 7 * 86400};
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
    const untilC = Math.min(windowSecs, Math.max(0, until));
    const elapsed = windowSecs - untilC;
    const out = {timeLeftPct: 100 * untilC / windowSecs, until: untilC, emptyIn: null, verdict: 'fine'};
    if (used >= 100) {
        out.verdict = 'empty';
    } else if (used > 0 && elapsed >= MIN_PACE_SECONDS) {
        out.emptyIn = (100 - used) * elapsed / used;
        if (out.emptyIn < untilC) out.verdict = 'fast';
    }
    return out;
}

// Which notification levels were newly crossed. `seen` maps
// "<window>|<resets_at>" to the highest level already announced.
export function newLevels(seen, window, used, resetsAt) {
    if (used === null || used === undefined) return [];
    const key = `${window}|${resetsAt}`;
    const already = seen[key] ?? 0;
    const crossed = NOTIFY_LEVELS.filter(l => used >= l && l > already);
    if (crossed.length) seen[key] = crossed[crossed.length - 1];
    return crossed;
}
