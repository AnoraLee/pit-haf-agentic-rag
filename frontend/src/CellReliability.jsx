import React, { useEffect, useMemo, useRef, useState } from "react";
import { ExternalLink, Loader2, RefreshCw } from "lucide-react";

const statuses = {
  candidate_checks_passed_needs_review: "Qua kiểm tra tự động · chờ đối chiếu",
  blocked_candidate_checks: "Bị chặn · cần kiểm tra lại",
  no_prepared_candidates: "Chưa có ô đủ điều kiện",
};
const reasons = {
  selection_depends_on_order: "Đổi thứ tự ứng viên làm model chọn khác ô.",
  order_not_testable_single_candidate:
    "Chỉ có một ô nên chưa kiểm tra được độ ổn định theo thứ tự.",
  order_checks_incomplete:
    "Các lượt đối chiếu thứ tự chưa có đủ lựa chọn hợp lệ.",
  control_repeat_changed: "Lượt control chọn khác ô so với lần chạy đã lưu.",
  control_model_identity_unstable:
    "Chưa xác nhận được cùng phiên bản model ở lượt control.",
  control_has_no_selected_candidate: "Lượt control chưa chọn được ô hợp lệ.",
  missing_or_ambiguous_own_panel_caption:
    "Chưa gắn được tiêu đề với đúng vùng bảng của ô.",
  statement_type_mismatch:
    "Loại báo cáo chứa ô khác loại thông tin câu hỏi cần.",
  unsupported_or_multi_statement_question:
    "Câu hỏi cần nhiều loại báo cáo hoặc chưa nhận diện rõ phạm vi.",
  total_assets_label_mismatch:
    "Ô thành phần chưa đáp ứng câu hỏi về tổng tài sản.",
  operating_cash_flow_not_identified:
    "Ô chưa thể hiện đúng dòng tiền từ hoạt động kinh doanh.",
  intermediate_operating_cash_flow_requires_review:
    "Ô là chỉ tiêu trung gian trước các thay đổi, cần đối chiếu thêm.",
  asset_and_liability_question_requires_more_evidence:
    "Một ô chưa đủ mô tả cả tài sản và nghĩa vụ nợ.",
  truncated_label_requires_review:
    "Nhãn chỉ tiêu có dấu hiệu bị cắt hoặc thiếu phần tiếp theo.",
  selected_label_not_relevant_to_question:
    "Nhãn chỉ tiêu được chọn chưa khớp câu hỏi.",
};
const statementTypes = {
  income_statement: "Kết quả kinh doanh",
  balance_sheet: "Cân đối / tình hình tài chính",
  cash_flow: "Lưu chuyển tiền tệ",
  notes: "Thuyết minh báo cáo tài chính",
};
const label = (value) => statementTypes[value] || "Chưa xác định";

