"use client";

import { BottleOSClient, type HealthResponse } from "@bottleos/api-client";
import { useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export default function ProfilePage() {
  const client = useMemo(() => new BottleOSClient(API_BASE), []);
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    client
      .getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, [client]);

  return (
    <div className="space-y-6">
      <div className="space-y-1 border-b border-[var(--border-hairline)] pb-4">
        <p className="editorial-label">Account &amp; Preferences</p>
        <h1 className="font-editorial text-3xl sm:text-4xl font-medium text-[var(--text-primary)]">
          <span className="block whitespace-nowrap">Member Profile</span>
          <span className="block text-2xl sm:text-3xl text-[var(--text-primary)]/90 whitespace-nowrap mt-0.5">
            账户偏好与数据管理
          </span>
        </h1>
      </div>

      <div className="editorial-card divide-y divide-[var(--border-hairline)]">
        <div className="p-5 flex items-center justify-between">
          <div>
            <p className="text-sm font-medium">当前运行阶段</p>
            <p className="text-xs text-[var(--text-secondary)]">
              Stage 1 Private Alpha · 个人免登录直用（已预留 Supabase JWT Auth 接口）
            </p>
          </div>
          <span className="editorial-label text-[var(--semantic-value)]">Beta</span>
        </div>

        <div className="p-5 flex items-center justify-between">
          <div>
            <p className="text-sm font-medium">后端引擎与数据底座</p>
            <p className="text-xs text-[var(--text-secondary)]">
              {health
                ? `DB: ${health.database} · Redis: ${health.redis} · 默认模型: ${health.llm_default_provider} · 搜索: ${health.search_default_provider}`
                : "连接本地 FastAPI 后端 (http://localhost:8000)"}
            </p>
          </div>
          <span className={`editorial-label ${health?.status === "ok" ? "text-[var(--semantic-value)]" : "text-[var(--semantic-caution)]"}`}>
            {health?.status === "ok" ? "Online" : "Offline"}
          </span>
        </div>

        <div className="p-5 flex items-center justify-between">
          <div>
            <p className="text-sm font-medium">个人档案导出</p>
            <p className="text-xs text-[var(--text-secondary)]">随时备份全部品酒记录与开瓶生物动力日数据</p>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <a
              href={`${API_BASE}/api/v1/archives/export?fmt=csv`}
              className="text-[var(--accent-burgundy)] underline underline-offset-2"
            >
              CSV
            </a>
            <a
              href={`${API_BASE}/api/v1/archives/export?fmt=json`}
              className="text-[var(--accent-burgundy)] underline underline-offset-2"
            >
              JSON
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}
