"use client";

import React from "react";

type Props = { content: string };

function safeHref(value: string): string | null {
  try {
    const url = new URL(value);
    return ["http:", "https:", "mailto:"].includes(url.protocol) ? value : null;
  } catch {
    return null;
  }
}

function inlineNodes(source: string, keyPrefix: string): React.ReactNode[] {
  const pattern = /(\*\*[^*]+\*\*|__[^_]+__|~~[^~]+~~|\*[^*\n]+\*|_[^_\n]+_|\x60[^\x60]+\x60|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g;
  const output: React.ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(source)) !== null) {
    if (match.index > cursor) output.push(source.slice(cursor, match.index));
    const token = match[0];
    const key = keyPrefix + "-" + index++;
    if (token.startsWith("**") || token.startsWith("__")) {
      output.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("~~")) {
      output.push(<del key={key}>{token.slice(2, -2)}</del>);
    } else if (token.startsWith("*") || token.startsWith("_")) {
      output.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else if (token.startsWith("`")) {
      output.push(<code className="inline-code" key={key}>{token.slice(1, -1)}</code>);
    } else {
      const link = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/.exec(token);
      const href = link ? safeHref(link[2]) : null;
      output.push(href && link ? <a href={href} target="_blank" rel="noreferrer" key={key}>{link[1]}</a> : token);
    }
    cursor = match.index + token.length;
  }
  if (cursor < source.length) output.push(source.slice(cursor));
  return output;
}

export default function MarkdownText({ content }: Props) {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    if (line.startsWith("```")) {
      const language = line.slice(3).trim();
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      if (i < lines.length) i++;
      blocks.push(<pre className="code-block" key={key++}><code data-language={language || undefined}>{code.join("\n")}</code></pre>);
      continue;
    }

    const heading = /^(#{1,6})\s+(.+)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const children = inlineNodes(heading[2], "h" + key);
      const props = { key: key++ };
      if (level === 1) blocks.push(<h1 {...props}>{children}</h1>);
      else if (level === 2) blocks.push(<h2 {...props}>{children}</h2>);
      else if (level === 3) blocks.push(<h3 {...props}>{children}</h3>);
      else blocks.push(<h4 {...props}>{children}</h4>);
      i++;
      continue;
    }

    if (/^\s*([-*_])\1\1+\s*$/.test(line)) {
      blocks.push(<hr key={key++} />);
      i++;
      continue;
    }

    if (/^\s*>/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) quote.push(lines[i++].replace(/^\s*>\s?/, ""));
      blocks.push(<blockquote key={key++}>{quote.map((part, n) => <p key={n}>{inlineNodes(part, "q" + key + n)}</p>)}</blockquote>);
      continue;
    }

    const unordered = /^\s*[-*+]\s+(.+)$/.exec(line);
    const ordered = /^\s*\d+[.)]\s+(.+)$/.exec(line);
    if (unordered || ordered) {
      const isOrdered = Boolean(ordered);
      const items: string[] = [];
      while (i < lines.length) {
        const item = isOrdered ? /^\s*\d+[.)]\s+(.+)$/.exec(lines[i]) : /^\s*[-*+]\s+(.+)$/.exec(lines[i]);
        if (!item) break;
        items.push(item[1]);
        i++;
      }
      const children = items.map((item, n) => <li key={n}>{inlineNodes(item, "li" + key + n)}</li>);
      blocks.push(isOrdered ? <ol key={key++}>{children}</ol> : <ul key={key++}>{children}</ul>);
      continue;
    }

    const paragraph: string[] = [line];
    i++;
    while (i < lines.length && lines[i].trim() && !/^(#{1,6})\s|^\x60\x60\x60|^\s*>|^\s*[-*+]\s+|^\s*\d+[.)]\s+/.test(lines[i])) {
      paragraph.push(lines[i++]);
    }
    blocks.push(<p key={key++}>{inlineNodes(paragraph.join("\n"), "p" + key)}</p>);
  }
  return <div className="markdown-body">{blocks}</div>;
}
