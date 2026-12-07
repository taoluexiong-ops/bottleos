export default function ProfilePage() {
  return (
    <div className="space-y-6">
      <div className="border-b border-[var(--border-hairline)] pb-4">
        <p className="editorial-label">Account & Preferences</p>
        <h1 className="font-editorial text-3xl font-medium">Profile · 个人设置</h1>
      </div>

      <div className="editorial-card divide-y divide-[var(--border-hairline)]">
        <div className="p-5 flex items-center justify-between">
          <div>
            <p className="text-sm font-medium">当前阶段模式</p>
            <p className="text-xs text-[var(--text-secondary)]">Stage 1 Private Alpha · BYOK（支持 Gemini / OpenAI）</p>
          </div>
          <span className="editorial-label text-[var(--semantic-value)]">Beta</span>
        </div>
        <div className="p-5 flex items-center justify-between">
          <div>
            <p className="text-sm font-medium">个人档案导出</p>
            <p className="text-xs text-[var(--text-secondary)]">支持 CSV / JSON 格式备份全部品酒记录</p>
          </div>
          <span className="text-xs text-[var(--text-secondary)]">Sprint 3 开放</span>
        </div>
      </div>
    </div>
  );
}
