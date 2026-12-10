"""People and affiliations for the relationship graph.

With NEO4J_URI set, everything goes to Neo4j (graph_builder.py / graph_visualizer.py). Without it, for example on the
hosted demo, the same nodes and edges are kept in memory for the session and drawn with PyVis.
"""

import os

import networkx as nx
from pyvis.network import Network

from graph_builder import extract_affiliations


def neo4j_enabled() -> bool:
    return bool(os.getenv("NEO4J_URI"))


def add_person(graph: nx.DiGraph, name: str, bio: str, person_type: str) -> None:
    if neo4j_enabled():
        from graph_builder import add_person_to_graph

        add_person_to_graph(name, bio, person_type)
    graph.add_node(name, group=person_type, title=bio[:300])
    for org in extract_affiliations(bio):
        graph.add_node(org, group="org", title="Organisation")
        graph.add_edge(name, org, label="AFFILIATED_WITH")


def render(graph: nx.DiGraph, html_path: str = "graph.html") -> str:
    if neo4j_enabled():
        from graph_visualizer import generate_interactive_graph

        return generate_interactive_graph(html_path)
    net = Network(height="520px", width="100%", directed=True, cdn_resources="in_line")
    net.from_nx(graph)
    net.toggle_physics(True)
    net.save_graph(html_path)
    return html_path
