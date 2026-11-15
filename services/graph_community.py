"""把实体关系图切成社群(标签传播)。

不引 networkx:算法本身十几行,依赖越多,部署越容易出问题。
输入是无向加权图,输出是 ``节点 -> 社群编号``,编号按社群大小从 0 开始重排,
这样前端配色和"最大的社群排第一"就能对齐。
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict

Edge = tuple[str, str, float]


def label_propagation(
    node_ids: list[str],
    edges: list[Edge],
    max_iter: int = 40,
    seed: int = 7,
) -> dict[str, int]:
    """加权标签传播。每条边按权重投票,自己不算自己。"""
    if not node_ids:
        return {}

    adjacency: dict[str, dict[str, float]] = defaultdict(dict)
    for source, target, weight in edges:
        if source == target:
            continue
        w = float(weight) if weight else 1.0
        adjacency[source][target] = adjacency[source].get(target, 0.0) + w
        adjacency[target][source] = adjacency[target].get(source, 0.0) + w

    labels = {node: index for index, node in enumerate(node_ids)}
    order = list(node_ids)
    rng = random.Random(seed)

    for _ in range(max_iter):
        rng.shuffle(order)
        changed = 0
        for node in order:
            neighbours = adjacency.get(node)
            if not neighbours:
                continue
            votes: Counter[int] = Counter()
            for neighbour, weight in neighbours.items():
                votes[labels[neighbour]] += weight
            best_label, best_weight = votes.most_common(1)[0]
            # 打平时保留当前标签,避免来回抖动
            if votes.get(labels[node], 0) == best_weight:
                continue
            if labels[node] != best_label:
                labels[node] = best_label
                changed += 1
        if changed == 0:
            break

    sizes = Counter(labels.values())
    remap = {
        old: new
        for new, (old, _count) in enumerate(sizes.most_common())
    }
    return {node: remap[label] for node, label in labels.items()}


def community_summary(
    labels: dict[str, int],
    names: dict[str, str],
) -> list[dict]:
    """给每个社群一个可读名字:成员里连接最多的那个节点。"""
    members: dict[int, list[str]] = defaultdict(list)
    for node, community in labels.items():
        members[community].append(node)

    summary = []
    for community in sorted(members):
        nodes = members[community]
        label = names.get(nodes[0], nodes[0]) if len(nodes) == 1 else _best_label(nodes, names, labels)
        summary.append(
            {
                "id": community,
                "label": label,
                "count": len(nodes),
                "members": nodes,
            }
        )
    return summary


def _best_label(
    nodes: list[str],
    names: dict[str, str],
    labels: dict[str, int],
) -> str:
    # 没有度数信息时退化成"按名字长度取最短的",结果稳定即可
    sorted_nodes = sorted(nodes, key=lambda node: (len(names.get(node, node)), node))
    return names.get(sorted_nodes[0], sorted_nodes[0])
