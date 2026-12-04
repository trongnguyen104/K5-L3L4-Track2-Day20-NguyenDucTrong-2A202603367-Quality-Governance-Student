from collections import defaultdict, deque

from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    FAIL và START không công bố output thành công. Dataset thiếu version bỏ qua facet version.
    Một job thành công có 2 sự kiện chung runId, START và COMPLETE, với input có thể mang delta:14.
    Helper: dataset(ref) hoặc dataset(ref, column_lineage_facet(ref, column_edges)) và
    to_wire(context, event_type, inputs, outputs). dataset tự thêm facet version khi ref.version có giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    sources = [dataset(ref) for ref in sorted(inputs)]
    if event_type in {"START", "FAIL"}:
        targets = []
    else:
        targets = [
            dataset(ref, column_lineage_facet(ref, column_edges))
            for ref in sorted(outputs)
        ]

    return to_wire(context, event_type, sources, targets)

def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths):
    coverage là chuỗi "n/m"; observed_edges là danh sách ColumnEdge không trùng, đã sắp xếp;
    impacts là {"serving.orders_agent/order_status": "CONFIRMED_IMPACT" hoặc "POSSIBLE_IMPACT"},
    khóa dạng "<dataset>/<field>", không gồm origin; paths cùng khóa, giá trị là list[ColumnRef].
    Hàm reachable ở trên đã cấp phần duyệt đồ thị.
    Bỏ run thiếu terminal thành công. Đồ thị có thể lặp cạnh hoặc có chu trình.
    Quan sát 2 trong 3 cạnh kỳ vọng cho độ phủ 2/3. Đường phụ thuộc cạnh thiếu chỉ có thể là POSSIBLE_IMPACT.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    # 1. Xác định các run hợp lệ thuộc run_ids và có sự kiện COMPLETE
    completed_runs: set[str] = set()
    for ev in events:
        run_id = (ev.get("run") or {}).get("runId")
        if run_id in run_ids and ev.get("eventType") == "COMPLETE":
            completed_runs.add(run_id)

    # 2. Thu thập các cạnh quan sát được từ sự kiện COMPLETE của các run đã hoàn thành
    observed_set: set[ColumnEdge] = set()
    for ev in events:
        run_id = (ev.get("run") or {}).get("runId")
        if run_id not in completed_runs or ev.get("eventType") != "COMPLETE":
            continue

        for out in ev.get("outputs") or []:
            out_ns = out.get("namespace", "")
            out_name = out.get("name", "")
            col_facet = (out.get("facets") or {}).get("columnLineage") or {}
            fields = col_facet.get("fields") or {}

            for target_field, field_info in fields.items():
                target_ref = ColumnRef(out_ns, out_name, target_field)
                for inp in field_info.get("inputFields") or []:
                    source_ref = ColumnRef(
                        inp.get("namespace", ""),
                        inp.get("name", ""),
                        inp.get("field", ""),
                    )
                    observed_set.add(ColumnEdge(source_ref, target_ref))

    observed_edges = sorted(observed_set)

    # 3. Tính độ phủ so với expected_edges
    matched_expected = observed_set & expected_edges
    coverage = f"{len(matched_expected)}/{len(expected_edges)}"

    # 4. Duyệt đồ thị quan sát (CONFIRMED) và đồ thị hợp nhất cả cạnh kỳ vọng bị thiếu (POSSIBLE)
    confirmed_reach = reachable(origin, observed_set)
    union_reach = reachable(origin, observed_set | expected_edges)

    impacts: dict[str, str] = {}
    paths: dict[str, list[ColumnRef]] = {}

    for node in sorted(union_reach.keys()):
        if node == origin:
            continue
        key = f"{node.name}/{node.field}"
        if node in confirmed_reach:
            impacts[key] = "CONFIRMED_IMPACT"
            paths[key] = confirmed_reach[node]
        else:
            impacts[key] = "POSSIBLE_IMPACT"
            paths[key] = union_reach[node]

    return ImpactResult(
        coverage=coverage,
        observed_edges=observed_edges,
        impacts=impacts,
        paths=paths,
    )