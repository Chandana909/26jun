"""
Agents package. Deliberately empty of imports — each node module is
self-contained, and graph.py imports them directly from their own
submodules. Eagerly re-exporting all nodes here would force a package-level
import cycle with app.services.peer_discovery (which imports
app.agents.llm_client, which would otherwise trigger this __init__).
"""
