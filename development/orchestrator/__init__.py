"""AHC Development Orchestrator (stdlib only, Python >= 3.11).

Security model in one paragraph: the orchestrator is the only component that runs commands, parses test output and writes
task state. AI providers only ever *return text*; that text is untrusted data. Completion needs evidence produced by the
orchestrator's own executor. Governance rules, release criteria and the state machine are code, not data an AI can edit.
"""
__version__ = "0.1.0"
