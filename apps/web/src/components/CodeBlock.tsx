import React, { useMemo, useState } from "react";
import { WrapText } from "lucide-react";
import { cn, shortSha } from "../lib/utils";
import { CopyButton } from "./ui";

const KEYWORDS = new Set([
  "import",
  "from",
  "export",
  "default",
  "as",
  "def",
  "class",
  "return",
  "if",
  "elif",
  "else",
  "for",
  "while",
  "in",
  "not",
  "and",
  "or",
  "is",
  "with",
  "try",
  "except",
  "finally",
  "raise",
  "pass",
  "break",
  "continue",
  "lambda",
  "yield",
  "async",
  "await",
  "function",
  "const",
  "let",
  "var",
  "new",
  "typeof",
  "instanceof",
  "interface",
  "type",
  "extends",
  "implements",
  "enum",
  "public",
  "private",
  "protected",
  "static",
  "readonly",
  "switch",
  "case",
  "throw",
  "catch",
  "func",
  "package",
  "struct",
  "defer",
  "go",
  "select",
  "fn",
  "pub",
  "use",
  "mod",
  "impl",
  "match",
  "mut",
  "true",
  "false",
  "null",
  "None",
  "True",
  "False",
  "undefined",
  "self",
  "this",
  "SELECT",
  "FROM",
  "WHERE",
  "INSERT",
  "UPDATE",
  "DELETE",
  "JOIN",
  "CREATE",
  "TABLE",
  "RUN",
  "COPY",
  "ENV",
  "CMD",
  "WORKDIR",
  "EXPOSE",
]);

