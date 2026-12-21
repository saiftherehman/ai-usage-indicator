// Tests for the pure logic in state.js and providers.js. Run: gjs -m tests/test_state.js
// tests/test_core.py checks the same cases for the tray app.
import * as S from '../ai-usage@saiftherehman.github.io/state.js';
import {byId, jwtClaims, windowTitle} from '../ai-usage@saiftherehman.github.io/providers.js';

let failed = 0, passed = 0;
function eq(name, got, want) {
    const g = JSON.stringify(got), w = JSON.stringify(want);
    if (g === w) {
        passed++;
    } else {
        failed++;
        print(`FAIL ${name}: got ${g}, want ${w}`);
    }
}

const NOW = Date.parse('2026-01-10T12:00:00Z');
const json = JSON.stringify;
// An unsigned JWT holding these claims, as the tools save them.
const jwt = claims => `x.${b64url(json(claims))}.y`;
function b64url(text) {
    return imports.gi.GLib.base64_encode(new TextEncoder().encode(text)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

// A fake network: answers each request with the next canned reply and records what was asked.
function fakeIo(replies, extra = {}) {
    const asked = [];
    return {
        asked,
        env: {},
        request: async r => {
            asked.push(`${r.method} ${r.url}`);
            return replies.shift();
        },
        ...extra,
    };
}

// ---------------------------------------------------------------- state.js

eq('http 200', S.httpState(200, false), 'ok');
eq('http 401 fresh token', S.httpState(401, false), 'signin');
eq('http 403 expired token', S.httpState(403, true), 'reconnect');
eq('http 500', S.httpState(500, false), 'server');

const reading = (...used) => ({windows: used.map((u, i) => ({key: `w${i}`, title: `W${i}`, seconds: (i + 1) * 100, used: u, resetsAt: `r${i}`}))});
eq('summary', S.usageSummary(reading(40.4, 70.6)), {first: 40, worst: 71, blocking: null});
eq('longest full window blocks', S.usageSummary(reading(100, 100)).blocking, {name: 'W1', resetsAt: 'r1', seconds: 200});
eq('halves round up', S.usageSummary(reading(40.5)).first, 41);
eq('empty reading', S.usageSummary(null), {first: null, worst: 0, blocking: null});

eq('state text', S.stateText('signin', 'Codex').headline, 'Signed out of Codex');
eq('shown when installed', S.isShown(byId.claude, true, false, 'signin'), true);
eq('hidden when absent', S.isShown(byId.claude, false, false, 'signin'), false);
eq('needs login: installed only', S.isShown(byId.gemini, true, false, 'signin'), false);
eq('needs login: signed in', S.isShown(byId.gemini, true, true, 'ok'), true);
eq('api key hides', S.isShown(byId.gemini, true, true, 'hidden'), false);

eq('minutes', S.formatDuration(59 * 60), '59m');
eq('hours', S.formatDuration(3 * 3600 + 5 * 60), '3h 5m');
eq('days', S.formatDuration(2 * 86400 + 4 * 3600), '2d 4h');
eq('negative', S.formatDuration(-5), '0m');
eq('severity', [S.severity(69), S.severity(70), S.severity(90)], ['ok', 'warn', 'crit']);

eq('tones', [100, 75, 51, 26, 1, 0].map(S.leftTone), ['green', 'blue', 'blue', 'yellow', 'orange', 'red']);
eq('star signed out', S.starTone('signin', null, false), 'red');
eq('star stale', S.starTone('ok', reading(10), true), 'grey');
eq('star from first window', S.starTone('ok', reading(30, 90), false), 'blue');
eq('star full', S.starTone('ok', reading(30, 100), false), 'red');

const W = 5 * 3600;
const half = new Date(NOW + W / 2 * 1000).toISOString();
eq('pace fine', S.pace(40, half, W, NOW).verdict, 'fine');
eq('pace fast', S.pace(60, half, W, NOW).verdict, 'fast');
eq('pace empty', S.pace(100, half, W, NOW).verdict, 'empty');
eq('pace idle', S.pace(0, null, W, NOW).verdict, 'idle');
eq('pace no data', S.pace(null, half, W, NOW), null);
eq('pace unknown length', S.pace(60, half, null, NOW).verdict, 'fine');

const seen = {};
eq('first crossing', S.newLevels(seen, 'claude:five_hour', 96, 'r1'), [80, 95]);
eq('no repeat', S.newLevels(seen, 'claude:five_hour', 97, 'r1'), []);
eq('next level', S.newLevels(seen, 'claude:five_hour', 100, 'r1'), [100]);
eq('new window resets', S.newLevels(seen, 'claude:five_hour', 81, 'r2'), [80]);

// ------------------------------------------------------------ providers.js

eq('jwt claims', jwtClaims(jwt({email: 'a@b.c'})), {email: 'a@b.c'});
eq('jwt broken', jwtClaims('nope'), null);
eq('window titles', [18000, 86400, 604800, 2592000, 123, null].map(windowTitle), ['Session', 'Day', 'Week', 'Month', 'Limit', 'Limit']);

// Claude
const claude = byId.claude;
const creds = c => ({creds: json({claudeAiOauth: c}), account: json({oauthAccount: {emailAddress: 'me@example.com'}})});
eq('claude no file', claude.login({}, NOW), {state: 'signin'});
eq('claude broken json', claude.login({creds: '{'}, NOW), {state: 'signin'});
eq('claude sign-in expired', claude.login(creds({accessToken: 't', refreshTokenExpiresAt: NOW - 1}), NOW), {state: 'signin'});
eq('claude token expired', claude.login(creds({accessToken: 't', expiresAt: NOW - 1, refreshTokenExpiresAt: NOW + 1, subscriptionType: 'pro'}), NOW),
    {state: 'reconnect', plan: 'pro', signinUntil: NOW + 1, email: 'me@example.com'});
eq('claude ok', claude.login(creds({accessToken: 't', expiresAt: NOW + 1, subscriptionType: 'max'}), NOW),
    {state: 'ok', token: 't', plan: 'max', email: 'me@example.com'});
eq('claude parse', claude.parse({
    five_hour: {utilization: 8, resets_at: 'a'}, seven_day: {utilization: 1, resets_at: 'b'},
    seven_day_breakdown: {rows: [{display_name: 'Claude Code', percent: 90}, {display_name: 'Chat', percent: 0}]},
    extra_usage: {is_enabled: true, used_credits: 1.5, monthly_limit: 20, currency: 'USD'},
}), {windows: [
    {key: 'five_hour', title: 'Session', seconds: 18000, used: 8, resetsAt: 'a'},
    {key: 'seven_day', title: 'Week', seconds: 604800, used: 1, resetsAt: 'b'},
], extras: ['Weekly use by: Claude Code 90%', 'Extra usage this month: 1.50 of 20.00 USD']});
eq('claude no session (Ultra)', claude.parse({seven_day: {utilization: 5, resets_at: 'b'}}).windows.map(w => w.title), ['Week']);

// Codex
const codex = byId.codex;
const idToken = jwt({email: 'me@example.com', 'https://api.openai.com/auth': {chatgpt_plan_type: 'plus'}});
eq('codex api key only', codex.login({auth: json({OPENAI_API_KEY: 'k', tokens: null})}, NOW), {state: 'signin'});
eq('codex ok', codex.login({auth: json({tokens: {access_token: 't', id_token: idToken}})}, NOW),
    {state: 'ok', plan: 'plus', email: 'me@example.com'});
eq('codex parse', codex.parse({
    planType: 'plus',
    rateLimits: {primary: {usedPercent: 12, windowDurationMins: 300, resetsAt: 1767960000},
        secondary: {usedPercent: 40, windowDurationMins: 10080, resetsAt: 1768400000},
        credits: {hasCredits: true, unlimited: false, balance: '250.75'}},
}), {plan: 'plus', windows: [
    {key: 'primary', title: 'Session', seconds: 18000, used: 12, resetsAt: '2026-01-09T12:00:00.000Z'},
    {key: 'secondary', title: 'Week', seconds: 604800, used: 40, resetsAt: '2026-01-14T14:13:20.000Z'},
], extras: ['Credits left: 250']});
{
    const io = fakeIo([], {rpc: async (cmd, args, method) => (cmd === 'codex' && method === 'account/rateLimits/read' ? {rateLimits: {}} : null)});
    const got = await codex.fetch({}, io);
    eq('codex fetch via app-server', got, {status: 200, data: {rateLimits: {}}});
    const none = await codex.fetch({}, fakeIo([], {rpc: async () => null}));
    eq('codex no answer', none.status, 0);
}

// Antigravity
const agy = byId.antigravity;
const agyToken = (expiry, extra = {}) => ({token: json({token: {access_token: 't', expiry}, ...extra})});
eq('agy signed out', agy.login({}, NOW), {state: 'signin'});
eq('agy expired', agy.login(agyToken('2026-01-10T11:00:00Z', {id_token_email: 'me@example.com'}), NOW), {state: 'reconnect', email: 'me@example.com'});
eq('agy ok consumer', agy.login(agyToken('2026-01-10T13:00:00Z', {auth_method: 'consumer'}), NOW),
    {state: 'ok', token: 't', email: null, consumer: true});
{
    const io = fakeIo([{status: 200, data: {cloudaicompanionProject: 'p1', paidTier: {name: 'Google AI Pro'}}},
        {status: 200, data: {groups: [
            {displayName: 'Gemini Models', buckets: [
                {bucketId: 'gemini-weekly', window: 'weekly', remainingFraction: 0.75, resetTime: 'w'},
                {bucketId: 'gemini-5h', window: '5h', remainingFraction: 1, disabled: true},
            ]},
            {displayName: 'Claude and GPT models', buckets: [
                {bucketId: '3p-weekly', window: 'weekly', remainingFraction: 0.5, resetTime: 'w2'},
                {bucketId: '3p-5h', window: '5h', remainingFraction: 0.9, resetTime: 's2'},
            ]},
        ]}}], {version: async () => '1.6.0'});
    const got = await agy.fetch({token: 't', consumer: true}, io);
    eq('agy fetch asks project then quota', io.asked, [
        'POST https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist',
        'POST https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary']);
    const r = agy.parse(got.data);
    eq('agy plan', r.plan, 'Google AI Pro');
    eq('agy windows grouped, shortest first, disabled left out', r.windows.map(w => [w.group, w.title, Math.round(w.used)]),
        [['Claude and GPT', 'Session', 10], ['Claude and GPT', 'Week', 50], ['Gemini', 'Week', 25]]);
    const denied = await agy.fetch({token: 't'}, fakeIo([{status: 401}], {version: async () => null}));
    eq('agy 401 passes through', denied.status, 401);
}

// Gemini CLI
const gemini = byId.gemini;
eq('gemini api key hides', gemini.login({settings: json({security: {auth: {selectedType: 'gemini-api-key'}}})}, NOW), {state: 'hidden'});
eq('gemini expired', gemini.login({creds: json({access_token: 't', expiry_date: NOW - 1})}, NOW), {state: 'reconnect', email: null});
eq('gemini ok', gemini.login({creds: json({access_token: 't', expiry_date: NOW + 1})}, NOW), {state: 'ok', token: 't', email: null});
eq('gemini parse', gemini.parse({load: {currentTier: {name: 'Standard'}}, quota: {buckets: [
    {modelId: 'gemini-3.5-pro', remainingFraction: 0.5, resetTime: 'r'}, {modelId: 'x'}, {remainingFraction: 1}]}}),
{plan: 'Standard', windows: [{key: 'gemini-3.5-pro', title: 'Day', group: 'gemini-3.5-pro', seconds: 86400, used: 50, resetsAt: 'r'}], extras: []});
{
    const io = fakeIo([{status: 200, data: {}}]);
    eq('gemini no project', (await gemini.fetch({token: 't'}, io)).status, 0);
}

// Cursor
const cursor = byId.cursor;
eq('cursor signed out', cursor.login({}, NOW), {state: 'signin'});
eq('cursor expired', cursor.login({auth: json({accessToken: jwt({exp: NOW / 1000 - 1})})}, NOW), {state: 'reconnect'});
eq('cursor editor token', cursor.login({ide: jwt({exp: NOW / 1000 + 60})}, NOW).state, 'ok');
{
    const io = fakeIo([{status: 200, data: {billingCycleStart: '1767225600000', billingCycleEnd: '1769904000000', planUsage: {totalPercentUsed: 42.5}}},
        {status: 200, data: {planInfo: {planName: 'Pro'}}}]);
    const r = cursor.parse((await cursor.fetch({token: 't'}, io)).data);
    eq('cursor parse', r, {plan: 'Pro', windows: [{key: 'cycle', title: 'Month', seconds: 2678400, used: 42.5,
        resetsAt: '2026-02-01T00:00:00.000Z'}], extras: []});
}

print(`${passed} passed, ${failed} failed`);
if (failed)
    imports.system.exit(1);
