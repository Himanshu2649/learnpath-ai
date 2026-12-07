// Tutor sharing with invite codes (Option B, docs/tutor-sharing.md), connected mode only.
//
// - A tutor who owns a course sees a sharing panel on it: turn sharing on (the course gets an
//   invite code), copy the code, replace it, or stop sharing. Learners are counted, never named.
// - Anyone can join a shared course from the course list with the code; a member can leave.
//
// V.ui.sharing[courseId] = { status: 'loading' | 'ready' | 'error', data, error }.

import { KINDS } from './api/errors.js';
import { btn, field } from './components.js';

export const JOIN_FORM = 'join-form';

export function createSharingActions(deps) {
  const { V, courses, toast, render, navigate, confirmDialog, showModal, closeModal, busy,
    validation, route, refreshCourse, loadWorkspace, e } = deps;
  V.ui.sharing = V.ui.sharing || {};

  const isTutorOwner = course => course?.access === 'owner' && V.ui.account?.role === 'tutor';

  async function load(courseId) {
    V.ui.sharing[courseId] = { ...(V.ui.sharing[courseId] || {}), status: 'loading' };
    try {
      V.ui.sharing[courseId] = { status: 'ready', data: await courses.sharing(courseId) };
    } catch (error) {
      if (error.kind === KINDS.ABORTED) return;
      V.ui.sharing[courseId] = { status: 'error', error: error.userMessage };
    }
    if (route().parts[1] === courseId) render();
  }

  // Load the panel's data when a tutor opens one of their own courses.
  function onRoute() {
    const { parts } = route();
    if (parts[0] !== 'course' || !parts[1]) return;
    const course = V.getCourse(parts[1]);
    if (isTutorOwner(course) && !V.ui.sharing[course.id]) load(course.id);
  }

  async function once(el, work) {
    if (el) { el.disabled = true; el.setAttribute('aria-busy', 'true'); }
    try { await work(); } finally { if (el?.isConnected) { el.disabled = false; el.removeAttribute('aria-busy'); } }
  }

  const failed = error => { if (error.kind !== KINDS.ABORTED) toast(error.userMessage, true); };

  async function setShared(courseId, on) {
    await courses.setShared(courseId, on);
    await refreshCourse(courseId);
    await load(courseId);
  }

  function joinDialog() {
    showModal('Join your tutor’s course.', `<form id="${JOIN_FORM}" novalidate><div class="form-error" role="alert" tabindex="-1"></div><p class="dialog-description">Enter the invite code your tutor gave you. Capitals, spaces and dashes don’t matter.</p>${field('code', 'Invite code *', '', 'text', 'required maxlength="40" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="XXXX-XXXX-XXXX"')}<div class="dialog-actions">${btn('modal-close', 'Cancel', 'btn btn-outline')}<button type="submit" class="btn btn-primary">Join course</button></div></form>`, form => submitJoin(form));
  }

  async function submitJoin(form) {
    const code = String(new FormData(form).get('code') || '').trim();
    if (!validation(form, code.replace(/[\s-]/g, '').length >= 4 ? {} : { code: 'Enter the invite code from your tutor.' })) return;
    busy(form, true, 'Joining…');
    try {
      const joined = await courses.join(code);
      closeModal();
      await loadWorkspace();
      navigate(`course/${joined.courseId}`);
      toast(joined.alreadyMember ? `You’re already in ${joined.title}.` : `You joined ${joined.title}.`);
    } catch (error) {
      busy(form, false);
      if (error.kind === KINDS.ABORTED) return;
      const box = form.querySelector('.form-error');
      box.textContent = error.userMessage;
      box.focus();
    }
  }

  const actions = {
    'course-join': () => joinDialog(),

    'course-leave': el => {
      const course = V.getCourse(el.dataset.id);
      if (!course) return;
      confirmDialog('Leave this course?', `You’ll stop seeing <strong>${e(course.title)}</strong> and your study plan stops scheduling it. Your progress and notes are kept: join again with the code to pick up where you left off.`, async () => {
        try {
          await courses.leave(course.id);
          await loadWorkspace();
          navigate('courses');
          toast('You left the course.');
        } catch (error) { failed(error); }
      }, 'Leave course', true);
    },

    'share-on': el => once(el, async () => {
      try { await setShared(el.dataset.id, true); toast('Sharing is on. Give learners the invite code.'); } catch (error) { failed(error); }
    }),

    'share-off': el => {
      const id = el.dataset.id;
      confirmDialog('Stop sharing this course?', 'Learners who joined lose access and the invite code stops working. If you share it again, they get access back and there’s a new code.', async () => {
        try { await setShared(id, false); toast('Sharing is off.'); } catch (error) { failed(error); }
      }, 'Stop sharing', true);
    },

    'share-new-code': el => {
      const id = el.dataset.id;
      confirmDialog('Replace the invite code?', 'The current code stops working straight away. Learners who already joined keep access.', async () => {
        try { V.ui.sharing[id] = { status: 'ready', data: await courses.newInviteCode(id) }; render(); toast('New invite code ready.'); } catch (error) { failed(error); }
      }, 'Replace code');
    },

    'share-copy': async el => {
      const code = V.ui.sharing[el.dataset.id]?.data?.inviteCode;
      if (!code) return;
      try { await navigator.clipboard.writeText(code); toast('Invite code copied.'); } catch { toast(`Copy the code: ${code}`); }
    },

    'share-retry': el => load(el.dataset.id),
  };

  return { actions, onRoute, isTutorOwner, load };
}
