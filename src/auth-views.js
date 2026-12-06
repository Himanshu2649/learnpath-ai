// Connected mode only: log in, create an account, and "can't reach the server".
// Built from the existing helpers and classes (heading, field, form-layout, form-panel,
// form-aside, btn-primary, empty-state), so they match the rest of the atlas.
import { e, icon, field, btn, heading } from './components.js';

const brand = `<a class="brand auth-brand" href="#/login"><span class="brand-mark">${icon('book')}</span><span>learnpath<span class="brand-ai">AI</span><small>YOUR LEARNING ATLAS</small></span></a>`;

export function authShell(content) {
  return `<div class="auth-shell"><header>${brand}</header><main id="main" tabindex="-1">${content}</main></div>`;
}

export function authView(mode = 'login', { notice = '', next = '' } = {}) {
  const register = mode === 'register';
  const query = next ? `?next=${encodeURIComponent(next)}` : '';
  const intro = register
    ? heading('A PLACE FOR YOUR PATH', 'Start your <em>learning atlas.</em>', 'Create an account to keep your courses, notes, progress and plans safe on any device.')
    : heading('WELCOME BACK', 'Pick up where you <em>left off.</em>', 'Log in to continue with your courses, notes and study plan.');
  const fields = register
    ? `${field('name', 'What should we call you? *', '', 'text', 'required maxlength="120" autocomplete="name"')}
       ${field('email', 'Email *', '', 'email', 'required maxlength="254" autocomplete="email"')}
       ${field('password', 'Password *', '', 'password', 'required minlength="8" maxlength="128" autocomplete="new-password"')}
       <p class="field-help">At least 8 characters.</p>`
    : `${field('email', 'Email *', '', 'email', 'required maxlength="254" autocomplete="username"')}
       ${field('password', 'Password *', '', 'password', 'required maxlength="128" autocomplete="current-password"')}
       <p class="field-help"><a href="#/forgot-password">Forgot your password?</a></p>`;
  return `${intro}<div class="form-layout"><form id="${register ? 'register-form' : 'login-form'}" class="panel form-panel" data-next="${e(next)}" novalidate>
    <div class="form-error" role="alert" tabindex="-1">${e(notice)}</div>
    <h2>${register ? 'Create your account' : 'Log in'}</h2>${fields}
    <div class="form-actions"><button type="submit" class="btn btn-primary">${register ? 'Create account' : 'Log in'} ${icon('arrow')}</button></div>
    <p class="field-help mt-3">${register
      ? `Already have an account? <a href="#/login${query}">Log in</a>`
      : `New to LearnPath? <a href="#/register${query}">Create an account</a>`}</p>
  </form><aside class="form-aside"><span class="eyebrow">YOUR DATA, WITH YOUR ACCOUNT</span><h2>One atlas,<br><em>wherever you learn.</em></h2>
    <p>Your account keeps your learning path on the LearnPath server. You stay logged in on this tab until you log out or close it.</p>
    <p>Sample data from the standalone demo stays in this browser and is not added to your account.</p>
    <p><a href="#/privacy">How LearnPath handles your data</a></p></aside></div>`;
}

// Password reset (Phase 4): ask for a link, then choose a new password from the link.
export function forgotView({ sent = '' } = {}) {
  const intro = heading('FORGOT YOUR PASSWORD?', 'Let’s get you <em>back in.</em>', 'Enter the email of your account and we’ll send you a link to choose a new password.');
  const body = sent
    ? `<div class="panel form-panel" role="status"><h2>Check your email</h2><p>${e(sent)}</p><p class="field-help mt-3"><a href="#/login">Back to log in</a></p></div>`
    : `<form id="forgot-form" class="panel form-panel" novalidate><div class="form-error" role="alert" tabindex="-1"></div><h2>Reset your password</h2>
      ${field('email', 'Email *', '', 'email', 'required maxlength="254" autocomplete="username"')}
      <div class="form-actions"><button type="submit" class="btn btn-primary">Send reset link ${icon('arrow')}</button></div>
      <p class="field-help mt-3">Remembered it? <a href="#/login">Log in</a></p></form>`;
  return `${intro}<div class="form-layout">${body}<aside class="form-aside"><span class="eyebrow">HOW IT WORKS</span><h2>One link,<br><em>used once.</em></h2>
    <p>The link works once and expires after a short time. Asking again replaces the previous link.</p>
    <p>For your privacy, we show the same message whether or not an account uses that email.</p></aside></div>`;
}

