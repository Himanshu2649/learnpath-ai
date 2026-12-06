// Phase A: the privacy notice and the account-data controls (pure markup, no browser).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { authView, privacyView } from '../src/auth-views.js';

test('The privacy notice says what is stored, what goes to AI, and how to download or delete', () => {
  const html = privacyView();
  for (const part of [/Argon2id hash/, /session storage/, /Groq/, /never sent/, /YouTube/, /Download my data/,
    /Delete my account/, /cannot be undone/, /not shared with other learners/]) assert.match(html, part);
  assert.match(html, /<h1[^>]*>How LearnPath handles <em>your data\.<\/em><\/h1>/);
  assert.match(html, /href="#\/login">Back to log in/);
  assert.match(privacyView({ signedIn: true }), /href="#\/settings">Back to settings/);
  assert.equal((html.match(/<h2>/g) || []).length, 5);           // one heading per section
});

test('Log in and sign up link to the privacy notice', () => {
  assert.match(authView('login'), /href="#\/privacy"/);
  assert.match(authView('register'), /href="#\/privacy"/);
});

test('Connected Settings offers download and delete; the router opens #/privacy without a session', () => {
  const views = readFileSync(new URL('../src/views.js', import.meta.url), 'utf8');
  assert.match(views, /btn\('account-export','Download my data'/);
  assert.match(views, /btn\('account-delete','Delete my account'/);
  const app = readFileSync(new URL('../src/app.js', import.meta.url), 'utf8');
  assert.match(app, /if\(!session\.isAuthenticated&&parts\[0\]==='privacy'\)/);
  assert.match(app, /CONNECTED_ACTIONS=new Set\(\['account-export','account-delete',/);
  assert.match(app, /autocomplete="current-password"/);             // the delete dialog re-asks the password
});
