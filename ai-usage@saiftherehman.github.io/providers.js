// The AI tools the indicator can show. Each provider says where its tool keeps
// its login, how to read that login, how to ask for the limits and how to turn
// the answer into a reading:
//
//   {plan, windows: [{key, title, seconds, used, resetsAt, group?}], extras: [text]}
//
// `group` (optional) names the models a window covers, shown as a sub-heading.
// `used` is 0-100, `resetsAt` ISO 8601 or null, `seconds` the window length or
// null. The first window is the one the top-bar mark follows.
//
// Network, files and processes are passed in by extension.js, so this file has
// no GNOME Shell imports and every provider can be tested with `gjs -m`.
// Only the Claude provider has been tested against a real account; the others
// follow what their tools saved and answered in other people's tests
// (see README, "Provider notes").

import GLib from 'gi://GLib';

const join = (...parts) => GLib.build_filenamev(parts);

function parseJson(text) {
    try {
        return JSON.parse(text);
    } catch (e) {
        return null;
    }
}

// The middle part of a JWT, without checking the signature (only used to read
// the plan, email and expiry the tool already trusts).
export function jwtClaims(token) {
    try {
        let part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
        part += '='.repeat((4 - part.length % 4) % 4);
        return JSON.parse(new TextDecoder().decode(GLib.base64_decode(part)));
    } catch (e) {
        return null;
    }
}

const epochIso = secs => (typeof secs === 'number' ? new Date(secs * 1000).toISOString() : null);
const msIso = ms => (/^\d+$/.test(ms ?? '') ? new Date(Number(ms)).toISOString() : null);

// A short title from a window's length: 5 h is a session, 7 days a week.
export function windowTitle(seconds) {
    const near = (s, target) => s && Math.abs(s - target) / target <= 0.1;
    if (near(seconds, 5 * 3600)) return 'Session';
    if (near(seconds, 86400)) return 'Day';
    if (near(seconds, 7 * 86400)) return 'Week';
    if (near(seconds, 30 * 86400)) return 'Month';
    return 'Limit';
}

const GOOGLE_API = 'https://cloudcode-pa.googleapis.com/v1internal';
const ANTIGRAVITY_API = 'https://daily-cloudcode-pa.googleapis.com/v1internal';

// Google's Code Assist API answers with a project first, then the quota for it.
async function codeAssist(io, base, token, headers, loadBody, quotaMethod, project) {
    const h = {...headers, Authorization: `Bearer ${token}`, 'Content-Type': 'application/json'};
    const load = await io.request({method: 'POST', url: `${base}:loadCodeAssist`, headers: h, body: loadBody});
    if (load.status !== 200) return load;
    const id = load.data?.cloudaicompanionProject ?? project;
    if (!id) return {status: 0, error: 'No Code Assist project for this account'};
    const quota = await io.request({method: 'POST', url: `${base}:${quotaMethod}`, headers: h, body: {project: id}});
    if (quota.status !== 200) return quota;
    return {status: 200, data: {load: load.data, quota: quota.data}};
}

// The paid tier, else the current one.
function googlePlan(load) {
    return load?.paidTier?.name ?? load?.currentTier?.name ?? null;
}

function googleUsed(fraction) {
    return typeof fraction === 'number' && fraction >= 0 && fraction <= 1 ? 100 - fraction * 100 : null;
}

