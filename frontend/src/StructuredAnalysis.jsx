import React, { useEffect, useRef, useState } from "react";
import { ExternalLink, FileSearch, Loader2, RefreshCw } from "lucide-react";

const fields = [
  ["label", "Chỉ tiêu"],
  ["value", "Số gốc"],
  ["period", "Năm"],
  ["unit", "Đơn vị"],
  ["statement_scope", "Phạm vi"],
];
const statuses = {
  candidate_selected_needs_review: "Có ứng viên · cần đối chiếu",
  abstained: "Chưa có ô đủ điều kiện",
  failed_generation: "Mô hình chưa trả lựa chọn hợp lệ",
  failed_preparation: "Chưa dựng được ô nguồn",
  stopped_source_runtime: "Dừng vì mô hình chưa hoàn tất",
  failed_source: "Lỗi bước đọc tài liệu",
  failed_worker: "Lỗi bước chọn ô",
  integrity_failed: "Nguồn không còn toàn vẹn",
};
const status = (value) => statuses[value] || value;
const scope = (value) =>
  ({ consolidated: "Hợp nhất", parent: "Công ty mẹ" })[value] || "Chưa rõ";
const keyOf = (run) => `${run.kind}:${run.run_id}`;
const timeOf = (id) => {
  const parts = id.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z/);
  return parts
    ? new Date(
        `${parts[1]}-${parts[2]}-${parts[3]}T${parts[4]}:${parts[5]}:${parts[6]}Z`,
      ).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })
    : "Lượt đã lưu";
};

