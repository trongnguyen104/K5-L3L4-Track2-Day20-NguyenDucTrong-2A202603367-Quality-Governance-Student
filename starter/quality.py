from lib.types import BatchAction, RuleResult, RuleSpec

_ACTION_PRIORITY: dict[str, int] = {
    "PASS": 0,
    "WARN": 1,
    "QUARANTINE": 2,
    "HOLD": 3,
}


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    Q01 có 2/3 đơn vị lỗi, tỷ lệ đạt là 1/3. Q06 có 1/20 đơn vị lỗi vẫn đạt 0,95.
    
    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    if eligible_count < 0:
        raise ValueError(f"eligible_count cannot be negative: {eligible_count}")

    # Loại trùng lặp nhưng giữ nguyên thứ tự xuất hiện
    unique_bad_ids = sorted(set(bad_ids))
    bad_count = len(unique_bad_ids)

    if bad_count > eligible_count:
        raise ValueError(
            f"Distinct bad IDs ({bad_count}) exceed eligible_count ({eligible_count}) for {rule.rule_id}"
        )

    rule_id = rule.rule_id.strip().upper()

    if eligible_count == 0:
        no_data_action: BatchAction = "WARN" if rule.severity == "WARN" else "HOLD"
        return RuleResult(
            rule_id=rule_id,
            eligible_count=0,
            bad_ids=[],
            pass_rate=None,
            outcome="NO_DATA",
            severity=rule.severity,
            action=no_data_action,
        )

    pass_rate = (eligible_count - bad_count) / eligible_count
    target_rate = rule.threshold / 100.0 if rule.threshold > 1 else float(rule.threshold)
    passed = (pass_rate + 1e-12) >= target_rate

    if passed:
        return RuleResult(
            rule_id=rule_id,
            eligible_count=eligible_count,
            bad_ids=unique_bad_ids,
            pass_rate=pass_rate,
            outcome="PASS",
            severity=rule.severity,
            action="PASS",
        )

    outcome = "WARN" if rule.severity == "WARN" else "FAIL"
    return RuleResult(
        rule_id=rule_id,
        eligible_count=eligible_count,
        bad_ids=unique_bad_ids,
        pass_rate=pass_rate,
        outcome=outcome,
        severity=rule.severity,
        action=rule.action,
    )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự của rule.
    Danh sách rỗng trả PASS.
    Một kết quả WARN và một kết quả QUARANTINE cho action QUARANTINE.
    
    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch2 s9–s19 và Ch3 s20–s31.
    """
    if not results:
        return "PASS"

    worst_action: BatchAction = "PASS"
    worst_rank = _ACTION_PRIORITY["PASS"]

    for res in results:
        if res.outcome == "PASS":
            continue
        rank = _ACTION_PRIORITY.get(res.action, 0)
        if rank > worst_rank:
            worst_rank = rank
            worst_action = res.action

    return worst_action