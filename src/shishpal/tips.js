// Demo-mode Shishpal: rule-based tips from the learner's saved progress (no AI). `f` is the
// facts object built in companion.js (name, streak, missed, studied, goal, next, weak).
import { plural } from '../plural.js';
let tipIndex = 0;
export function answer(q, f) {
  const t = q.toLowerCase();
  const nextTip = f.next ? `Try “${f.next.title}” next — it’s about ${f.next.minutes} min.` : 'Create a course and I’ll suggest a first lesson.';
  if (/^\s*(hi|hello|hey|hiya|yo|good (morning|afternoon|evening))\b/.test(t)) return `Hey${f.name ? ` ${f.name}` : ''}! Ready to learn something new? ${nextTip}`;
  if (/streak/.test(t)) return f.streak ? `You’re on a ${f.streak}-day streak. One short lesson today keeps it going.` : 'No streak yet — 10 minutes of study today starts one.';
  if (/plan|miss|schedule/.test(t)) return f.missed ? `You have ${f.missed} missed ${f.missed === 1 ? 'task' : 'tasks'}. Open the study planner to reschedule.` : 'Nothing missed. Your plan is on track.';
  if (/goal|time|minute/.test(t)) return f.studied >= f.goal ? 'You’ve reached today’s goal. Anything extra is a bonus.' : `${plural(f.goal - f.studied,'minute')} to today’s goal. ${nextTip}`;
  if (/quiz|weak|review|practice/.test(t)) return f.weak ? `${f.weak.topic} scored ${Math.round(f.weak.score)}% recently. A short practice quiz would help.` : 'No weak topics right now. A practice quiz keeps it that way.';
  const tips = [nextTip, 'Close the video and explain the idea out loud. Then check.', 'Short, regular sessions beat one long one.'];
  return tips[tipIndex++ % tips.length];
}
