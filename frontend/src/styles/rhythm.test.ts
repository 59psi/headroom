/**
 * The design scale every stylesheet keeps to (the 2.88.0 cleanup pass).
 *
 * Before it, 366 of the app's 792 lengths sat off a 4px grid (0.6rem,
 * 0.35rem, 0.85rem…), 41 font sizes were in use, weights ran from 450 to
 * 800, 25 small labels were tracked capitals, and text glyphs (✎ ↻ ✂ ✓ ✗)
 * stood in for icons beside drawn ones. Each was one value typed at a time,
 * so each comes back the same way unless something says no.
 */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { allRules, SRC, walk } from './stylesheetCensus';

const rules = allRules();
const where = (r: { file: string; line: number }) => `${r.file}:${r.line}`;

/** Literal rem/px lengths in a value, skipping anything inside a function. */
function lengthsPx(value: string): number[] {
  if (value.includes('(')) return [];
  return [...value.matchAll(/(-?\d*\.?\d+)(rem|px)\b/g)].map(m => Math.abs(Number(m[1]) * (m[2] === 'rem' ? 16 : 1)));
}

describe('design scale', () => {
  it('padding, margin and gap sit on the 4px grid (2px steps under 5px)', () => {
    const off: string[] = [];
    for (const r of rules) {
      for (const [prop, value] of Object.entries(r.decls)) {
        if (!/^(padding|margin)(-|$)|^(row-|column-)?gap$/.test(prop)) continue;
        for (const px of lengthsPx(value)) {
          const ok = px <= 1 || (px < 4.8 ? px % 2 === 0 : px % 4 === 0);
          if (!ok) off.push(`${where(r)} ${prop}: ${value}`);
        }
      }
    }
    expect(off).toEqual([]);
  });

  it('font sizes come from the type scale', () => {
    const SCALE = new Set([11, 12, 13, 14, 15, 16, 17, 18, 20, 22, 24, 28, 32, 40]);
    const off: string[] = [];
    for (const r of rules) {
      // SVG text sizes are viewBox units, scaled with the chart.
      if ('fill' in r.decls) continue;
      const v = r.decls['font-size'];
      if (!v) continue;
      for (const px of lengthsPx(v)) if (!SCALE.has(px)) off.push(`${where(r)} font-size: ${v}`);
    }
    expect(off).toEqual([]);
  });

  it('weights are 400, 500 or 600', () => {
    const off = rules
      .filter(r => r.decls['font-weight'] && !/^(400|500|600|normal|inherit)( !important)?$/.test(r.decls['font-weight']))
      .map(r => `${where(r)} font-weight: ${r.decls['font-weight']}`);
    expect(off).toEqual([]);
  });

  it('only display type is set in capitals, and nothing in italic', () => {
    // The wordmark, the brand, page titles, the home hero and initials.
    const DISPLAY = /hr-wordmark|navbar-brand|hr-hero|\bh1\b|\.h1\b|hr-acct-avatar/;
    const off = rules
      .filter(r => (r.decls['text-transform'] === 'uppercase' && !r.selectors.some(s => DISPLAY.test(s)))
        || r.decls['font-style'] === 'italic')
      .map(r => `${where(r)} ${r.selectors.join(', ')}`);
    expect(off).toEqual([]);
  });

  it('icons are drawn (ui/Icon), not text glyphs', () => {
    const GLYPH = /[✎↻✂✦◉↶↷▾▸✓✗✕]/;
    const off: string[] = [];
    for (const file of walk(SRC, n => /\.(tsx|css)$/.test(n) && !/\.test\./.test(n))) {
      // Comments may name the glyphs they replaced: blank them, keeping lines.
      const code = readFileSync(file, 'utf8')
        .replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, ' '))
        .replace(/(^|[^:])\/\/.*$/gm, '$1');
      code.split('\n').forEach((text, i) => {
        if (GLYPH.test(text)) off.push(`${file.slice(SRC.length + 1)}:${i + 1}`);
      });
    }
    expect(off).toEqual([]);
  });
});
