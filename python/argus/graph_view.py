"""Terminal ASCII causal dependency DAG and service topology renderer."""

import json
def render_ascii_dag(trace_json_path: str) -> str:
    """Renders hierarchical ASCII tree of spans in the trace."""
    with open(trace_json_path, "r", encoding="utf-8") as f:
        doc = json.load(f)

    spans_by_id = {}
    children_map = {}
    roots = []

    if "resourceSpans" in doc:
        for rs in doc.get("resourceSpans", []):
            svc = "unknown"
            for attr in rs.get("resource", {}).get("attributes", []):
                if attr.get("key") == "service.name":
                    svc = attr.get("value", {}).get("stringValue", "unknown")
            for ss in rs.get("scopeSpans", []):
                for s in ss.get("spans", []):
                    trace_id = s.get("traceId")
                    s_id = s.get("spanId")
                    p_id = s.get("parentSpanId", "")
                    start = int(s.get("startTimeUnixNano", 0)) // 1000
                    end = int(s.get("endTimeUnixNano", 0)) // 1000
                    dur_ms = (end - start) / 1000.0
                    is_err = s.get("status", {}).get("code") in [2, "STATUS_CODE_ERROR"]

                    rec = {
                        "parent": (trace_id, p_id) if p_id else None,
                        "service": svc,
                        "name": s.get("name", "span"),
                        "duration_ms": dur_ms,
                        "error": is_err
                    }
                    key = (trace_id, s_id)
                    if key in spans_by_id:
                        raise RuntimeError("duplicate span identity in trace topology")
                    spans_by_id[key] = rec

        for s_id, rec in spans_by_id.items():
            p_id = rec["parent"]
            if not p_id or p_id not in spans_by_id:
                roots.append(s_id)
            else:
                children_map.setdefault(p_id, []).append(s_id)

    lines = []
    lines.append("=== ARGUS CAUSAL TOPOLOGY TREE ===")
    
    def with_last(children):
        for index, child in enumerate(children, start=1):
            yield child, index == len(children)

    visited = set()
    for root in roots:
        # Use iterator frames instead of Python call frames for deep traces.
        stack = [(iter(((root, True),)), "")]
        while stack:
            siblings, prefix = stack[-1]
            entry = next(siblings, None)
            if entry is None:
                stack.pop()
                continue
            node_id, is_last = entry
            if node_id in visited:
                raise RuntimeError("cycle in trace topology")
            visited.add(node_id)
            rec = spans_by_id[node_id]
            connector = "`-- " if is_last else "|-- "
            err_str = " [FAILED]" if rec["error"] else ""
            lines.append(f"{prefix}{connector}[{rec['service']}] {rec['name']} ({rec['duration_ms']:.2f} ms){err_str}")
            children = children_map.get(node_id, [])
            if children:
                stack.append((iter(with_last(children)),
                              prefix + ("    " if is_last else "|   ")))

    if len(visited) != len(spans_by_id):
        raise RuntimeError("cycle in trace topology: not all spans reachable from roots")
    lines.append("==================================")
    return "\n".join(lines)
