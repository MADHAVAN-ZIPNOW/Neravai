import type { ReactNode } from 'react';
import { ArtifactCard } from '../modules/assistant/components/artifact-card';
import { parseArtifactInfo } from '../modules/assistant/lib/artifacts';

/**
 * Shows Claude's formatted text (Markdown subset: headings, bold, italic, inline code, bullet and numbered lists, links, tables as
 * plain rows, fenced code). Built from React elements only, never raw HTML, so text in a reply can never inject markup. A fenced block that opens with
 * ```artifact (a page, tool, diagram, slides, document, email or code Claude made) becomes an ArtifactCard; its page content only ever runs in a sandboxed frame.
 */
const INLINE = /(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s)<]+)/g;

function inline(line: string): ReactNode[] {
  return line.split(INLINE).map((part, index) => {
    if (index % 2 === 0) return part;
    if (part.startsWith('**')) return <strong key={index} className="font-semibold">{part.slice(2, -2)}</strong>;
    if (part.startsWith('`')) return <code key={index} className="rounded bg-[#f3f2f1] px-1 text-[13px]">{part.slice(1, -1)}</code>;
    if (part.startsWith('[')) {
      const [, label, href] = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(part) ?? [];
      return <a key={index} href={href} target="_blank" rel="noreferrer noopener" className="text-[#0f6cbd] underline">{label}</a>;
    }
    if (part.startsWith('http')) return <a key={index} href={part} target="_blank" rel="noreferrer noopener" className="break-all text-[#0f6cbd] underline">{part}</a>;
    return <em key={index}>{part.slice(1, -1)}</em>;
  });
}

type Block = { kind: 'p' | 'h' | 'ul' | 'ol' | 'table' | 'code'; lines: string[]; level?: number; info?: string; closed?: boolean };

function blocks(source: string): Block[] {
  const out: Block[] = [];
  let fence: Block | null = null;
  for (const raw of source.replace(/\r/g, '').split('\n')) {
    if (fence) {
      if (/^\s*```\s*$/.test(raw)) {
        fence.closed = true;
        fence = null;
      } else fence.lines.push(raw);
      continue;
    }
    const opening = /^\s*```(.*)$/.exec(raw);
    if (opening) {
      fence = { kind: 'code', lines: [], info: opening[1].trim(), closed: false };
      out.push(fence);
      continue;
    }
    const line = raw.trimEnd();
    const last = out[out.length - 1];
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    const bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
    const numbered = /^\s*\d+[.)]\s+(.*)$/.exec(line);
    if (!line.trim()) out.push({ kind: 'p', lines: [] });
    else if (heading) out.push({ kind: 'h', lines: [heading[2]], level: heading[1].length });
    else if (/^\s*\|?\s*:?-{3,}/.test(line)) continue; // table divider row
    else if (line.trim().startsWith('|')) last?.kind === 'table' ? last.lines.push(line) : out.push({ kind: 'table', lines: [line] });
    else if (bullet) last?.kind === 'ul' ? last.lines.push(bullet[1]) : out.push({ kind: 'ul', lines: [bullet[1]] });
    else if (numbered) last?.kind === 'ol' ? last.lines.push(numbered[1]) : out.push({ kind: 'ol', lines: [numbered[1]] });
    else if (last?.kind === 'p' && last.lines.length > 0) last.lines.push(line);
    else out.push({ kind: 'p', lines: [line] });
  }
  return out.filter((b) => b.lines.length > 0);
}

export function RichText({ text }: { text: string }) {
  return (
    <div className="space-y-2.5 break-words text-sm leading-6 text-[#201f1e]">
      {blocks(text).map((block, index) => {
        if (block.kind === 'code') {
          const info = parseArtifactInfo(block.info ?? '');
          const source = block.lines.join('\n');
          return info ? <ArtifactCard key={index} info={info} source={source} closed={block.closed === true} renderText={(value) => <RichText text={value} />} />
            : <pre key={index} className="overflow-x-auto rounded-lg bg-[#f3f2f1] p-3 text-[13px] leading-5"><code>{source}</code></pre>;
        }
        if (block.kind === 'h') {
          return <p key={index} className={`font-semibold text-[#201f1e] ${block.level === 1 ? 'text-base' : 'text-[15px]'}`}>{inline(block.lines[0])}</p>;
        }
        if (block.kind === 'ul' || block.kind === 'ol') {
          const List = block.kind === 'ul' ? 'ul' : 'ol';
          return (
            <List key={index} className={`space-y-1 pl-5 ${block.kind === 'ul' ? 'list-disc' : 'list-decimal'}`}>
              {block.lines.map((item, i) => <li key={i}>{inline(item)}</li>)}
            </List>
          );
        }
        if (block.kind === 'table') {
          return (
            <div key={index} className="overflow-hidden rounded-lg border border-[#e1dfdd]">
              {block.lines.map((row, i) => (
                <div key={i} className={`grid gap-3 px-3 py-1.5 ${i === 0 ? 'bg-[#f3f2f1] font-semibold' : 'border-t border-[#f3f2f1]'}`}
                  style={{ gridTemplateColumns: `repeat(${row.split('|').filter((c) => c.trim()).length}, minmax(0, 1fr))` }}>
                  {row.split('|').map((c) => c.trim()).filter(Boolean).map((cell, j) => <span key={j}>{inline(cell)}</span>)}
                </div>
              ))}
            </div>
          );
        }
        return <p key={index}>{block.lines.flatMap((l, i) => (i ? [<br key={`b${i}`} />, ...inline(l)] : inline(l)))}</p>;
      })}
    </div>
  );
}
