import { useState } from "react";
import type { FormEvent } from "react";
import { ApiError, clearAuthToken, login, setAuthToken } from "../../shared/api/client";
import type { AuthUser } from "../../shared/api/types";

const demoAccounts: Array<{ label: string; email: string; hint: string }> = [
  { label: "申请人 · Kai", email: "kai@northstar.example", hint: "自助提问、创建工单、查看我的工单与进度" },
  { label: "支持处理员 · Li", email: "support@northstar.example", hint: "工单队列、运营看板、诊断与回复" },
  { label: "录制创建者 · Mina", email: "creator@northstar.example", hint: "支持角色，可处理诊断审批中断" },
  { label: "知识管理员 · Qiao", email: "kb@northstar.example", hint: "知识文档、知识缺口、质量评测" },
  { label: "管理员 · Rui", email: "admin@northstar.example", hint: "拥有全部角色能力" },
];

export function LoginPage({ onLoggedIn }: { onLoggedIn: (user: AuthUser) => void }) {
  const [email, setEmail] = useState("support@northstar.example");
  const [password, setPassword] = useState("Demo@1234");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function doLogin(targetEmail: string, targetPassword: string) {
    setBusy(true);
    setError("");
    try {
      const result = await login(targetEmail, targetPassword);
      setAuthToken(result.access_token);
      onLoggedIn(result.user);
    } catch (reason) {
      clearAuthToken();
      setError(reason instanceof ApiError ? reason.message : "登录失败，请确认后端服务已启动。");
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void doLogin(email.trim(), password);
  }

  return (
    <main className="shell login-shell">
      <p className="eyebrow">企业会议 SaaS · 自助支持工作台</p>
      <h1>登录</h1>
      <p className="intro">使用演示账号体验不同角色的完整流程：提问 → 带依据回答 → 确认建单 → 支持处理 → 用户查看进度与评价。</p>
      <section className="login-card">
        <form className="login-form" onSubmit={onSubmit}>
          <label className="form-field">邮箱<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
          <label className="form-field">密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
          <button className="primary-button" disabled={busy} type="submit">{busy ? "登录中…" : "登录"}</button>
          {error && <p className="run-error" role="alert">{error}</p>}
        </form>
        <div className="demo-accounts">
          <p className="section-kicker">演示账号（密码默认 Demo@1234）</p>
          {demoAccounts.map((account) => (
            <button key={account.email} type="button" className="demo-account" disabled={busy} onClick={() => void doLogin(account.email, "Demo@1234")}>
              <strong>{account.label}</strong>
              <span>{account.email}</span>
              <small>{account.hint}</small>
            </button>
          ))}
        </div>
      </section>
      <p className="identity-note">生产部署请在 `.env` 设置 `AUTH_SECRET` 并将 `AUTH_REQUIRED=true`，同时替换演示账号密码。</p>
    </main>
  );
}