export function resetView({ hasToken = true } = {}) {
  const intro = heading('A FRESH START', 'Choose a <em>new password.</em>', 'After this, every other device is signed out and you’re logged in here.');
  if (!hasToken) return `${intro}<div class="panel form-panel" role="alert"><h2>This link isn’t complete</h2><p>Open the link from your email again, or ask for a new one.</p><p class="field-help mt-3"><a href="#/forgot-password">Ask for a new link</a></p></div>`;
  return `${intro}<div class="form-layout"><form id="reset-form" class="panel form-panel" novalidate><div class="form-error" role="alert" tabindex="-1"></div><h2>New password</h2>
    ${field('password', 'New password *', '', 'password', 'required minlength="8" maxlength="128" autocomplete="new-password"')}
    ${field('confirm', 'Repeat the new password *', '', 'password', 'required minlength="8" maxlength="128" autocomplete="new-password"')}
    <p class="field-help">At least 8 characters.</p>
    <div class="form-actions"><button type="submit" class="btn btn-primary">Save new password ${icon('arrow')}</button></div></form></div>`;
}

// What LearnPath stores and where it goes. Factual: each line matches what the code does
// (see docs/privacy.md for the sources). Reachable before logging in, from the auth screens and
// from Settings.
export function privacyView({ signedIn = false } = {}) {
  const item = (title, text) => `<section class="panel"><h2>${title}</h2>${text}</section>`;
  return `${heading('PRIVACY', 'How LearnPath handles <em>your data.</em>', 'A plain description of what is stored, where it goes, and what you can do about it.')}
  <div class="privacy-notice">
  ${item('What we store', `<ul><li>Your name, email address and time zone. Your password is stored only as a one-way Argon2id hash, never as the password itself.</li><li>Your learning profile: goal, level, known topics, weekly availability and daily goal.</li><li>What you create and do: courses, modules, lessons, notes, quiz attempts, study sessions, study plans, progress and an activity history.</li><li>Transcripts you paste or upload are used only to write your notes and are not shared with other learners.</li><li>If you reset your password: a one-time reset code, stored only in scrambled (hashed) form and useless once used or after 30 minutes.</li><li>Your conversations with Shishpal: your messages and the replies. They stay in your account until you delete them; only your 50 most recently used conversations are kept, and older ones are deleted automatically.</li></ul>`)}
  ${item('Where it is kept', `<p>On the LearnPath server and its database, run by our hosting and database providers. In your browser, the sign-in token is kept in this tab's session storage until you log out or close the tab. The standalone demo keeps its sample workspace in this browser's local storage only.</p>`)}
  ${item('AI and YouTube', `<p>When you ask for AI-generated paths, notes or quizzes, the server sends the course and lesson details needed for that task (titles, descriptions, topics, level, your learning goal and known topics, and a transcript when there is one) to the AI provider, Groq. When you chat with Shishpal, the server sends your message, the recent messages of that conversation, and a short summary of your own learning data (your courses and progress, next lessons, weak quiz topics, study streak and minutes, upcoming plan, and the lesson you have open with your notes summary for it). Your name, email address and password are never sent. AI replies can be wrong, so check important facts. To import videos and fetch captions, the server requests video information from YouTube.</p>`)}
  ${item('What we don’t do', `<p>No advertising, no tracking cookies, no analytics scripts and no selling of data.</p>`)}
  ${item('Your choices', `<ul><li><strong>Download your data:</strong> Settings → Download my data gives you everything stored for your account as a JSON file.</li><li><strong>Delete conversations:</strong> on the Shishpal chat page, delete one conversation or all of them at any time.</li><li><strong>Delete your account:</strong> Settings → Delete my account removes your account and all of its data at once. This cannot be undone. If you shared courses as a tutor, other learners' notes and progress in those courses are removed too.</li></ul>`)}
  <p class="field-help">${signedIn ? '<a href="#/settings">Back to settings</a>' : '<a href="#/login">Back to log in</a>'}</p>
  </div>`;
}

// The server didn't answer while restoring a session: say so and offer a retry. (Never fall
// back to the demo: that would show sample data as if it were the learner's.)
export function unreachableView(message) {
  return `<div class="empty-state"><h1>A little detour.</h1><p>${e(message)}</p>
    ${btn('session-retry', 'Try again', 'btn btn-primary', '', 'refresh')} ${btn('logout', 'Log out', 'btn btn-outline')}</div>`;
}
