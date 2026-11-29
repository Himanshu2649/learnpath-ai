// Phase 10C: the course page says where its path came from, without overclaiming AI.
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.window = globalThis;
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
const V = await import('../src/views.js');
const { state } = await import('../src/store.js');

const lesson = (sample = false) => ({ id: 'l1', title: 'L', status: 'not-started', minutes: 10, videoMinutes: 10, topicIds: ['T'], prerequisites: [], objectives: [], sample, notes: null });
function badges(course) {
  state.courses = [{ id: 'c1', title: 'C', subject: 'S', description: '', difficulty: 'Beginner', color: 'sage', prerequisites: [], modules: [{ id: 'm1', title: 'M', locked: false, lessons: [lesson(course.sampleLessons)] }], goal: null, ...course }];
  const html = V.courseDetail('c1');
  return [...html.matchAll(/<span class="pill ([^"]*)">([^<]*)<\/span>/g)].map(m => m[2])
    .filter(text => /path|curriculum|videos/i.test(text));
}

test('Demo mode keeps its sample badge', () => {
  V.ui.connected = false;
  assert.deepEqual(badges({}), ['Sample curriculum']);
});

test('Connected: the recorded source, and "AI unavailable" only when AI was wanted and failed', () => {
  V.ui.connected = true;
  assert.deepEqual(badges({ pathSource: 'ai' }), ['AI-designed path']);
  assert.deepEqual(badges({ pathSource: 'template', pathFallbackReason: 'schema_mismatch' }), ['Sample curriculum · AI unavailable']);
  assert.deepEqual(badges({ pathSource: 'template', pathFallbackReason: 'ai_not_configured' }), ['Sample curriculum']);
  assert.deepEqual(badges({ pathSource: 'playlist', pathFallbackReason: 'timeout' }), ['From your videos · AI unavailable']);
  assert.deepEqual(badges({ pathSource: 'playlist_ai' }), ['From your videos · grouped by AI']);
});

test('Connected, unknown source (built before it was recorded): no AI claim is invented', () => {
  V.ui.connected = true;
  assert.deepEqual(badges({ pathSource: null, sampleLessons: false }), []);
  assert.deepEqual(badges({ pathSource: null, sampleLessons: true }), ['Sample curriculum']);
  V.ui.connected = false;
});
