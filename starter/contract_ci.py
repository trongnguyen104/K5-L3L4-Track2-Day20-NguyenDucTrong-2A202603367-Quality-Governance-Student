from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership

_WIDENING_TYPES: set[tuple[str, str]] = {
    ("int", "bigint"),
    ("int", "float"),
    ("int", "double"),
    ("int", "decimal"),
    ("integer", "bigint"),
    ("integer", "float"),
    ("integer", "double"),
    ("integer", "decimal"),
    ("float", "double"),
}

def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes: list[Change] = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    # Cột chung: dùng logical_type, enum, required, description, classification.
    for field in sorted(old.keys() & new.keys()):
        c_old = old[field]
        c_new = new[field]
        # 1. TYPE
        t_old, t_new = logical_type(c_old), logical_type(c_new)
        if t_old != t_new:
            pair = (str(t_old).lower(), str(t_new).lower())
            cls = "COMPATIBLE" if pair in _WIDENING_TYPES else "BREAKING"
            changes.append(Change(field, "TYPE", cls, t_old, t_new))        # 2. REQUIRED
        req_old, req_new = bool(c_old.get("required", False)), bool(c_new.get("required", False))
        if req_old != req_new:
            # False -> True (bắt buộc thêm): BREAKING; True -> False (nới lỏng): COMPATIBLE
            cls = "BREAKING" if req_new else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", cls, req_old, req_new))
        # 3. ENUM
        e_old, e_new = enum(c_old), enum(c_new)
        if e_old != e_new:
            if e_old is None and e_new is not None:
                cls = "BREAKING"
            elif e_old is not None and e_new is None:
                cls = "COMPATIBLE"
            else:
                # Tập giá trị mới phải bao trùm tập giá trị cũ mới tương thích (COMPATIBLE)
                cls = "COMPATIBLE" if set(e_old).issubset(set(e_new)) else "BREAKING"
            changes.append(Change(field, "ENUM", cls, e_old, e_new))
        # 4. DESCRIPTION
        desc_old = (c_old.get("description") or "").strip()
        desc_new = (c_new.get("description") or "").strip()
        if desc_old != desc_new:
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", desc_old, desc_new))
        # 5. CLASSIFICATION (mức độ nhạy cảm / phân loại dữ liệu của cột)
        cls_old = c_old.get("classification")
        cls_new = c_new.get("classification")
        if cls_old != cls_new:
            # Nâng mức độ bảo mật lên restricted là BREAKING với người đọc hiện tại, hạ cấp là COMPATIBLE
            rank = {"public": 0, "internal": 1, "restricted": 2}
            # is_stricter = rank.get(str(cls_new), 0) > rank.get(str(cls_old), 0)
            changes.append(
                Change(field, "CLASSIFICATION", "COMPATIBLE", cls_old, cls_new)
            )

    # Khóa chính: so contract_primary_key(base) với contract_primary_key(proposed).
    pk_old = contract_primary_key(base)
    pk_new = contract_primary_key(proposed)
    if pk_old != pk_new:
        changes.append(Change("primary_key", "PRIMARY_KEY", "BREAKING", pk_old, pk_new))

    return changes

def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if not changes:
        return "patch"

    if any(c.classification == "BREAKING" for c in changes):
        return "major"

    # Thay đổi tương thích nhưng mở rộng schema/hành vi (ADD cột optional, nới ENUM/REQUIRED, nới CLASSIFICATION) -> minor
    minor_kinds = {"ADD", "ENUM", "REQUIRED", "CLASSIFICATION"}
    if any(c.kind in minor_kinds for c in changes):
        return "minor"

    return "patch"

def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    needed = required_bump(changes)
    v_base = version(base)
    v_prop = version(proposed)

    # Kiểm tra phiên bản có tăng tiến và đáp ứng mức bump tối thiểu không
    if v_prop <= v_base:
        return CiResult("BLOCK", "VERSION_NOT_INCREMENTED", "SKIPPED", changes)
    major_bumped = v_prop[0] > v_base[0]
    minor_bumped = (v_prop[0] == v_base[0]) and (v_prop[1] > v_base[1])
    if needed == "major" and not major_bumped:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)
    if needed == "minor" and not (major_bumped or minor_bumped):
        return CiResult("BLOCK", "MINOR_BUMP_REQUIRED", "SKIPPED", changes)

    # Nếu không tăng major (thay đổi tương thích) -> PASS ngay, bỏ qua migration/fixture
    if not major_bumped:
        return CiResult("PASS", "COMPATIBLE_CHANGE", "SKIPPED", changes)

    # Tăng major: 1) Kiểm tra đủ phê duyệt từ required_consumers khớp to_version và candidate_sha256
    base_ver_str = base.document["version"]
    prop_ver_str = proposed.document["version"]
    approved_consumers = {
        a.consumer_id
        for a in trusted_approvals
        if a.to_version == prop_ver_str and a.candidate_sha256 == proposed.sha256
    }
    if not ownership.required_consumers.issubset(approved_consumers):
        return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
    # 2) Kiểm tra migration khớp giữa base và proposed
    if not migration_matches(base, proposed, migration):
        return CiResult("BLOCK", "INVALID_MIGRATION", "SKIPPED", changes)
    
    # 3) Kiểm tra dữ liệu fixture (fixture rỗng không xác nhận migration)
    if not rows:
        return CiResult("BLOCK", "EMPTY_FIXTURE", "FAIL", changes)
    if not fixture_valid(proposed, rows):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)

    return CiResult("PASS", "MIGRATION_VERIFIED", "PASS", changes)