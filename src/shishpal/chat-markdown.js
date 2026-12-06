// Safe rendering of Shishpal's replies. The text is untrusted (AI output): it is ESCAPED first,
// then a small Markdown subset becomes markup: ``` fenced code blocks (kept verbatim, escaped,
// with a language class only if the name is plain letters/digits), and everything else through
// the existing escape-first markdown() (headings, **bold**, `code`, - / * lists). No links,
// images or raw HTML are ever produced.
import { e, markdown } from '../components.js';

const FENCE = /^```\s*([A-Za-z0-9+#._-]{0,20})\s*$/;

export function chatMarkdown(text) {
  const out = [];
  let prose = [], code = null;
  const flushProse = () => { if (prose.length) out.push(markdown(prose.join('\n'))); prose = []; };
  for (const line of String(text || '').replace(/\r\n?/g, '\n').split('\n')) {
    const fence = line.trim().match(FENCE);
    if (code) {
      if (fence && !fence[1]) { out.push(codeBlock(code)); code = null; } else code.lines.push(line);
    } else if (fence) { flushProse(); code = { lang: fence[1].toLowerCase(), lines: [] }; }
    else prose.push(line);
  }
  if (code) out.push(codeBlock(code));           // an unclosed fence still renders as code
  flushProse();
  return out.join('');
}

function codeBlock({ lang, lines }) {
  const label = lang ? `<span class="chat-code-lang">${e(lang)}</span>` : '';
  return `<div class="chat-code">${label}<pre><code${lang ? ` class="language-${e(lang)}"` : ''}>${e(lines.join('\n'))}</code></pre></div>`;
}
