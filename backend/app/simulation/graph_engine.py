"""NetworkX graph construction, validation, and structural queries."""

from typing import Iterable
import networkx as nx

from ..schemas import DependencyEdge, ServiceNode


class GraphValidationError(ValueError):
    """Raised when a network graph contains invalid node or edge references."""


def sync_node_adjacency(
    nodes: list[ServiceNode],
    edges: list[DependencyEdge],
) -> tuple[list[ServiceNode], list[DependencyEdge]]:
    """Validate edges against nodes and populate node.dependencies and node.dependents."""
    node_ids = {n.id for n in nodes}
    if len(node_ids) != len(nodes):
        raise GraphValidationError("Duplicate service node IDs detected.")

    deps_map: dict[str, list[str]] = {n.id: [] for n in nodes}
    dependents_map: dict[str, list[str]] = {n.id: [] for n in nodes}
    seen_pairs: set[tuple[str, str]] = set()
    clean_edges: list[DependencyEdge] = []

    for edge in edges:
        if edge.source not in node_ids:
            raise GraphValidationError(f"Edge '{edge.id}' references unknown source node '{edge.source}'.")
        if edge.target not in node_ids:
            raise GraphValidationError(f"Edge '{edge.id}' references unknown target node '{edge.target}'.")
        if edge.source == edge.target:
            raise GraphValidationError(f"Edge '{edge.id}' cannot connect node '{edge.source}' to itself.")
        pair = (edge.source, edge.target)
        if pair in seen_pairs:
            raise GraphValidationError(
                f"Duplicate dependency edge from '{edge.source}' to '{edge.target}'."
            )
        seen_pairs.add(pair)
        deps_map[edge.target].append(edge.source)
        dependents_map[edge.source].append(edge.target)
        clean_edges.append(edge)

    updated_nodes: list[ServiceNode] = []
    for node in nodes:
        updated_nodes.append(
            node.model_copy(
                update={
                    "dependencies": sorted(deps_map[node.id]),
                    "dependents": sorted(dependents_map[node.id]),
                }
            )
        )
    return updated_nodes, clean_edges


def build_nx_graph(
    nodes: Iterable[ServiceNode],
    edges: Iterable[DependencyEdge],
) -> nx.DiGraph:
    """Build a NetworkX directed graph where u -> v means v depends on u."""
    G = nx.DiGraph()
    node_list = list(nodes)
    edge_list = list(edges)
    node_ids = {n.id for n in node_list}

    for node in node_list:
        G.add_node(
            node.id,
            name=node.name,
            category=node.category,
            status=node.status,
            criticality=node.criticality,
            recovery_cost=node.recovery_cost,
            recovery_time=node.recovery_time,
            failure_threshold=node.failure_threshold,
            degrade_threshold=node.degrade_threshold,
        )

    for edge in edge_list:
        if edge.source not in node_ids or edge.target not in node_ids:
            raise GraphValidationError(
                f"Edge '{edge.id}' references missing node ({edge.source} -> {edge.target})."
            )
        G.add_edge(
            edge.source,
            edge.target,
            id=edge.id,
            dependency_type=edge.dependency_type,
            weight=edge.weight,
            threshold=edge.threshold,
            label=edge.label,
        )
    return G


def detect_cycles(G: nx.DiGraph) -> tuple[bool, list[str]]:
    """Detect directed cycles using NetworkX SCCs."""
    cycle_nodes: set[str] = set()
    for scc in nx.strongly_connected_components(G):
        if len(scc) > 1:
            cycle_nodes.update(scc)
        else:
            node = next(iter(scc))
            if G.has_edge(node, node):
                cycle_nodes.add(node)
    return (len(cycle_nodes) > 0, sorted(cycle_nodes))


def get_downstream_impact_count(G: nx.DiGraph, node_id: str) -> int:
    """Return count of reachable downstream dependent services."""
    if node_id not in G:
        return 0
    return len(nx.descendants(G, node_id))