export const PROVIDERS = [
    {
        id: 'claude',
        tag: 'Cl',          // shown next to the mark when more than one tool is found
        name: 'Claude',
        commands: ['claude'],
        signin: ['auth', 'login'],
        installPage: 'https://claude.com/claude-code',
        usagePage: 'https://claude.ai/settings/usage',
        files: home => ({creds: join(home, '.claude', '.credentials.json'), account: join(home, '.claude.json')}),

        login(text, nowMs) {
            const c = parseJson(text.creds ?? '')?.claudeAiOauth ?? null;
            const email = parseJson(text.account ?? '')?.oauthAccount?.emailAddress ?? null;
            if (!c?.accessToken)
                return {state: 'signin'};
            if (c.refreshTokenExpiresAt && c.refreshTokenExpiresAt < nowMs)
                return {state: 'signin'};
            const base = {plan: c.subscriptionType, signinUntil: c.refreshTokenExpiresAt, email};
            // The short-lived token only gets renewed while Claude Code runs.
            if (c.expiresAt && c.expiresAt < nowMs)
                return {state: 'reconnect', ...base};
            return {state: 'ok', token: c.accessToken, ...base};
        },

        fetch(login, io) {
            return io.request({
                method: 'GET', url: 'https://api.anthropic.com/api/oauth/usage',
                headers: {Authorization: `Bearer ${login.token}`, 'anthropic-beta': 'oauth-2025-04-20'},
            });
        },

        parse(d) {
            const windows = [];
            if (d?.five_hour)
                windows.push({key: 'five_hour', title: 'Session', seconds: 5 * 3600, used: d.five_hour.utilization, resetsAt: d.five_hour.resets_at});
            if (d?.seven_day)
                windows.push({key: 'seven_day', title: 'Week', seconds: 7 * 86400, used: d.seven_day.utilization, resetsAt: d.seven_day.resets_at});
            const extras = [];
            const rows = d?.seven_day_breakdown?.rows?.filter(r => r.percent > 0) ?? [];
            if (rows.length)
                extras.push('Weekly use by: ' + rows.map(r => `${r.display_name} ${r.percent}%`).join(', '));
            const x = d?.extra_usage;
            if (x?.is_enabled) {
                const dp = x.decimal_places ?? 2;
                const used = Number(x.used_credits ?? 0).toFixed(dp);
                const limit = x.monthly_limit !== null && x.monthly_limit !== undefined ? ` of ${Number(x.monthly_limit).toFixed(dp)}` : '';
                extras.push(`Extra usage this month: ${used}${limit} ${x.currency ?? ''}`.trim());
            }
            return {windows, extras};
        },
    },

    {
        // Asked through `codex app-server`, so Codex renews its own login.
        id: 'codex',
        tag: 'Cx',
        name: 'Codex',
        commands: ['codex'],
        signin: ['login'],
        installPage: 'https://learn.chatgpt.com/docs/codex/cli',
        usagePage: 'https://chatgpt.com/codex/settings/usage',
        files: (home, env) => ({auth: join(env.CODEX_HOME ?? join(home, '.codex'), 'auth.json')}),

        login(text) {
            const tokens = parseJson(text.auth ?? '')?.tokens;
            if (!tokens?.access_token)
                return {state: 'signin'};
            const claims = jwtClaims(tokens.id_token ?? '') ?? {};
            return {
                state: 'ok',
                plan: claims['https://api.openai.com/auth']?.chatgpt_plan_type ?? null,
                email: claims.email ?? null,
            };
        },

        async fetch(_login, io) {
            const result = await io.rpc('codex', ['app-server'], 'account/rateLimits/read');
            return result ? {status: 200, data: result} : {status: 0, error: 'Codex did not answer'};
        },

        parse(d) {
            const r = d?.rateLimits ?? {};
            const windows = ['primary', 'secondary'].filter(k => r[k]).map(k => {
                const w = r[k], seconds = w.windowDurationMins ? w.windowDurationMins * 60 : null;
                return {key: k, title: windowTitle(seconds), seconds, used: w.usedPercent, resetsAt: epochIso(w.resetsAt)};
            });
            const extras = [];
            const c = r.credits;
            if (c?.hasCredits && !c.unlimited && c.balance !== undefined)
                extras.push(`Credits left: ${Math.floor(Number(c.balance))}`);
            return {plan: d?.planType ?? r.planType, windows, extras};
        },
    },

    {
        id: 'antigravity',
        tag: 'Ag',
        name: 'Antigravity',
        commands: ['agy'],
        signin: [],
        installPage: 'https://antigravity.google/',
        usagePage: null,
        files: home => ({token: join(home, '.gemini', 'antigravity-cli', 'antigravity-oauth-token')}),

        login(text, nowMs) {
            const j = parseJson(text.token ?? '');
            const t = j?.token ?? j;
            if (!t?.access_token)
                return {state: 'signin'};
            const email = j.id_token_email ?? jwtClaims(j.id_token ?? '')?.email ?? null;
            const expiry = Date.parse(t.expiry ?? '');
            if (expiry < nowMs)
                return {state: 'reconnect', email};
            return {state: 'ok', token: t.access_token, email, consumer: j.auth_method === 'consumer'};
        },

        async fetch(login, io) {
            // The quota service leaves out the Gemini group for old clients,
            // so the request names the installed agy version.
            const version = (await io.version('agy')) ?? '1.4.0';
            const headers = {'User-Agent': `antigravity/cli/${version}`};
            if (login.consumer) headers['X-Aicode-Account-Track'] = 'consumer';
            return codeAssist(io, ANTIGRAVITY_API, login.token, headers,
                {metadata: {ideType: 'ANTIGRAVITY'}}, 'retrieveUserQuotaSummary');
        },

        parse(d) {
            const windows = [];
            for (const group of d?.quota?.groups ?? []) {
                const scope = String(group.displayName ?? 'Quota').replace(/ models$/i, '');
                for (const b of group.buckets ?? []) {
                    const used = googleUsed(b.remainingFraction);
                    if (b.disabled || used === null) continue;
                    const seconds = {'5h': 5 * 3600, weekly: 7 * 86400}[b.window] ?? null;
                    windows.push({key: b.bucketId ?? `${scope}|${b.window}`, title: windowTitle(seconds), group: scope,
                        seconds, used, resetsAt: b.resetTime ?? null});
                }
            }
            // Groups with a 5 h limit first, shortest window first inside each,
            // since the mark follows the first window.
            const len = w => w.seconds ?? Infinity;
            const shortest = g => Math.min(...windows.filter(w => w.group === g).map(len));
            windows.sort((a, b) => shortest(a.group) - shortest(b.group) || len(a) - len(b));
            return {plan: googlePlan(d?.load), windows, extras: []};
        },
    },

    {
        // Only Code Assist Standard and Enterprise accounts can still sign
        // Gemini CLI in with Google; an API key has no plan limits to show.
        id: 'gemini',
        tag: 'Ge',
        name: 'Gemini CLI',
        commands: ['gemini'],
        signin: [],
        needsLogin: true,
        installPage: 'https://github.com/google-gemini/gemini-cli',
        usagePage: null,
        files: (home, env) => {
            const dir = join(env.GEMINI_CLI_HOME ?? home, '.gemini');
            return {creds: join(dir, 'oauth_creds.json'), settings: join(dir, 'settings.json')};
        },

        login(text, nowMs) {
            const type = parseJson(text.settings ?? '')?.security?.auth?.selectedType;
            if (type && type !== 'oauth-personal')
                return {state: 'hidden'};
            const c = parseJson(text.creds ?? '');
            if (!c?.access_token)
                return {state: 'signin'};
            const email = jwtClaims(c.id_token ?? '')?.email ?? null;
            if (c.expiry_date && c.expiry_date < nowMs)
                return {state: 'reconnect', email};
            return {state: 'ok', token: c.access_token, email};
        },

        fetch(login, io) {
            const project = io.env.GOOGLE_CLOUD_PROJECT ?? io.env.GOOGLE_CLOUD_PROJECT_ID ?? null;
            const metadata = {ideType: 'IDE_UNSPECIFIED', platform: 'PLATFORM_UNSPECIFIED', pluginType: 'GEMINI'};
            if (project) metadata.duetProject = project;
            return codeAssist(io, GOOGLE_API, login.token, {},
                {cloudaicompanionProject: project, metadata}, 'retrieveUserQuota', project);
        },

        parse(d) {
            const windows = (d?.quota?.buckets ?? [])
                .filter(b => b.modelId && googleUsed(b.remainingFraction) !== null)
                .map(b => ({key: b.modelId, title: 'Day', group: b.modelId, seconds: 86400, used: googleUsed(b.remainingFraction), resetsAt: b.resetTime ?? null}));
            return {plan: googlePlan(d?.load), windows, extras: []};
        },
    },

    {
        // Cursor's CLI login. The Cursor editor keeps its own in a database
        // that only the tray app reads (tray/system.py).
        id: 'cursor',
        tag: 'Cu',
        name: 'Cursor',
        commands: ['agent', 'cursor-agent'],
        signin: ['login'],
        installPage: 'https://cursor.com/cli',
        usagePage: 'https://cursor.com/dashboard/usage',
        files: (home, env) => ({auth: join(env.XDG_CONFIG_HOME ?? join(home, '.config'), 'cursor', 'auth.json')}),

        login(text, nowMs) {
            const token = parseJson(text.auth ?? '')?.accessToken ?? text.ide ?? null;
            if (!token)
                return {state: 'signin'};
            const exp = jwtClaims(token)?.exp;
            if (exp && exp * 1000 < nowMs)
                return {state: 'reconnect'};
            return {state: 'ok', token};
        },

        async fetch(login, io) {
            const headers = {Authorization: `Bearer ${login.token}`, 'Connect-Protocol-Version': '1', 'Content-Type': 'application/json'};
            const base = 'https://api2.cursor.sh/aiserver.v1.DashboardService/';
            const usage = await io.request({method: 'POST', url: `${base}GetCurrentPeriodUsage`, headers, body: {}});
            if (usage.status !== 200) return usage;
            const plan = await io.request({method: 'POST', url: `${base}GetPlanInfo`, headers, body: {}});
            return {status: 200, data: {usage: usage.data, planInfo: plan.status === 200 ? plan.data?.planInfo : null}};
        },

        parse(d) {
            const u = d?.usage, p = u?.planUsage;
            const windows = [];
            if (typeof p?.totalPercentUsed === 'number') {
                const start = Number(u.billingCycleStart), end = Number(u.billingCycleEnd);
                windows.push({key: 'cycle', title: 'Month', seconds: end > start ? (end - start) / 1000 : null,
                    used: p.totalPercentUsed, resetsAt: msIso(u.billingCycleEnd)});
            }
            return {plan: d?.planInfo?.planName ?? null, windows, extras: []};
        },
    },
];

export const byId = Object.fromEntries(PROVIDERS.map(p => [p.id, p]));
