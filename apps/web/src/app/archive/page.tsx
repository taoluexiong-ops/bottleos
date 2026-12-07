export default function ArchivePage() {
  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between border-b border-[var(--border-hairline)] pb-4">
        <div>
          <p className="editorial-label">Personal Cellar & Tasting Notes</p>
          <h1 className="font-editorial text-3xl font-medium">Archive · 个人酒志</h1>
        </div>
        <button
          type="button"
          className="px-4 py-2 rounded-[var(--radius-md)] bg-[var(--accent-burgundy)] text-white text-sm font-medium"
        >
          + 记录一瓶
        </button>
      </div>

      <div className="editorial-card p-8 text-center space-y-2">
        <p className="font-editorial text-xl">尚未收录品饮记录</p>
        <p className="text-sm text-[var(--text-secondary)]">
          Sprint 3 将接入一键拍酒标自动补全标准酒名、当日市场均价、精简酒评及开瓶时的 Biodynamic 状态。
        </p>
      </div>
    </div>
  );
}
