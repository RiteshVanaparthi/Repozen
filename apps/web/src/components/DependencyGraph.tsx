import { useMemo, useState } from "react";
import { ArrowRight, GitFork, List } from "lucide-react";
import { cn } from "../lib/utils";
import { Badge, Card, CardHeader, EmptyState } from "./ui";

export interface GraphNode {
  id: string;
  name: string;
  version: string | null;
  direct: boolean;
  vulnerable: boolean;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
}

export function DependencyGraph({
  nodes,
  edges,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
}) {
  const [mode, setMode] = useState<"visual" | "edges">("visual");
  const [onlyVulnerable, setOnlyVulnerable] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const nodeById = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  const filtered = useMemo(() => {
    if (!onlyVulnerable) {
      return { nodes, edges };
    }
    const keepIds = new Set<string>();
    nodes.forEach((n) => {
      if (n.vulnerable) keepIds.add(n.id);
    });
    // Include parents that introduce vulnerable packages
    let added = true;
    while (added) {
      added = false;
      for (const e of edges) {
        if (keepIds.has(e.target) && !keepIds.has(e.source)) {
          keepIds.add(e.source);
          added = true;
        }
      }
    }
    return {
      nodes: nodes.filter((n) => keepIds.has(n.id)),
      edges: edges.filter((e) => keepIds.has(e.source) && keepIds.has(e.target)),
    };
  }, [nodes, edges, onlyVulnerable]);

  // Compute simple deterministic layered layout (direct -> transitive depth)
  const layout = useMemo(() => {
    const capNodes = filtered.nodes.slice(0, 48);
    const capIds = new Set(capNodes.map((n) => n.id));
    const capEdges = filtered.edges.filter((e) => capIds.has(e.source) && capIds.has(e.target));

    const colDirect = capNodes.filter((n) => n.direct);
    const colTransitive = capNodes.filter((n) => !n.direct);
    // Further split transitive into intermediate (has outgoing edge) and leaf
    const hasOut = new Set(capEdges.map((e) => e.source));
    const colMid = colTransitive.filter((n) => hasOut.has(n.id));
    const colLeaf = colTransitive.filter((n) => !hasOut.has(n.id));

    const columns = [colDirect, colMid, colLeaf].filter((c) => c.length > 0);
    if (columns.length === 0) return { width: 640, height: 180, positions: new Map(), edges: [] as GraphEdge[] };

    const nodeW = 168;
    const nodeH = 38;
    const colGap = 92;
    const rowGap = 14;
    const padX = 28;
    const padY = 24;

    const maxRows = Math.max(...columns.map((c) => c.length), 1);
    const width = padX * 2 + columns.length * nodeW + (columns.length - 1) * colGap;
    const height = Math.max(200, padY * 2 + maxRows * nodeH + (maxRows - 1) * rowGap);

    const positions = new Map<string, { x: number; y: number; w: number; h: number; node: GraphNode }>();
    columns.forEach((col, cIdx) => {
      const colTotalH = col.length * nodeH + (col.length - 1) * rowGap;
      const offsetY = padY + (height - padY * 2 - colTotalH) / 2;
      col.forEach((node, rIdx) => {
        positions.set(node.id, {
          x: padX + cIdx * (nodeW + colGap),
          y: offsetY + rIdx * (nodeH + rowGap),
          w: nodeW,
          h: nodeH,
          node,
        });
      });
    });

    return { width, height, positions, edges: capEdges, truncated: filtered.nodes.length > 48 };
  }, [filtered]);

  const selectedNode = useMemo(() => {
    if (!selectedNodeId) return null;
    const found = filtered.nodes.find((n) => n.id === selectedNodeId);
    return found || null;
  }, [selectedNodeId, filtered.nodes]);
  const connected = useMemo(() => {
    if (!selectedNodeId) return { parents: [] as GraphNode[], children: [] as GraphNode[] };
    const parents = edges
      .filter((e) => e.target === selectedNodeId)
      .map((e) => nodeById.get(e.source))
      .filter((n): n is GraphNode => Boolean(n));
    const children = edges
      .filter((e) => e.source === selectedNodeId)
      .map((e) => nodeById.get(e.target))
      .filter((n): n is GraphNode => Boolean(n));
    return { parents, children };
  }, [selectedNodeId, edges, nodeById]);

  if (edges.length === 0) {
    return (
      <EmptyState
        compact
        icon={<GitFork className="h-5 w-5" />}
        title="No dependency graph edges available"
        description="Lockfile parent-to-child relationships appear here once indexed from package-lock.json, yarn.lock, pnpm-lock.yaml, or poetry.lock."
      />
    );
  }

  return (
    <Card variant="glass" className="overflow-hidden">
      <CardHeader
        title="Dependency Introduction Graph"
        description={`${nodes.length} packages · ${edges.length} lockfile resolution edges`}
        icon={<GitFork className="h-4 w-4 text-[var(--cyan-text)]" />}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex cursor-pointer items-center gap-1.5 text-xs text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={onlyVulnerable}
                onChange={(e) => setOnlyVulnerable(e.target.checked)}
                className="accent-[var(--accent)]"
              />
              <span>Vulnerable paths only</span>
            </label>
            <div className="inline-flex rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-0.5">
              <button
                type="button"
                onClick={() => setMode("visual")}
                aria-pressed={mode === "visual"}
                className={cn(
                  "inline-flex cursor-pointer items-center gap-1 rounded px-2 py-1 text-[11px] font-medium",
                  mode === "visual"
                    ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]",
                )}
              >
                <GitFork className="h-3 w-3" />
                Graph
              </button>
              <button
                type="button"
                onClick={() => setMode("edges")}
                aria-pressed={mode === "edges"}
                className={cn(
                  "inline-flex cursor-pointer items-center gap-1 rounded px-2 py-1 text-[11px] font-medium",
                  mode === "edges"
                    ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]",
                )}
              >
                <List className="h-3 w-3" />
                Edges
              </button>
            </div>
          </div>
        }
      />

      {filtered.nodes.length === 0 ? (
        <div className="p-8 text-center text-xs text-[var(--text-muted)]">
          No vulnerable dependency paths detected in this graph.
        </div>
      ) : mode === "visual" ? (
        <div className="space-y-0">
          <div className="bg-tech-grid overflow-auto bg-[var(--bg-inset)] p-3">
            <svg
              viewBox={`0 0 ${layout.width} ${layout.height}`}
              style={{ maxWidth: `${layout.width}px` }}
              className="mx-auto block h-auto max-h-[440px] w-full"
              role="img"
              aria-label="Layered dependency introduction graph"
            >
              {/* Edges */}
              {layout.edges.map((edge) => {
                const src = layout.positions.get(edge.source);
                const tgt = layout.positions.get(edge.target);
                if (!src || !tgt) return null;
                const x1 = src.x + src.w;
                const y1 = src.y + src.h / 2;
                const x2 = tgt.x;
                const y2 = tgt.y + tgt.h / 2;
                const mx = (x1 + x2) / 2;
                const isSelectedEdge =
                  selectedNodeId === edge.source || selectedNodeId === edge.target;
                const isVulnEdge = tgt.node.vulnerable;
                return (
                  <path
                    key={edge.id}
                    d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                    fill="none"
                    stroke={
                      isVulnEdge
                        ? "var(--sev-critical)"
                        : isSelectedEdge
                          ? "var(--accent)"
                          : "var(--border-strong)"
                    }
                    strokeWidth={isSelectedEdge || isVulnEdge ? 1.8 : 1.1}
                    strokeOpacity={
                      selectedNodeId && !isSelectedEdge ? 0.2 : isVulnEdge ? 0.85 : 0.7
                    }
                  />
                );
              })}

              {/* Nodes */}
              {Array.from(layout.positions.values()).map(({ x, y, w, h, node }) => {
                const isSelected = selectedNodeId === node.id;
                const label = `${node.name}${node.version ? `@${node.version}` : ""}`;
                const truncated = label.length > 22 ? `${label.slice(0, 21)}…` : label;
                return (
                  <g
                    key={node.id}
                    transform={`translate(${x}, ${y})`}
                    role="button"
                    tabIndex={0}
                    aria-label={`${label}, ${node.direct ? "direct" : "transitive"}${node.vulnerable ? ", vulnerable" : ""}`}
                    aria-pressed={isSelected}
                    onClick={() =>
                      setSelectedNodeId((prev) => (prev === node.id ? null : node.id))
                    }
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelectedNodeId((prev) => (prev === node.id ? null : node.id));
                      }
                    }}
                    className="cursor-pointer focus:outline-none"
                  >
                    <rect
                      width={w}
                      height={h}
                      rx={6}
                      fill={
                        node.vulnerable
                          ? "var(--sev-critical-bg)"
                          : isSelected
                            ? "var(--accent-subtle)"
                            : "var(--bg-surface)"
                      }
                      stroke={
                        node.vulnerable
                          ? "var(--sev-critical)"
                          : isSelected
                            ? "var(--accent)"
                            : node.direct
                              ? "var(--cyan-border)"
                              : "var(--border-default)"
                      }
                      strokeWidth={isSelected ? 2 : 1.1}
                    />
                    <text
                      x={10}
                      y={16}
                      fontSize={11}
                      fontWeight={600}
                      fontFamily="ui-monospace, Menlo, Consolas, monospace"
                      fill={
                        node.vulnerable ? "var(--sev-critical-text)" : "var(--text-primary)"
                      }
                    >
                      {truncated}
                    </text>
                    <text
                      x={10}
                      y={30}
                      fontSize={9.5}
                      fill="var(--text-muted)"
                    >
                      {node.direct ? "direct" : "transitive"}
                      {node.vulnerable ? " · vulnerable" : ""}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] px-4 py-2 text-[11px] text-[var(--text-muted)]">
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs border border-[var(--cyan-border)] bg-[var(--bg-surface)]" />
                Direct
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs border border-[var(--border-default)] bg-[var(--bg-surface)]" />
                Transitive
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-xs border border-[var(--sev-critical)] bg-[var(--sev-critical-bg)]" />
                Vulnerable
              </span>
            </div>
            {layout.truncated && (
              <span>Showing first 48 of {filtered.nodes.length} nodes (switch to Edges view for more).</span>
            )}
          </div>

          {selectedNode && (
            <div className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono font-semibold text-[var(--text-primary)]">
                  {selectedNode.name}
                  {selectedNode.version ? `@${selectedNode.version}` : ""}
                </span>
                <Badge tone={selectedNode.direct ? "cyan" : "neutral"}>
                  {selectedNode.direct ? "Direct" : "Transitive"}
                </Badge>
                {selectedNode.vulnerable && <Badge tone="danger">Vulnerable</Badge>}
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 text-[11px] sm:grid-cols-2">
                <div>
                  <span className="text-[var(--text-faint)]">Introduced by: </span>
                  {connected.parents.length > 0
                    ? connected.parents.map((p) => p.name).join(", ")
                    : "Root manifest"}
                </div>
                <div>
                  <span className="text-[var(--text-faint)]">Pulls in: </span>
                  {connected.children.length > 0
                    ? connected.children.slice(0, 8).map((c) => c.name).join(", ")
                    : "None"}
                </div>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="grid gap-2 p-4 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.edges.slice(0, 36).map((edge) => {
            const src = nodeById.get(edge.source);
            const tgt = nodeById.get(edge.target);
            if (!src || !tgt) return null;
            return (
              <div
                key={edge.id}
                className={cn(
                  "flex items-center justify-between gap-2 rounded-md border px-3 py-2 font-mono text-[11px]",
                  tgt.vulnerable
                    ? "border-[var(--sev-critical-border)] bg-[var(--sev-critical-bg)]"
                    : "border-[var(--border-default)] bg-[var(--bg-inset)]",
                )}
              >
                <span className="truncate text-[var(--text-secondary)]">
                  {src.name}
                  {src.version ? `@${src.version}` : ""}
                </span>
                <ArrowRight className="h-3 w-3 shrink-0 text-[var(--text-faint)]" aria-hidden="true" />
                <span
                  className={cn(
                    "truncate font-semibold",
                    tgt.vulnerable ? "text-[var(--sev-critical-text)]" : "text-[var(--text-primary)]",
                  )}
                >
                  {tgt.name}
                  {tgt.version ? `@${tgt.version}` : ""}
                </span>
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}
