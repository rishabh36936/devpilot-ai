import { Children, isValidElement, useState, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import hljs from "highlight.js/lib/common";
import { Check, Copy } from "lucide-react";

interface MarkdownProps {
  text: string;
  onCite?: (n: number) => void;
}

const CITE = /\[S(\d+)\]/g;

// Replace [S1] markers with clickable chips that open the source panel.
function withCitations(children: ReactNode, onCite?: (n: number) => void): ReactNode {
  if (!onCite) return children;
  return Children.map(children, (child) => {
    if (typeof child !== "string") return child;
    const parts: ReactNode[] = [];
    let last = 0;
    for (const match of child.matchAll(CITE)) {
      const start = match.index ?? 0;
      if (start > last) parts.push(child.slice(last, start));
      const n = Number(match[1]);
      parts.push(
        <button key={start} type="button" className="cite-chip" onClick={() => onCite(n)} aria-label={"Show source S" + n}>
          S{n}
        </button>,
      );
      last = start + match[0].length;
    }
    if (last === 0) return child;
    if (last < child.length) parts.push(child.slice(last));
    return parts;
  });
}

function CodeBlock({ code, language }: { code: string; language: string }) {
  const [copied, setCopied] = useState(false);
  const highlighted = language && hljs.getLanguage(language) ? hljs.highlight(code, { language }).value : "";
  const html = highlighted || hljs.highlightAuto(code).value;

  async function copy() {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className="code-block">
      <div className="code-block__bar">
        <span className="code-block__lang">{language || "text"}</span>
        <button type="button" className="icon-btn" onClick={copy} aria-label="Copy code">
          {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
        </button>
      </div>
      <pre className="code-block__pre">
        <code className="hljs" dangerouslySetInnerHTML={{ __html: html }} />
      </pre>
    </div>
  );
}

export function Markdown({ text, onCite }: MarkdownProps) {
  const components: Components = {
    p: ({ children }) => <p>{withCitations(children, onCite)}</p>,
    li: ({ children }) => <li>{withCitations(children, onCite)}</li>,
    td: ({ children }) => <td>{withCitations(children, onCite)}</td>,
    a: ({ href, children }) => (
      <a href={href} target="_blank" rel="noreferrer noopener">
        {children}
      </a>
    ),
    pre: ({ children }) => {
      // Fenced code arrives as <pre><code class="language-x">; render it through CodeBlock instead.
      const child = Children.only(children);
      if (isValidElement<{ className?: string; children?: ReactNode }>(child)) {
        const match = /language-([\w+-]+)/.exec(child.props.className ?? "");
        const code = String(child.props.children ?? "").replace(/\n$/, "");
        return <CodeBlock code={code} language={match?.[1] ?? ""} />;
      }
      return <pre>{children}</pre>;
    },
  };
  return (
    <div className="markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components} skipHtml>
        {text}
      </ReactMarkdown>
    </div>
  );
}
