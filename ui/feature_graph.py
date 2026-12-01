#!/usr/bin/env python3
"""Build a feature graph from a prepared training CSV (the trainer's subset.csv).

One node per input feature; an edge links two features whose values move together
(absolute Pearson correlation). Writes two files next to the input:

  features.csv       name,x,y,community,degree   - read by the ES-HyperNEAT experiment
  feature_edges.csv  a,b,weight                  - for inspection and plotting

The ES experiment (ExperimentType 4) uses features.csv to place its input nodes, so
related features sit near each other, and to tell the CPPN each feature's community
and degree. Build it from training rows only, never from test rows.

Usage:
  python3 ui/feature_graph.py path/to/subset.csv [--k 5] [--min-sim 0.1] [--plot]

Needs numpy and networkx (and matplotlib for --plot).
"""
import argparse
import csv
import os

import networkx as nx
import numpy as np


def load_features(path):
    """Feature names and values: every column before the first 'labels' column."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    header = rows[0]
    pivot = next((i for i, h in enumerate(header) if "labels" in h), len(header))
    data = [r[:pivot] for r in rows[1:] if len(r) == len(header)]
    return header[:pivot], np.array(data, dtype=float)


def build_graph(names, X, k=5, min_sim=0.1):
    """Link each feature to its k most correlated features (at least min_sim)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        sim = np.abs(np.corrcoef(X, rowvar=False))
    sim = np.atleast_2d(np.nan_to_num(sim))  # a constant column correlates with nothing
    np.fill_diagonal(sim, 0.0)

    G = nx.Graph()
    G.add_nodes_from(range(len(names)))
    for i in range(len(names)):
        for j in np.argsort(-sim[i])[:k]:
            if sim[i, j] >= min_sim:
                G.add_edge(i, int(j), weight=float(sim[i, j]))
    return G


def describe(G, seed=1):
    """Per-node (x, y, community, degree). x and y are scaled to [-1, 1]."""
    groups = nx.community.louvain_communities(G, weight="weight", seed=seed)
    groups = sorted(groups, key=lambda g: (-len(g), min(g)))  # community 0 is the largest
    community = {n: c for c, g in enumerate(groups) for n in g}

    pos = nx.spring_layout(G, weight="weight", seed=seed, iterations=300)
    xy = np.array([pos[n] for n in G.nodes])
    # Scale to the linked features. An unlinked feature is pushed far from the rest,
    # and scaling to it would squeeze every other feature into one corner; it is
    # clipped to the border instead.
    linked = [i for i, n in enumerate(G.nodes) if G.degree(n) > 0] or list(range(len(xy)))
    lo, hi = xy[linked].min(axis=0), xy[linked].max(axis=0)
    span = np.where(hi > lo, hi - lo, 1.0)
    xy = np.clip(2.0 * (xy - lo) / span - 1.0, -1.0, 1.0)

    return [(float(xy[i, 0]), float(xy[i, 1]), community[n], G.degree(n)) for i, n in enumerate(G.nodes)]


def write_files(names, G, info, out_dir):
    with open(os.path.join(out_dir, "features.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["name", "x", "y", "community", "degree"])
        for name, (x, y, c, d) in zip(names, info):
            w.writerow([name, "%.6f" % x, "%.6f" % y, c, d])
    with open(os.path.join(out_dir, "feature_edges.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["a", "b", "weight"])
        for a, b, d in sorted(G.edges(data=True), key=lambda e: -e[2]["weight"]):
            w.writerow([names[a], names[b], "%.4f" % d["weight"]])


def plot(names, G, info, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(11, 9))
    for a, b, d in G.edges(data=True):
        ax.plot([info[a][0], info[b][0]], [info[a][1], info[b][1]],
                color="0.6", linewidth=0.5 + 2.5 * d["weight"], alpha=0.6, zorder=1)
    ax.scatter([p[0] for p in info], [p[1] for p in info], c=[p[2] for p in info],
               cmap="tab10", s=[60 + 25 * p[3] for p in info], edgecolors="black", zorder=2)
    for name, (x, y, _, _) in zip(names, info):
        ax.annotate(name, (x, y), xytext=(5, 5), textcoords="offset points", fontsize=7)
    ax.set_title("Feature graph: color = community, size = degree, line width = |correlation|")
    ax.set_xticks([])
    ax.set_yticks([])
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def build(csv_path, k=5, min_sim=0.1, seed=1, make_plot=False):
    """Build the graph for csv_path and write its files beside it. Returns a summary."""
    names, X = load_features(csv_path)
    G = build_graph(names, X, k, min_sim)
    info = describe(G, seed)
    out_dir = os.path.dirname(os.path.abspath(csv_path))
    write_files(names, G, info, out_dir)
    if make_plot:
        plot(names, G, info, os.path.join(out_dir, "feature_graph.png"))
    return {"features": len(names), "edges": G.number_of_edges(),
            "communities": len({p[2] for p in info}),
            "isolated": sum(1 for p in info if p[3] == 0)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("csv", help="prepared training CSV (subset.csv)")
    ap.add_argument("--k", type=int, default=5, help="links kept per feature (default 5)")
    ap.add_argument("--min-sim", type=float, default=0.1,
                    help="weakest |correlation| that still makes a link (default 0.1)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--plot", action="store_true", help="also write feature_graph.png")
    args = ap.parse_args()
    s = build(args.csv, args.k, args.min_sim, args.seed, args.plot)
    print("Feature graph: %(features)d features, %(edges)d edges, %(communities)d communities, "
          "%(isolated)d isolated" % s)
