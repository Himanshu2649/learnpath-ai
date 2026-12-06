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
       ${field('password', 'Password *', '', 'password', 'required maxlength="128" autocomplete="current-password"')}`;
  return `${intro}<div class="form-layout"><form id="${register ? 'register-form' : 'login-form'}" class="panel form-panel" data-next="${e(next)}" novalidate>
    <div class="form-error" role="alert" tabindex="-1">${e(notice)}</div>
    <h2>${register ? 'Create your account' : 'Log in'}</h2>${fields}
    <div class="form-actions"><button type="submit" class="btn btn-primary">${register ? 'Create account' : 'Log in'} ${icon('arrow')}</button></div>
    <p class="field-help mt-3">${register
      ? `Already have an account? <a href="#/login${query}">Log in</a>`
      : `New to LearnPath? <a href="#/register${query}">Create an account</a>`}</p>
  </form><aside class="form-aside"><span class="eyebrow">YOUR DATA, WITH YOUR ACCOUNT</span><h2>One atlas,<br><em>wherever you learn.</em></h2>
    <p>Your account keeps your learning path on the LearnPath server. You stay logged in on this tab until you log out or close it.</p>
    <p>Sample data from the standalone demo stays in this browser and is not added to your account.</p></aside></div>`;
}

// The server didn't answer while restoring a session: say so and offer a retry. (Never fall
// back to the demo: that would show sample data as if it were the learner's.)
export function unreachableView(message) {
  return `<div class="empty-state"><h1>A little detour.</h1><p>${e(message)}</p>
    ${btn('session-retry', 'Try again', 'btn btn-primary', '', 'refresh')} ${btn('logout', 'Log out', 'btn btn-outline')}</div>`;
}