const TOKEN_REGEX =
  /(\/\/.*$|#.*$|<!--.*?-->|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b\d+(?:\.\d+)?\b|@[A-Za-z_][A-Za-z0-9_.-]*|\b[A-Za-z_][A-Za-z0-9_]*(?=\s*\()|\b[A-Za-z_][A-Za-z0-9_]*\b)/;

function detectCommentMode(language?: string): "hash" | "slash" | "none" | "both" {
  const l = (language || "").toLowerCase();
  if (
    l.includes("python") ||
    l.includes("shell") ||
    l.includes("bash") ||
    l.includes("yaml") ||
    l.includes("toml") ||
    l.includes("docker") ||
    l === "py" ||
    l === "sh"
  ) {
    return "hash";
  }
  if (l === "csv" || l === "css" || l === "text" || l === "markdown" || l === "md") {
    return "none";
  }
  if (
    l.includes("javascript") ||
    l.includes("typescript") ||
    l.includes("go") ||
    l.includes("rust") ||
    l.includes("java") ||
    l.includes("csharp") ||
    l === "c" ||
    l === "cpp" ||
    l === "c++" ||
    l.includes("objc") ||
    l.includes("json")
  ) {
    return "slash";
  }
  return "both";
}

function tokenizeLine(line: string, language?: string): React.ReactNode[] {
  const commentMode = detectCommentMode(language);
  const parts: React.ReactNode[] = [];
  let rest = line;
  let key = 0;

  while (rest.length > 0) {
    const match = TOKEN_REGEX.exec(rest);
    if (!match) {
      parts.push(rest);
      break;
    }
    const idx = match.index;
    if (idx > 0) {
      parts.push(rest.slice(0, idx));
    }
    const token = match[0];
    const nextChar = rest[idx + token.length] || "";

    let cls: string | null = null;
    if (
      (token.startsWith("//") && (commentMode === "slash" || commentMode === "both")) ||
      (token.startsWith("#") && (commentMode === "hash" || commentMode === "both")) ||
      token.startsWith("<!--")
    ) {
      cls = "rz-code-comment";
    } else if (
      token.startsWith('"') ||
      token.startsWith("'") ||
      token.startsWith("`")
    ) {
      cls = "rz-code-string";
    } else if (token.startsWith("@")) {
      cls = "rz-code-attr";
    } else if (/^\d/.test(token)) {
      cls = "rz-code-number";
    } else if (KEYWORDS.has(token)) {
      cls = "rz-code-keyword";
    } else if (nextChar === "(") {
      cls = "rz-code-func";
    } else if (/^[A-Z][A-Za-z0-9_]*$/.test(token) && token.length > 1) {
      cls = "rz-code-type";
    }

    if (cls) {
      parts.push(
        <span key={key++} className={cls}>
          {token}
        </span>,
      );
    } else {
      parts.push(token);
    }
    rest = rest.slice(idx + token.length);
  }
  return parts;
}

export function CodeBlock({
  code,
  language,
  filename,
  commitSha,
  startLine = 1,
  highlightLine,
  maxHeight = "560px",
  isDiff = false,
  showLineNumbers = true,
  showHeader = true,
  className,
}: {
  code: string;
  language?: string;
  filename?: string;
  commitSha?: string | null;
  startLine?: number;
  highlightLine?: number | null;
  maxHeight?: string;
  isDiff?: boolean;
  showLineNumbers?: boolean;
  showHeader?: boolean;
  className?: string;
}) {
  const [wrap, setWrap] = useState(false);

  const lines = useMemo(() => code.replace(/\r\n/g, "\n").split("\n"), [code]);
  const lineTokens = useMemo(
    () => (isDiff || lines.length > 1500 ? null : lines.map((line) => tokenizeLine(line, language))),
    [lines, language, isDiff],
  );

  return (
    <div
      className={cn(
        "overflow-hidden rounded-[12px] border border-[var(--border-code)] bg-[var(--bg-code)] shadow-[var(--shadow-sm)]",
        className,
      )}
    >
      {showHeader && (filename || language || commitSha) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-code)] bg-[var(--bg-code-header)] px-3.5 py-2 text-[11px]">
          <div className="flex min-w-0 items-center gap-2">
            {filename && (
              <span className="truncate font-mono font-medium text-[var(--text-primary)]">
                {filename}
              </span>
            )}
            {language && (
              <span className="rounded-md border border-[var(--border-default)] bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                {language}
              </span>
            )}
            {commitSha && (
              <span className="rounded-md border border-[var(--cyan-border)] bg-[var(--cyan-subtle)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--cyan-text)]">
                @{shortSha(commitSha, 10)}
              </span>
            )}
            <span className="tabular-nums text-[var(--text-faint)]">
              {lines.length} {lines.length === 1 ? "line" : "lines"}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setWrap((v) => !v)}
              aria-pressed={wrap}
              title={wrap ? "Disable line wrap" : "Enable line wrap"}
              className={cn(
                "inline-flex h-6 cursor-pointer items-center gap-1 rounded-md border px-2 text-[11px] font-medium transition-colors",
                wrap
                  ? "border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)]"
                  : "border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]",
              )}
            >
              <WrapText className="h-3 w-3" aria-hidden="true" />
              <span className="hidden sm:inline">Wrap</span>
            </button>
            <CopyButton text={code} label="Copy" />
          </div>
        </div>
      )}

      <div
        className="overflow-auto font-mono text-[12px] leading-[1.6]"
        style={{ maxHeight }}
      >
        <pre className="m-0 min-w-full py-2 text-[var(--code-text)]">
          <code>
            {lines.map((line, idx) => {
              const lineNo = startLine + idx;
              const isHighlighted = highlightLine != null && lineNo === highlightLine;
              let diffClass = "";
              if (isDiff) {
                if (line.startsWith("+") && !line.startsWith("+++")) {
                  diffClass = "bg-[var(--diff-add-bg)] text-[var(--diff-add-text)]";
                } else if (line.startsWith("-") && !line.startsWith("---")) {
                  diffClass = "bg-[var(--diff-del-bg)] text-[var(--diff-del-text)]";
                } else if (line.startsWith("@@") || line.startsWith("diff ")) {
                  diffClass = "bg-[var(--diff-hunk-bg)] text-[var(--diff-hunk-text)]";
                }
              }

              return (
                <div
                  key={idx}
                      className={cn(
                        "flex min-w-full px-3",
                        isHighlighted &&
                          "border-l-2 border-l-[var(--accent-bright)] bg-[var(--bg-code-highlight)] pl-[10px]",
                        diffClass,
                      )}
                >
                  {showLineNumbers && (
                    <span
                      aria-hidden="true"
                      className={cn(
                        "tabular-nums mr-4 inline-block w-10 shrink-0 select-none text-right text-[11px] leading-[1.6]",
                        isHighlighted
                          ? "font-semibold text-[var(--accent-text)]"
                          : "text-[var(--code-gutter)]",
                      )}
                    >
                      {lineNo}
                    </span>
                  )}
                  <span className={cn("min-w-0 flex-1", wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre")}>
                    {lineTokens ? lineTokens[idx] : line || " "}
                  </span>
                </div>
              );
            })}
          </code>
        </pre>
      </div>
    </div>
  );
}