export default function CellReliability({ api, Panel, Notice }) {
  const [view, setView] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [mode, setMode] = useState("exploratory_current");
  const [ticker, setTicker] = useState("all");
  const [chosen, setChosen] = useState("");
  const sequence = useRef(0);
  const refresh = async () => {
    const request = ++sequence.current;
    setLoading(true);
    setError("");
    try {
      const list = await api("research/cell-reliability");
      const run = list.runs.find((r) => r.available);
      const data = run
        ? await api(`research/cell-reliability/${run.run_id}`)
        : null;
      if (request === sequence.current) setView(data);
    } catch (e) {
      if (request === sequence.current) {
        setView(null);
        setError(e.message);
      }
    } finally {
      if (request === sequence.current) setLoading(false);
    }
  };
  useEffect(() => {
    refresh();
    return () => {
      sequence.current += 1;
    };
  }, [api]);
  const cases = useMemo(
    () =>
      (view?.cases || []).filter(
        (c) =>
          c.query.mode === mode &&
          (ticker === "all" || c.query.ticker === ticker),
      ),
    [view, mode, ticker],
  );
  const active = cases.find((c) => c.case_id === chosen) || cases[0];
  const counts = cases.reduce((acc, c) => {
    acc[c.status] = (acc[c.status] || 0) + 1;
    return acc;
  }, {});
  const group = view?.result.groups.find((g) => g.mode === mode);
  const candidate = active?.review_candidates[0] || active?.blocked_candidate;
  return (
    <Panel
      title="Kiểm tra độ tin cậy của ô được chọn"
      subtitle="Bộ 24 câu năm 2024 của FPT, HPG, VCB · xem báo cáo đã lưu, không gọi lại model."
      className="reliability-panel"
    >
      <div className="structured-body">
        <div className="reliability-toolbar">
          <div
            className="reliability-modes"
            aria-label="Chế độ của báo cáo kiểm tra"
          >
            {[
              ["exploratory_current", "Hiện tại"],
              ["strict_point_in_time", "PiT strict"],
            ].map(([value, text]) => (
              <button
                className="button button-small"
                type="button"
                key={value}
                aria-pressed={mode === value}
                onClick={() => setMode(value)}
              >
                {text}
              </button>
            ))}
          </div>
          <label>
            Doanh nghiệp
            <select value={ticker} onChange={(e) => setTicker(e.target.value)}>
              <option value="all">Tất cả doanh nghiệp</option>
              {["FPT", "HPG", "VCB"].map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <button
            className="button button-small"
            type="button"
            onClick={refresh}
            disabled={loading}
          >
            <RefreshCw size={15} /> Cập nhật báo cáo
          </button>
        </div>
        {loading && (
          <p className="reliability-loading" role="status">
            <Loader2 size={17} className="spin" /> Đang kiểm tra báo cáo đã lưu…
          </p>
        )}
        {error && <Notice tone="error">{error}</Notice>}
        {!loading && !error && !view && (
          <Notice tone="amber">
            Chưa có báo cáo kiểm tra độ tin cậy trong workspace này.
          </Notice>
        )}
        {!loading && view && (
          <>
            <div className="reliability-counts">
              <div>
                <b>{counts.candidate_checks_passed_needs_review || 0}</b>
                <span>Qua kiểm tra · chờ đối chiếu</span>
              </div>
              <div>
                <b>{counts.blocked_candidate_checks || 0}</b>
                <span>Bị chặn</span>
              </div>
              <div>
                <b>{counts.no_prepared_candidates || 0}</b>
                <span>Chưa có ô</span>
              </div>
              <div>
                <b>0</b>
                <span>Fact đã xác nhận</span>
              </div>
            </div>
            <Notice tone="amber">
              Qua các kiểm tra tự động vẫn cần đối chiếu nguồn độc lập. Đây chưa
              phải số câu trả lời đúng. Mở báo cáo chỉ kiểm tra bản lưu và cấu
              hình; không replay lại PDF hoặc model.
            </Notice>
            <div className="reliability-layout">
              <div>
                <p className="footnote">
                  Đang hiển thị {cases.length}/{group?.cases || 0} câu của chế
                  độ đã chọn.
                </p>
                <div
                  className="reliability-case-list"
                  aria-label="Câu hỏi kiểm tra độ tin cậy"
                >
                  {cases.map((c) => (
                    <button
                      type="button"
                      key={c.case_id}
                      className={`reliability-case ${active?.case_id === c.case_id ? "active" : ""}`}
                      aria-pressed={active?.case_id === c.case_id}
                      onClick={() => setChosen(c.case_id)}
                    >
                      <strong>{c.query.ticker}</strong>
                      <span>{c.query.question}</span>
                      <small>{statuses[c.status] || c.status}</small>
                    </button>
                  ))}
                </div>
              </div>
              {active && (
                <div
                  className="reliability-detail"
                  aria-label="Lý do giữ hoặc chặn ứng viên"
                >
                  <span
                    className={`reliability-status ${active.status === "candidate_checks_passed_needs_review" ? "pending" : "blocked"}`}
                  >
                    {statuses[active.status] || active.status}
                  </span>
                  <h3>{active.query.question}</h3>
                  {active.automatic_check_reasons.length > 0 && (
                    <ul>
                      {active.automatic_check_reasons.map((r) => (
                        <li key={r}>{reasons[r] || r.replaceAll("_", " ")}</li>
                      ))}
                    </ul>
                  )}
                  {active.status === "no_prepared_candidates" && (
                    <p>
                      Chưa có ô được chuẩn bị đủ điều kiện cho câu này. Không
                      chạy chọn ô bằng model trong chế độ này.
                    </p>
                  )}
                  {candidate && (
                    <>
                      <div className="reliability-candidate">
                        <small>
                          {active.blocked_candidate
                            ? "Ô model đã chọn · đang bị chặn"
                            : "Ứng viên giữ lại · chưa duyệt độc lập"}
                        </small>
                        <strong>{candidate.label}</strong>
                        <b>
                          {candidate.value} <span>{candidate.unit}</span>
                        </b>
                        <p>
                          Năm {candidate.year} ·{" "}
                          {candidate.observed_statement_scope === "consolidated"
                            ? "Hợp nhất"
                            : "Công ty mẹ"}{" "}
                          · trang {candidate.page}
                        </p>
                      </div>
                      <dl className="reliability-types">
                        <div>
                          <dt>Câu hỏi cần</dt>
                          <dd>
                            {active.statement_check.required_types
                              ?.map(label)
                              .join(", ") || "Chưa xác định"}
                          </dd>
                        </div>
                        <div>
                          <dt>Vùng bảng chứa ô</dt>
                          <dd>{label(active.statement_check.observed_type)}</dd>
                        </div>
                      </dl>
                      {active.statement_check.caption && (
                        <p className="reliability-caption">
                          <b>Tiêu đề vùng bảng:</b>{" "}
                          {active.statement_check.caption.text}
                        </p>
                      )}
                      <a
                        className="button button-small"
                        href={`/api/documents/${encodeURIComponent(candidate.version_id)}/raw`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <ExternalLink size={14} /> Mở PDF đã lưu
                      </a>
                    </>
                  )}
                  <p className="footnote">
                    Chưa có xác nhận nguồn độc lập. Kết quả dự báo: ABSTAIN.
                  </p>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </Panel>
  );
}
