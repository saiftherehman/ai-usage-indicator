// Tests for the pure logic in state.js. Run: gjs -m tests/test_state.js
import * as S from '../claude-usage@saiftherehman.github.io/state.js';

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
const creds = c => JSON.stringify({claudeAiOauth: c});

// credsState: what the saved login says before any network call
eq('no file', S.credsState(null, NOW), {state: 'signin'});
eq('broken json', S.credsState('{', NOW), {state: 'signin'});
eq('no token', S.credsState(creds({}), NOW), {state: 'signin'});
eq('sign-in expired', S.credsState(creds({accessToken: 't', refreshTokenExpiresAt: NOW - 1}), NOW), {state: 'signin'});
eq('token expired', S.credsState(creds({accessToken: 't', expiresAt: NOW - 1, refreshTokenExpiresAt: NOW + 1, subscriptionType: 'pro'}), NOW),
    {state: 'reconnect', plan: 'pro', signinUntil: NOW + 1});
eq('ok', S.credsState(creds({accessToken: 't', expiresAt: NOW + 1, subscriptionType: 'max'}), NOW),
    {state: 'ok', token: 't', plan: 'max', signinUntil: undefined});

// httpState
eq('200', S.httpState(200, false), 'ok');
eq('401 fresh token', S.httpState(401, false), 'signin');
eq('403 expired token', S.httpState(403, true), 'reconnect');
eq('500', S.httpState(500, false), 'server');

// usageSummary
eq('summary', S.usageSummary({five_hour: {utilization: 40.4}, seven_day: {utilization: 70.6}}),
    {sUsed: 40, wUsed: 71, worst: 71, blocking: null});
eq('weekly full blocks first', S.usageSummary({five_hour: {utilization: 100, resets_at: 'a'}, seven_day: {utilization: 100, resets_at: 'b'}}).blocking,
    {name: 'Weekly', resetsAt: 'b'});
eq('halves round up', S.usageSummary({five_hour: {utilization: 40.5}}).sUsed, 41);
eq('empty data', S.usageSummary(null), {sUsed: null, wUsed: null, worst: 0, blocking: null});

// formatDuration and severity
eq('minutes', S.formatDuration(59 * 60), '59m');
eq('hours', S.formatDuration(3 * 3600 + 5 * 60), '3h 5m');
eq('days', S.formatDuration(2 * 86400 + 4 * 3600), '2d 4h');
eq('negative', S.formatDuration(-5), '0m');
eq('severity', [S.severity(69), S.severity(70), S.severity(90)], ['ok', 'warn', 'crit']);

// leftTone and starTone
eq('tones', [100, 75, 51, 26, 1, 0].map(S.leftTone), ['green', 'blue', 'blue', 'yellow', 'orange', 'red']);
eq('star signed out', S.starTone('signin', null, false), 'red');
eq('star stale', S.starTone('ok', {five_hour: {utilization: 10}}, true), 'grey');
eq('star from session', S.starTone('ok', {five_hour: {utilization: 30}}, false), 'blue');

// pace: halfway through a 5 h window
const W = S.WINDOW_SECONDS.five_hour;
const half = new Date(NOW + W / 2 * 1000).toISOString();
eq('pace fine', S.pace(40, half, W, NOW).verdict, 'fine');
eq('pace fast', S.pace(60, half, W, NOW).verdict, 'fast');
eq('pace empty', S.pace(100, half, W, NOW).verdict, 'empty');
eq('pace idle', S.pace(0, null, W, NOW).verdict, 'idle');
eq('pace no data', S.pace(null, half, W, NOW), null);

// newLevels: each level is announced once per window
const seen = {};
eq('first crossing', S.newLevels(seen, 'five_hour', 96, 'r1'), [80, 95]);
eq('no repeat', S.newLevels(seen, 'five_hour', 97, 'r1'), []);
eq('next level', S.newLevels(seen, 'five_hour', 100, 'r1'), [100]);
eq('new window resets', S.newLevels(seen, 'five_hour', 81, 'r2'), [80]);

print(`${passed} passed, ${failed} failed`);
if (failed)
    imports.system.exit(1);
