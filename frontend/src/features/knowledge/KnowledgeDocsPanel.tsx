import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  ApiError,
  getWikiStatus,
  importKnowledgeDocument,
  listKnowledgeDocuments,
  searchKnowledge,
  setKnowledgeDocumentActive,
} from "../../shared/api/client";
import type {
  KnowledgeDocument,
  KnowledgeDocumentImport,
  KnowledgeSearchResponse,
  WikiStatus,
} from "../../shared/api/types";

const emptyForm: KnowledgeDocumentImport = {
  format: "markdown",
  id: "",
  title: "",
  source_url: "",
  source_version: "v1",
  content: "",
};

export function KnowledgeDocsPanel() {
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [wiki, setWiki] = useState<WikiStatus | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyId, setBusyId] = useState("");
  const [form, setForm] = useState<KnowledgeDocumentImport>(emptyForm);
  const [importing, setImporting] = useState(false);
  const [query, setQuery] = useState("云录制怎么分享给同事");
  const [searchResult, setSearchResult] = useState<KnowledgeSearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState("");

  async function load() {
    try {
      setDocuments(await listKnowledgeDocuments());
      setWiki(await getWikiStatus());
      setError("");
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "无法读取知识库文档列表。");
    }
  }

  useEffect(() => { void load(); }, []);

  async function toggle(document: KnowledgeDocument) {
    setBusyId(document.id);
    try {
      await setKnowledgeDocumentActive(document.id, !document.is_active);
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "更新文档状态失败。");
    } finally { setBusyId(""); }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setImporting(true); setError(""); setNotice("");
    try {
      const result = await importKnowledgeDocument(form);
      setNotice(`已导入「${result.title}」（${result.chunk_count} 个切片，版本 ${result.source_version}）。`);
      setForm({ ...emptyForm });
      await load();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "导入失败，请检查字段与内容格式。");
    } finally { setImporting(false); }
  }

  async function runSearch(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearching(true); setSearchError("");
    try {
      setSearchResult(await searchKnowledge({ query: query.trim(), limit: 5 }));
    } catch (reason) {
      setSearchError(reason instanceof ApiError ? reason.message : "检索调试失败。");
    } finally { setSearching(false); }
  }

  return (
    <section className="queue-card knowledge-card" aria-labelledby="docs-title">
      <div className="queue-heading">
        <div>
          <p className="section-kicker">知识运营</p>
          <h2 id="docs-title">知识文档与版本</h2>
        </div>
        <span className="queue-count">{documents.length} 篇 · 生效 {documents.filter((item) => item.is_active).length} 篇</span>
      </div>
      {wiki && <div className="wiki-strip">
        <span><strong>{wiki.pages}</strong> 页面</span>
        <span><strong>{wiki.active}</strong> 生效</span>
        <span><strong>{wiki.superseded}</strong> 已取代</span>
        <span><strong>{wiki.expired}</strong> 已失效</span>
        <span><strong>{wiki.raw_sources}</strong> 原始资料</span>
        <span className={wiki.error_count > 0 ? "wiki-bad" : "wiki-ok"}>{wiki.error_count} error / {wiki.warning_count} warning</span>
      </div>}
      {error && <p className="queue-message queue-error" role="alert">{error}</p>}
      {notice && <p className="success-note knowledge-notice" role="status">{notice}</p>}

      <form className="knowledge-search" onSubmit={runSearch}>
        <div>
          <p className="section-kicker">检索调试（仅内部角色）</p>
          <p className="draft-meta">输入用户问法，查看命中的 chunk、小节、分数构成与生效日期过滤结果。</p>
        </div>
        <div className="queue-search">
          <input aria-label="检索调试查询" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="输入问题，例如：同企业成员如何申请看录制" maxLength={2000} />
          <button type="submit" className="primary-button" disabled={searching || !query.trim()}>{searching ? "检索中…" : "检索"}</button>
        </div>
        {searchError && <p className="run-error" role="alert">{searchError}</p>}
        {searchResult && <div className="search-results">
          <p className="draft-meta">查询「{searchResult.query}」 · 生效日期 {searchResult.as_of} · 命中 {searchResult.count} 个 chunk</p>
          {searchResult.results.map((item, index) => (
            <article key={`${item.document_id}-${item.chunk_index}`} className="search-hit">
              <div className="search-hit-head">
                <strong>[{index + 1}] {item.title} · {item.section}</strong>
                <span className="score-pill">{item.score.toFixed(3)}</span>
              </div>
              <p>{item.preview}</p>
              <div className="search-hit-meta">
                <span>{item.document_id} · chunk {item.chunk_index} · v{item.source_version}</span>
                <span>lexical {item.lexical_score.toFixed(3)} · semantic {item.semantic_score.toFixed(3)} · coverage {item.coverage.toFixed(3)} · meta {item.meta_coverage.toFixed(3)}</span>
              </div>
            </article>
          ))}
          {searchResult.results.length === 0 && <p className="queue-message">没有命中 chunk，可检查查询词或确认文档是否生效。</p>}
        </div>}
      </form>

      <ul className="doc-list">
        {documents.map((document) => (
          <li key={document.id} className={document.is_active ? "doc-item" : "doc-item doc-inactive"}>
            <div className="doc-copy">
              <strong>{document.title}</strong>
              <span>{document.id} · 版本 {document.source_version} · {document.chunk_count} 个切片 · {document.is_active ? "生效中" : "已停用"}</span>
              <a href={document.source_url} target="_blank" rel="noreferrer">来源链接</a>
            </div>
            <button type="button" className="quiet-button" disabled={busyId === document.id} onClick={() => void toggle(document)}>
              {document.is_active ? "停用" : "启用"}
            </button>
          </li>
        ))}
      </ul>
      <form className="doc-import" onSubmit={submit}>
        <p className="section-kicker">导入知识（Markdown 需包含一级标题；JSON 可用标题字段）</p>
        <div className="doc-form-row">
          <label className="form-field">格式
            <select value={form.format} onChange={(event) => setForm({ ...form, format: event.target.value as "json" | "markdown" })}>
              <option value="markdown">Markdown</option>
              <option value="json">JSON</option>
            </select>
          </label>
          <label className="form-field">文档 ID<input value={form.id} required maxLength={120} onChange={(event) => setForm({ ...form, id: event.target.value })} placeholder="例如 help-recording-share-v3" /></label>
          <label className="form-field">标题<input value={form.title} required maxLength={240} onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="例如 云录制分享说明" /></label>
          <label className="form-field">来源版本<input value={form.source_version} required maxLength={32} onChange={(event) => setForm({ ...form, source_version: event.target.value })} /></label>
        </div>
        <label className="form-field">来源 URL<input value={form.source_url} required maxLength={1000} onChange={(event) => setForm({ ...form, source_url: event.target.value })} placeholder="https://help.example.com/..." /></label>
        <label className="form-field">正文内容<textarea rows={6} required maxLength={100000} value={form.content} onChange={(event) => setForm({ ...form, content: event.target.value })} placeholder="# 云录制分享说明&#10;## 同企业成员申请&#10;..." /></label>
        <div className="button-row">
          <button className="primary-button" type="submit" disabled={importing}>{importing ? "导入中…" : "导入并索引"}</button>
          <button className="quiet-button" type="button" disabled={importing} onClick={() => setForm(emptyForm)}>清空</button>
        </div>
      </form>
    </section>
  );
}