export default function StructuredAnalysis({
  api,
  Panel,
  Notice,
  ticker,
  query,
  mode,
  cutoff,
  busy,
  setBusy,
}) {
  const [runs, setRuns] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [runKey, setRunKey] = useState("");
  const [view, setView] = useState(null);
  const [chosen, setChosen] = useState(0);
  const [field, setField] = useState("value");
  const [error, setError] = useState("");
  const [imageError, setImageError] = useState(false);
  const [zoom, setZoom] = useState(false);
  const requestId = useRef(0);
  const suffix =
    ticker === "all" ? "" : `?ticker=${encodeURIComponent(ticker)}`;

  useEffect(() => {
    let active = true;
    setLoadingHistory(true);
    api(`research/structured-analysis${suffix}`)
      .then((data) => {
        if (!active) return;
        setRuns(data.runs);
        setRunKey(
          data.runs.find((r) => r.status !== "integrity_failed")
            ? keyOf(data.runs.find((r) => r.status !== "integrity_failed"))
            : "",
        );
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, [ticker]);
  useEffect(() => {
    requestId.current += 1;
    setView(null);
    setError("");
  }, [ticker, query, mode, cutoff]);
  useEffect(
    () => () => {
      requestId.current += 1;
    },
    [],
  );
  useEffect(() => {
    setImageError(false);
  }, [view?.run.run_id, chosen]);

  function show(data) {
    setView(data);
    const picked = data.cells.findIndex((cell) => cell.model_selected);
    setChosen(picked >= 0 ? picked : 0);
    setField("value");
    setZoom(false);
  }
  async function perform(create) {
    const token = ++requestId.current;
    const action = create ? "structured-create" : "structured-open";
    setBusy(action);
    setError("");
    if (create) setView(null);
    try {
      let data;
      if (create) {
        data = await api("research/structured-analysis", {
          query: query.trim(),
          ticker,
          mode,
          decision_at:
            mode === "strict_point_in_time" ? `${cutoff}+07:00` : null,
        });
      } else {
        const [kind, id] = runKey.split(":");
        data = await api(`research/structured-analysis/${id}?kind=${kind}`);
      }
      if (token !== requestId.current) return;
      show(data);
      if (create) {
        const history = await api(`research/structured-analysis${suffix}`);
        if (token === requestId.current) {
          setRuns(history.runs);
          setRunKey(
            data.pipeline
              ? `pipeline:${data.pipeline.run_id}`
              : `worker:${data.run.run_id}`,
          );
        }
      }
    } catch (err) {
      if (token === requestId.current) {
        setView(null);
        setError(err.message);
      }
    } finally {
      setBusy((value) => (value === action ? "" : value));
    }
  }
  const cell = view?.cells[chosen];
  const source = view?.sources.find((row) => row.index === cell?.source_index);
  const locators = cell
    ? (field === "all"
        ? fields.map(([key]) => cell.citations[key])
        : [cell.citations[field]]
      )
        .map((ref) => ref?.source || ref)
        .filter(Boolean)
    : [];
  const supported = ["FPT", "HPG", "VCB"].includes(ticker);
  const creating = busy === "structured-create";
  const opening = busy === "structured-open";

  return (
    <Panel
      title="Phân tích theo ô PDF"
      className="structured-panel"
      subtitle="Đọc chỉ tiêu, chọn ô có sẵn và xem từng vị trí bằng chứng trên PDF."
    >
      <div className="structured-body">
        <div className="structured-action-row">
          <div>
            <strong>Dùng câu hỏi và doanh nghiệp ở trên</strong>
            <p className="footnote">
              Nêu một năm báo cáo rõ ràng. Luồng hiện có cấu hình FPT, HPG, VCB.
            </p>
          </div>
          <button
            className="button primary"
            onClick={() => perform(true)}
            disabled={
              !!busy ||
              !supported ||
              query.trim().length < 2 ||
              (mode === "strict_point_in_time" && !cutoff)
            }
          >
            {creating ? (
              <Loader2 className="spin" size={16} />
            ) : (
              <FileSearch size={16} />
            )}
            Phân tích ô PDF
          </button>
        </div>
        <p className="footnote">
          Chạy mới có tối đa 3 lượt sinh bằng mô hình local, không tự chạy lại.
          Mở kết quả đã lưu không gọi mô hình.
        </p>
        <div className="structured-history">
          <label>
            Kết quả đã lưu
            <select
              aria-label="Lượt phân tích theo ô đã lưu"
              value={runKey}
              onChange={(event) => setRunKey(event.target.value)}
              disabled={!!busy}
            >
              <option value="">
                {loadingHistory
                  ? "Đang tải lịch sử…"
                  : runs.length
                    ? "Chọn lượt phân tích"
                    : "Chưa có lượt đã lưu"}
              </option>
              {runs.map((run) => (
                <option
                  key={keyOf(run)}
                  value={keyOf(run)}
                  disabled={run.status === "integrity_failed"}
                >
                  {run.ticker || "—"} · {status(run.status)} ·{" "}
                  {timeOf(run.run_id)}
                </option>
              ))}
            </select>
          </label>
          <button
            className="button"
            disabled={!!busy || !runKey}
            onClick={() => perform(false)}
          >
            {opening ? (
              <Loader2 className="spin" size={16} />
            ) : (
              <RefreshCw size={16} />
            )}{" "}
            Mở kết quả theo ô
          </button>
        </div>
        {creating && (
          <Notice>
            Đang đọc tài liệu và chọn ô. Tác vụ có thể mất vài phút; không cần
            bấm lại.
          </Notice>
        )}
        {opening && (
          <Notice>Đang kiểm tra lại nguồn, ô bảng và đầu ra đã lưu.</Notice>
        )}
        {error && <Notice tone="error">{error}</Notice>}
        {view && (
          <div className="structured-result">
            <div className="structured-result-heading">
              <strong>
                {view.run.ticker} · {status(view.run.status)}
              </strong>
              <span>
                {view.run.mode === "strict_point_in_time"
                  ? "Point-in-Time strict"
                  : "Tài liệu hiện tại"}{" "}
                · {view.replay === "passed" ? "Replay khớp" : "Tác vụ đã dừng"}
              </span>
            </div>
            <p className="table-saved-question">
              Câu hỏi của lượt này: {view.run.question}
            </p>
            {view.run.decision_at && (
              <p className="footnote">
                Mốc quyết định:{" "}
                {new Date(view.run.decision_at).toLocaleString("vi-VN", {
                  timeZone: "Asia/Ho_Chi_Minh",
                })}{" "}
                · giờ Việt Nam.
              </p>
            )}
            <div className="structured-counts">
              <div>
                <b>{view.cells.length}</b>
                <span>Ô đưa vào model</span>
              </div>
              <div>
                <b>{view.selected_count}</b>
                <span>Ô được chọn</span>
              </div>
              <div>
                <b>0</b>
                <span>Fact xác nhận độc lập</span>
              </div>
            </div>
            <Notice>
              Ứng viên chưa có đối chiếu độc lập. Phần này cho xem nguồn, chưa
              xác nhận câu trả lời hoặc sinh dự báo giao dịch.
            </Notice>
            {!cell && (
              <div className="structured-empty">
                <h3>
                  {view.run.status === "stopped_source_runtime"
                    ? "Dừng trước bước chọn ô"
                    : "Chưa có ô để đối chiếu"}
                </h3>
                <p>
                  {view.run.mode === "strict_point_in_time" &&
                  view.run.status === "abstained"
                    ? "Chưa có bằng chứng đủ điều kiện tại mốc quyết định. Hệ thống không dùng tài liệu hiện tại để thay thế."
                    : view.run.status === "stopped_source_runtime"
                      ? "Mô hình ở bước đọc tài liệu chưa hoàn tất hoặc chưa xác minh được trạng thái. Không gọi tiếp để tránh một lượt chạy lại ẩn."
                      : "Nguồn hoặc lựa chọn của mô hình chưa đủ điều kiện. Lượt chạy và lý do dừng được giữ trong lịch sử."}
                </p>
              </div>
            )}
            {cell && source && (
              <div className="structured-layout">
                <div className="structured-cells">
                  <div
                    className="structured-candidate-list"
                    aria-label="Các ô PDF được đưa vào model"
                  >
                    {view.cells.map((row, index) => (
                      <button
                        key={row.candidate_id}
                        onClick={() => setChosen(index)}
                        className={`structured-cell ${index === chosen ? "active" : ""}`}
                        aria-pressed={index === chosen}
                      >
                        <span>
                          {row.model_selected
                            ? "Model chọn · chờ đối chiếu"
                            : "Ứng viên khác"}{" "}
                          · {row.year}
                        </span>
                        <strong>{row.label}</strong>
                        <b>
                          {row.value} <small>{row.unit}</small>
                        </b>
                      </button>
                    ))}
                  </div>
                  <p className="footnote">
                    Phạm vi nguồn: {scope(cell.observed_statement_scope)}. Số
                    giữ nguyên từ ô PDF.
                  </p>
                  <div
                    className="structured-fields"
                    aria-label="Chọn vị trí bằng chứng"
                  >
                    {fields.map(([key, label]) => (
                      <button
                        key={key}
                        className="button"
                        aria-pressed={field === key}
                        onClick={() => setField(key)}
                      >
                        {label}
                      </button>
                    ))}
                    <button
                      className="button"
                      aria-pressed={field === "all"}
                      onClick={() => setField("all")}
                    >
                      Cả 5 vị trí
                    </button>
                  </div>
                  <p className="structured-source-text">
                    {field === "all"
                      ? "Đang tô cả năm phần bằng chứng."
                      : (cell.citations[field]?.source || cell.citations[field])
                          ?.text}
                  </p>
                  <p className="footnote">
                    Các trường có vị trí riêng; nội dung ghép lại không phải một
                    quote liền mạch.
                  </p>
                </div>
                <div className="table-source-view">
                  <div className="table-source-toolbar">
                    <strong>PDF · trang {source.page}</strong>
                    <button
                      className="text-button"
                      onClick={() => setZoom(!zoom)}
                    >
                      {zoom ? "Vừa khung" : "Phóng to trang"}
                    </button>
                    <a href={source.raw_url} target="_blank" rel="noreferrer">
                      Mở PDF <ExternalLink size={12} />
                    </a>
                  </div>
                  <div className="table-page-scroll">
                    {!imageError ? (
                      <div
                        className={`table-page-canvas ${zoom ? "zoomed" : ""}`}
                        style={{
                          aspectRatio: `${source.width} / ${source.height}`,
                        }}
                      >
                        <img
                          src={source.image_url}
                          alt={`Nguồn PDF trang ${source.page} của ${view.run.ticker}`}
                          onError={() => setImageError(true)}
                        />
                        <svg
                          role="img"
                          aria-label="Vị trí nguồn của ô PDF đang chọn"
                          viewBox={`0 0 ${source.width} ${source.height}`}
                        >
                          {locators.map((ref, index) => (
                            <rect
                              key={index}
                              x={ref.bbox[0]}
                              y={ref.bbox[1]}
                              width={ref.bbox[2] - ref.bbox[0]}
                              height={ref.bbox[3] - ref.bbox[1]}
                              stroke="#b86b13"
                              strokeWidth={source.width / 650}
                              fill="rgba(255,184,60,.25)"
                            />
                          ))}
                        </svg>
                      </div>
                    ) : (
                      <p className="structured-empty">
                        Không tải được ảnh đã kiểm tra. Dùng liên kết “Mở PDF”
                        để xem nguồn.
                      </p>
                    )}
                  </div>
                </div>
              </div>
            )}
            <details className="table-provenance">
              <summary>Dấu vết lượt phân tích</summary>
              <p>
                Lượt ô: {view.run.run_id} ·{" "}
                {view.pipeline?.generation_calls ?? view.run.generation_calls}{" "}
                lượt sinh đã lưu.
              </p>
              {view.pipeline && (
                <p>
                  Luồng phân tích: {view.pipeline.run_id} ·{" "}
                  {view.pipeline.status}
                </p>
              )}
              {source && <p>SHA-256 PDF: {source.content_hash}</p>}
              {view.failure && <p>Lý do kỹ thuật đã lưu: {view.failure}</p>}
            </details>
          </div>
        )}
      </div>
    </Panel>
  );
}
