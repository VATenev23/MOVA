"""Find SUMO edges and junctions by OpenStreetMap id.

Decisions and catalog items name OSM ways and nodes, never SUMO ids:
netconvert renumbers edges (<way>#<n>) whenever the import changes, while
OSM ids stay put. Every lookup fails loudly instead of guessing.
"""

from __future__ import annotations

import re

import sumolib


def edges_of_way(net: sumolib.net.Net, osm_way: int) -> list[str]:
    """SUMO edges made from one OSM way. netconvert names them <way>#<n>, '-' for the reverse."""
    pattern = re.compile(rf"-?{osm_way}(#\d+)?")
    edges = sorted(e.getID() for e in net.getEdges() if pattern.fullmatch(e.getID()))
    if not edges:
        raise ValueError(f"OSM way {osm_way} is not in the network")
    return edges


def is_edge_of_way(edge_id: str, osm_way: int) -> bool:
    return re.fullmatch(rf"-?{osm_way}(#\d+)?", edge_id) is not None


def junction(net: sumolib.net.Net, osm_node: str) -> sumolib.net.node.Node:
    """The SUMO junction that contains an OSM node.

    It is the node itself, or a joined cluster named cluster_<id>_<id>...
    (--junctions.join). netconvert shortens long cluster names ("..._#2more"),
    so a node hidden by that is reported as missing, not guessed.
    """
    if net.hasNode(osm_node):
        return net.getNode(osm_node)
    hits = [
        n for n in net.getNodes()
        if n.getID().startswith("cluster_") and osm_node in n.getID().split("_")[1:]
    ]
    if len(hits) != 1:
        raise ValueError(f"OSM node {osm_node} is not a junction in the network ({len(hits)} matches)")
    return hits[0]


def edge_between(net: sumolib.net.Net, from_osm_node: str, to_osm_node: str) -> str:
    """The one edge driving from one OSM node's junction to another's."""
    start, end = junction(net, from_osm_node), junction(net, to_osm_node)
    edges = [e.getID() for e in start.getOutgoing() if e.getToNode().getID() == end.getID()]
    if len(edges) != 1:
        raise ValueError(
            f"expected one edge from OSM node {from_osm_node} to {to_osm_node}, found {edges or 'none'}"
        )
    return edges[0]
