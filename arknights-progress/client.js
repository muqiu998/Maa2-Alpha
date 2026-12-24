window.__ModuleLoader__.load({
  id: '@local/arknights-progress',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const NS = 'arknights-progress';
    const PANEL_ID = 'arknights-progress';
    const ENDPOINT = '/api/arknights-progress';
    const POLL_MS = 5000;

    const MESSAGES = {
      zh: {
        nav: '明日方舟进度',
        title: '明日方舟 · 关卡进度',
        eyebrow: '从游戏关卡表自动识别',
        subtitle: '篇章与关卡数量自动识别，通关状态读取自 MAA 运行记录',
        autoRefresh: '自动刷新',
        refresh: '刷新',
        desktop: '打开桌面版',
        desktopOpening: '正在打开…',
        desktopError: '打开桌面版失败',
        desktopHint: '打开 Frostline 独立窗口',
        desktopUnavailable: '桌面版启动服务尚未加载，请重新加载插件或重启 DSH 后重试。',
        desktopUnconfirmed: '没有收到桌面版的启动确认。',
        desktopTimeout: '打开桌面版超时，请稍后重试。',
        updatedAt: '更新于',
        loading: '正在读取关卡数据…',
        loadingDetail: '正在读取该篇章…',
        loadError: '读取进度失败',
        retry: '重试',
        statCurrent: '当前篇章',
        statProgress: '当前篇章通关',
        statChapters: '自动识别篇章',
        statEntries: '全游戏关卡条目',
        statChaptersHint: '主线 {main} · 活动 {activity}',
        statEntriesHint: '其他玩法 {other} 条',
        current: '当前',
        backToCurrent: '回到当前',
        chapters: '篇章',
        eventChapters: '活动篇章',
        mainlineChapters: '主线篇章',
        shownOfTotal: '显示 {shown} / 共 {total}',
        eventsNote: '只列出当前活动和有运行记录的活动',
        nodesCount: '节点 {n}',
        entriesCount: '条目 {n}',
        manual: '手动记录',
        currentStage: '当前关卡',
        latestClear: '最近通关',
        latestAttempt: '最新尝试',
        attemptCount: '第 {n} 次尝试',
        resultClear: '通关',
        resultFailed: '失败',
        resultUnknown: '结果未知',
        statusCleared: '已通关',
        statusCurrent: '当前关卡',
        statusNotCleared: '未通关',
        statusUnknown: '结果未知',
        statusNotStarted: '未开始',
        statusNoRecord: '未记录',
        modeNormal: '普通',
        modeRaid: '突袭',
        modeHard: '磨难',
        modeExtra: '额外',
        catCombat: '作战关卡',
        catRaid: '突袭',
        catHard: '高难',
        catStory: '剧情',
        catTutorial: '教学',
        catInterlude: '插曲',
        catExtra: '支线',
        catOther: '其他',
        sectionMainEvent: '作战关卡',
        sectionMainline: '主线关卡',
        sectionEx: 'EX 关卡',
        sectionStory: '剧情',
        sectionTutorial: '教学',
        sectionExtra: '支线 / 高难',
        sectionInterlude: '插曲',
        sectionOther: '其他',
        noCurrentRecord: '此篇章还没有 MAA 战斗记录',
        emptyChapter: '这个篇章没有可显示的关卡',
        sourcePrefix: '数据源',
        sourceGame: '游戏关卡表',
        sourceRuns: 'MAA 运行记录',
        sourceManual: '手动补录',
        pollNote: '每 5 秒自动刷新',
        warnings: '提示',
        eventTag: '活动篇章',
        mainlineTag: '主线篇章',
      },
      en: {
        nav: 'Arknights progress',
        title: 'Arknights · Stage progress',
        eyebrow: 'Auto-discovered from game data',
        subtitle: 'Chapter and stage counts are discovered automatically; clear state comes from MAA run records',
        autoRefresh: 'Auto refresh',
        refresh: 'Refresh',
        desktop: 'Open desktop',
        desktopOpening: 'Opening…',
        desktopError: 'Could not open the desktop app',
        desktopHint: 'Open the standalone Frostline window',
        desktopUnavailable: 'The desktop launch service is not loaded yet. Reload the plugin or restart DSH and try again.',
        desktopUnconfirmed: 'The desktop launch was not confirmed.',
        desktopTimeout: 'Opening the desktop app timed out. Try again.',
        updatedAt: 'Updated',
        loading: 'Reading stage data…',
        loadingDetail: 'Loading chapter…',
        loadError: 'Could not read progress',
        retry: 'Retry',
        statCurrent: 'Current chapter',
        statProgress: 'Current chapter clear',
        statChapters: 'Chapters discovered',
        statEntries: 'Stage entries in game',
        statChaptersHint: 'Main {main} · Events {activity}',
        statEntriesHint: 'Other modes {other} entries',
        current: 'Current',
        backToCurrent: 'Back to current',
        chapters: 'Chapters',
        eventChapters: 'Event chapters',
        mainlineChapters: 'Mainline chapters',
        shownOfTotal: 'Showing {shown} of {total}',
        eventsNote: 'Only the current event and events with run records are listed',
        nodesCount: '{n} nodes',
        entriesCount: '{n} entries',
        manual: 'Manual record',
        currentStage: 'Current stage',
        latestClear: 'Latest clear',
        latestAttempt: 'Latest attempt',
        attemptCount: 'Attempt {n}',
        resultClear: 'clear',
        resultFailed: 'failed',
        resultUnknown: 'unknown',
        statusCleared: 'Cleared',
        statusCurrent: 'Current stage',
        statusNotCleared: 'Not cleared',
        statusUnknown: 'Result unknown',
        statusNotStarted: 'Not started',
        statusNoRecord: 'No record',
        modeNormal: 'Normal',
        modeRaid: 'Challenge',
        modeHard: 'Hard',
        modeExtra: 'Extra',
        catCombat: 'Combat',
        catRaid: 'Challenge',
        catHard: 'Hard',
        catStory: 'Story',
        catTutorial: 'Tutorial',
        catInterlude: 'Interlude',
        catExtra: 'Side',
        catOther: 'Other',
        sectionMainEvent: 'Combat stages',
        sectionMainline: 'Mainline stages',
        sectionEx: 'EX stages',
        sectionStory: 'Story',
        sectionTutorial: 'Tutorial',
        sectionExtra: 'Side / hard stages',
        sectionInterlude: 'Interlude',
        sectionOther: 'Other',
        noCurrentRecord: 'No MAA battle records for this chapter yet',
        emptyChapter: 'No stages to show for this chapter',
        sourcePrefix: 'Sources',
        sourceGame: 'game stage table',
        sourceRuns: 'MAA run records',
        sourceManual: 'manual records',
        pollNote: 'Refreshes every 5 seconds',
        warnings: 'Warnings',
        eventTag: 'Event chapter',
        mainlineTag: 'Mainline chapter',
      },
    };

    const CSS = `
.akp-root {
  box-sizing: border-box;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: calc(28px + var(--dsh-frame-top-clearance, 0px)) max(24px, min(4vw, 44px)) 24px;
  color: var(--dsw-alias-label-primary);
  background: var(--dsw-alias-bg-base);
  font-family: inherit;
  font-size: 13px;
  line-height: 1.45;
}
.akp-root *, .akp-root *::before, .akp-root *::after { box-sizing: border-box; }
.akp-header {
  flex: none;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  padding: 0 2px 16px;
}
.akp-heading { min-width: 0; }
.akp-eyebrow {
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: .08em;
  margin-bottom: 4px;
}
.akp-title {
  margin: 0;
  font-size: 22px;
  font-weight: 650;
  line-height: 28px;
  letter-spacing: -.01em;
}
.akp-subtitle {
  margin: 5px 0 0;
  color: var(--dsw-alias-label-secondary);
  font-size: 12px;
  line-height: 18px;
}
.akp-header-actions {
  flex: none;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 8px;
}
.akp-live {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
  white-space: nowrap;
}
.akp-live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--dsw-alias-state-success-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--dsw-alias-state-success-primary) 14%, transparent);
}
.akp-live.is-error .akp-live-dot {
  background: var(--dsw-alias-state-warn-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--dsw-alias-state-warn-primary) 14%, transparent);
}
.akp-updated {
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.akp-button {
  appearance: none;
  border: 1px solid var(--dsw-alias-border-l2);
  border-radius: 8px;
  background: var(--dsw-alias-bg-layer-1);
  color: var(--dsw-alias-label-primary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  line-height: 18px;
  padding: 5px 11px;
  transition: background .15s ease, border-color .15s ease;
}
.akp-button:hover { background: var(--dsw-alias-bg-layer-2); border-color: var(--dsw-alias-brand-primary); }
.akp-button:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary); outline-offset: 2px; }
.akp-button:disabled { cursor: progress; opacity: .68; }
.akp-button-desktop {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
  background: color-mix(in srgb, var(--dsw-alias-brand-primary) 10%, var(--dsw-alias-bg-layer-1));
  border-color: color-mix(in srgb, var(--dsw-alias-brand-primary) 42%, var(--dsw-alias-border-l2));
}
.akp-button-desktop:hover { background: color-mix(in srgb, var(--dsw-alias-brand-primary) 17%, var(--dsw-alias-bg-layer-1)); }
.akp-button-desktop.is-busy { cursor: progress; opacity: .68; }
.akp-button-ghost { background: transparent; color: var(--dsw-alias-label-secondary); }
.akp-alert {
  flex: none;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0 0 12px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--dsw-alias-state-error-primary) 35%, transparent);
  border-radius: 9px;
  color: var(--dsw-alias-state-error-primary);
  background: color-mix(in srgb, var(--dsw-alias-state-error-primary) 7%, transparent);
  font-size: 12px;
  overflow-wrap: anywhere;
}
.akp-alert-warn {
  border-color: color-mix(in srgb, var(--dsw-alias-state-warn-primary) 35%, transparent);
  color: var(--dsw-alias-state-warn-primary);
  background: color-mix(in srgb, var(--dsw-alias-state-warn-primary) 7%, transparent);
}
.akp-alert-message { flex: 1 1 240px; min-width: 0; }
.akp-loading {
  flex: 1;
  min-height: 180px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: var(--dsw-alias-label-secondary);
  text-align: center;
}
.akp-error-page {
  flex: 1;
  min-height: 180px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  text-align: center;
}
.akp-error-title { color: var(--dsw-alias-state-error-primary); font-size: 15px; font-weight: 600; }
.akp-error-detail { max-width: 560px; color: var(--dsw-alias-label-secondary); font-size: 12px; overflow-wrap: anywhere; }
.akp-spinner {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 2px solid var(--dsw-alias-border-l2);
  border-top-color: var(--dsw-alias-brand-primary);
  animation: akp-spin .8s linear infinite;
}
.akp-spinner-small { width: 14px; height: 14px; border-width: 2px; }
@keyframes akp-spin { to { transform: rotate(360deg); } }
.akp-stats {
  flex: none;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.akp-stat {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 11px 13px 12px;
  border: 1px solid var(--dsw-alias-border-l1);
  border-radius: 12px;
  background: var(--dsw-alias-bg-layer-1);
}
.akp-stat-label { color: var(--dsw-alias-label-secondary); font-size: 11px; line-height: 16px; }
.akp-stat-value {
  color: var(--dsw-alias-label-primary);
  font-size: 21px;
  font-weight: 650;
  line-height: 26px;
  font-variant-numeric: tabular-nums;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.akp-stat-value.is-text { font-size: 15px; line-height: 22px; }
.akp-stat-hint { color: var(--dsw-alias-label-secondary); font-size: 11px; line-height: 16px; overflow: hidden; text-overflow: ellipsis; }
.akp-bar {
  height: 4px;
  width: 100%;
  border-radius: 99px;
  background: var(--dsw-alias-bg-layer-2);
  overflow: hidden;
}
.akp-bar-fill {
  height: 100%;
  border-radius: 99px;
  background: var(--dsw-alias-brand-primary);
  transition: width .35s ease;
}
.akp-bar-fill.is-success { background: var(--dsw-alias-state-success-primary); }
.akp-layout {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 238px minmax(0, 1fr);
  gap: 14px;
}
.akp-aside {
  min-height: 0;
  overflow: auto;
  padding: 9px;
  border: 1px solid var(--dsw-alias-border-l1);
  border-radius: 14px;
  background: var(--dsw-alias-bg-layer-1);
}
.akp-aside-heading {
  padding: 3px 7px 8px;
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: .04em;
}
.akp-group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 7px 5px;
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
  font-weight: 600;
}
.akp-group-head + .akp-group { margin-bottom: 2px; }
.akp-group-count { color: var(--dsw-alias-label-secondary); font-weight: 400; font-variant-numeric: tabular-nums; }
.akp-aside-note {
  padding: 0 7px 4px;
  color: var(--dsw-alias-label-secondary);
  font-size: 10px;
  line-height: 15px;
}
.akp-group { display: flex; flex-direction: column; gap: 2px; }
.akp-chapter {
  appearance: none;
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 9px;
  border: 1px solid transparent;
  border-radius: 9px;
  background: transparent;
  color: inherit;
  cursor: pointer;
  font: inherit;
  text-align: left;
  transition: background .15s ease, border-color .15s ease;
}
.akp-chapter:hover { background: var(--dsw-alias-bg-layer-2); }
.akp-chapter:focus-visible { outline: 2px solid var(--dsw-alias-brand-primary); outline-offset: -2px; }
.akp-chapter.is-selected {
  border-color: color-mix(in srgb, var(--dsw-alias-brand-primary) 55%, transparent);
  background: color-mix(in srgb, var(--dsw-alias-brand-primary) 9%, transparent);
}
.akp-chapter-top { display: flex; align-items: center; gap: 6px; min-width: 0; }
.akp-chapter-prefix {
  flex: none;
  max-width: 54px;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--dsw-alias-label-secondary);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: .03em;
  white-space: nowrap;
}
.akp-chapter-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 600;
}
.akp-current-pill {
  flex: none;
  border-radius: 99px;
  padding: 1px 6px;
  color: var(--dsw-alias-brand-primary);
  background: color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, transparent);
  font-size: 10px;
  line-height: 15px;
  white-space: nowrap;
}
.akp-chapter-sub {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--dsw-alias-label-secondary);
  font-size: 10.5px;
  line-height: 15px;
  font-variant-numeric: tabular-nums;
}
.akp-chapter-sub .akp-sep { opacity: .55; }
.akp-chapter .akp-bar { height: 3px; margin-top: 3px; }
.akp-detail {
  min-width: 0;
  min-height: 0;
  overflow: auto;
  padding: 0 3px 72px 0;
}
.akp-detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 4px 2px 12px;
}
.akp-detail-kicker {
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
  line-height: 16px;
  margin-bottom: 2px;
}
.akp-detail-title { margin: 0; font-size: 20px; line-height: 27px; font-weight: 650; letter-spacing: -.005em; }
.akp-detail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 10px;
  margin-top: 4px;
  color: var(--dsw-alias-label-secondary);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
}
.akp-detail-meta .akp-progress-inline { color: var(--dsw-alias-label-primary); font-weight: 600; }
.akp-panel-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 160px;
  color: var(--dsw-alias-label-secondary);
  font-size: 12px;
}
.akp-card {
  border: 1px solid var(--dsw-alias-border-l1);
  border-radius: 13px;
  background: var(--dsw-alias-bg-layer-1);
  padding: 14px;
  margin-bottom: 12px;
}
.akp-current-card {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  border-color: color-mix(in srgb, var(--dsw-alias-brand-primary) 35%, var(--dsw-alias-border-l1));
  background: color-mix(in srgb, var(--dsw-alias-brand-primary) 5%, var(--dsw-alias-bg-layer-1));
}
.akp-current-card.is-failed { border-color: color-mix(in srgb, var(--dsw-alias-state-error-primary) 45%, transparent); }
.akp-current-card.is-cleared { border-color: color-mix(in srgb, var(--dsw-alias-state-success-primary) 40%, transparent); }
.akp-current-main { min-width: 0; }
.akp-current-kicker {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  color: var(--dsw-alias-label-secondary);
  font-size: 11px;
}
.akp-current-kicker.is-failed { color: var(--dsw-alias-state-error-primary); }
.akp-current-kicker.is-cleared { color: var(--dsw-alias-state-success-primary); }
.akp-current-stage {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 8px;
  font-size: 15px;
  line-height: 22px;
  font-weight: 650;
}
.akp-current-stage .akp-stage-code { font-size: 12px; }
.akp-current-mode { color: var(--dsw-alias-label-secondary); font-size: 11.5px; font-weight: 500; }
.akp-current-meta { color: var(--dsw-alias-label-secondary); font-size: 11.5px; line-height: 18px; margin-top: 2px; }
.akp-cats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.akp-cat { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.akp-cat-head { display: flex; flex-direction: column; align-items: flex-start; gap: 1px; min-width: 0; }
.akp-cat-label { max-width: 100%; color: var(--dsw-alias-label-secondary); font-size: 11px; line-height: 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.akp-cat-value { color: var(--dsw-alias-label-primary); font-size: 12px; font-weight: 600; line-height: 17px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.akp-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  padding: 4px 2px 8px;
}
.akp-section-title { margin: 0; font-size: 13px; font-weight: 650; }
.akp-section-count { color: var(--dsw-alias-label-secondary); font-size: 11px; font-variant-numeric: tabular-nums; }
.akp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(196px, 1fr));
  gap: 8px;
  margin-bottom: 14px;
}
.akp-stage {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 86px;
  padding: 9px 10px 10px;
  border: 1px solid var(--dsw-alias-border-l1);
  border-radius: 10px;
  background: var(--dsw-alias-bg-layer-2);
  transition: border-color .15s ease, background .15s ease;
}
.akp-stage.is-current {
  border-color: var(--dsw-alias-brand-primary);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--dsw-alias-brand-primary) 25%, transparent);
}
.akp-stage.is-complete { background: color-mix(in srgb, var(--dsw-alias-state-success-primary) 4%, var(--dsw-alias-bg-layer-2)); }
.akp-stage-head { display: flex; align-items: center; gap: 7px; min-width: 0; }
.akp-stage-code {
  flex: none;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  border: 1px solid var(--dsw-alias-border-l1);
  border-radius: 5px;
  padding: 1px 5px;
  background: var(--dsw-alias-bg-layer-1);
  color: var(--dsw-alias-label-secondary);
  font-size: 10px;
  font-weight: 700;
  line-height: 16px;
  letter-spacing: .015em;
}
.akp-stage-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 600;
}
.akp-stage-modes { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; margin-top: auto; }
.akp-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  border: 1px solid var(--dsw-alias-border-l1);
  border-radius: 99px;
  padding: 1px 7px;
  color: var(--dsw-alias-label-secondary);
  background: var(--dsw-alias-bg-layer-1);
  font-size: 10.5px;
  line-height: 17px;
  white-space: nowrap;
}
.akp-chip.is-cleared {
  color: var(--dsw-alias-state-success-primary);
  border-color: color-mix(in srgb, var(--dsw-alias-state-success-primary) 30%, transparent);
  background: color-mix(in srgb, var(--dsw-alias-state-success-primary) 10%, transparent);
}
.akp-chip.is-current {
  color: var(--dsw-alias-brand-primary);
  border-color: var(--dsw-alias-brand-primary);
  background: color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, transparent);
  font-weight: 600;
}
.akp-chip.is-failed {
  color: var(--dsw-alias-state-error-primary);
  border-color: color-mix(in srgb, var(--dsw-alias-state-error-primary) 28%, transparent);
  background: color-mix(in srgb, var(--dsw-alias-state-error-primary) 7%, transparent);
}
.akp-chip.is-unknown {
  color: var(--dsw-alias-state-warn-primary);
  border-color: color-mix(in srgb, var(--dsw-alias-state-warn-primary) 30%, transparent);
  background: color-mix(in srgb, var(--dsw-alias-state-warn-primary) 7%, transparent);
}
.akp-chip-star { font-size: 10px; opacity: .9; }
.akp-chip-empty { color: var(--dsw-alias-label-secondary); font-size: 11px; }
.akp-empty { padding: 30px 10px; color: var(--dsw-alias-label-secondary); text-align: center; font-size: 12px; }
.akp-footnote {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  padding: 4px 2px 0;
  color: var(--dsw-alias-label-secondary);
  font-size: 10.5px;
  line-height: 16px;
}
.akp-footnote .akp-sep { opacity: .5; }
.akp-inline-button-link {
  appearance: none;
  border: 0;
  background: transparent;
  padding: 0;
  color: var(--dsw-alias-brand-primary);
  cursor: pointer;
  font: inherit;
  font-size: 11px;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.akp-inline-button-link:hover { opacity: .8; }
@media (max-width: 900px) {
  .akp-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 860px) {
  .akp-root { padding-left: 18px; padding-right: 18px; }
  .akp-layout { grid-template-columns: 1fr; grid-template-rows: minmax(100px, 30%) minmax(0, 1fr); }
  .akp-header { gap: 10px; }
  .akp-header-actions { gap: 8px; }
  .akp-detail { padding-right: 0; }
}
@media (max-width: 620px) {
  .akp-header { flex-direction: column; }
  .akp-header-actions { padding-top: 0; justify-content: flex-start; }
  .akp-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .akp-cats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .akp-grid { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }
}
@media (prefers-reduced-motion: reduce) {
  .akp-spinner { animation: none; }
  .akp-bar-fill, .akp-stage, .akp-button, .akp-chapter { transition: none; }
}
`;

    function formatStamp(value, lang) {
      if (!value) return '';
      const date = new Date(value);
      if (!Number.isFinite(date.getTime())) return '';
      const locale = lang === 'zh' ? 'zh-CN' : 'en-US';
      const now = new Date();
      const sameDay =
        date.getFullYear() === now.getFullYear() &&
        date.getMonth() === now.getMonth() &&
        date.getDate() === now.getDate();
      const options = sameDay
        ? { hour: '2-digit', minute: '2-digit', hour12: false }
        : { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false };
      return date.toLocaleString(locale, options);
    }

    function percentOf(cleared, total) {
      if (!Number.isFinite(total) || total <= 0) return 0;
      return Math.max(0, Math.min(100, Math.round((cleared / total) * 100)));
    }

    function ProgressIcon(owner) {
      const size = owner && owner.size ? owner.size : 16;
      return h(
        'svg',
        {
          width: size,
          height: size,
          viewBox: '0 0 24 24',
          fill: 'none',
          'aria-hidden': true,
          style: { display: 'block' },
        },
        h('path', {
          d: 'M7 20V4.5',
          stroke: 'currentColor',
          strokeWidth: 1.8,
          strokeLinecap: 'round',
        }),
        h('path', {
          d: 'M7 5h9.4l-2.1 3.1L16.4 11H7',
          stroke: 'currentColor',
          strokeWidth: 1.8,
          strokeLinecap: 'round',
          strokeLinejoin: 'round',
        }),
        h('path', {
          d: 'm9.8 14.9 1.9 1.9 3.5-3.7',
          stroke: 'currentColor',
          strokeWidth: 1.8,
          strokeLinecap: 'round',
          strokeLinejoin: 'round',
        })
      );
    }

    function DesktopIcon() {
      return h(
        'svg',
        {
          width: 14,
          height: 14,
          viewBox: '0 0 24 24',
          fill: 'none',
          'aria-hidden': true,
          style: { display: 'block', flex: 'none' },
        },
        h('rect', {
          x: 3,
          y: 4,
          width: 18,
          height: 12,
          rx: 2,
          stroke: 'currentColor',
          strokeWidth: 1.8,
        }),
        h('path', {
          d: 'M8 20h8M12 16v4',
          stroke: 'currentColor',
          strokeWidth: 1.8,
          strokeLinecap: 'round',
        })
      );
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        ctx.effect(
          () =>
            ctx.locale.register(NS, {
              zh: MESSAGES.zh,
              en: MESSAGES.en,
            }),
          'arknights-progress: dictionaries'
        );

        function translate(key, vars) {
          let text = ctx.locale.bind(NS)(key);
          if (typeof text !== 'string' || text === key) text = MESSAGES.en[key] || key;
          if (vars) {
            for (const [name, value] of Object.entries(vars)) {
              text = text.split(`{${name}}`).join(String(value));
            }
          }
          return text;
        }

        const subscribeLocale = (onChange) => ctx.locale.subscribe(onChange);
        const getLocaleSnapshot = () => ctx.locale.getSnapshot();

        function resultLabel(status, t) {
          if (status === 'cleared') return t('resultClear');
          if (status === 'failed') return t('resultFailed');
          return t('resultUnknown');
        }

        function variantState(variant, isCurrent, isCurrentChapter, t) {
          if (variant.cleared) return { key: 'cleared', label: t('statusCleared') };
          if (isCurrent) return { key: 'current', label: t('statusCurrent') };
          if (variant.attempts > 0) {
            if (variant.lastAttemptStatus === 'unknown') return { key: 'unknown', label: t('statusUnknown') };
            return { key: 'failed', label: t('statusNotCleared') };
          }
          if (isCurrentChapter) return { key: 'idle', label: t('statusNotStarted') };
          return { key: 'none', label: t('statusNoRecord') };
        }

        function categoryLabel(key, t) {
          switch (key) {
            case 'combat': return t('catCombat');
            case 'raid': return t('catRaid');
            case 'hard': return t('catHard');
            case 'story': return t('catStory');
            case 'tutorial': return t('catTutorial');
            case 'interlude': return t('catInterlude');
            case 'extra': return t('catExtra');
            default: return t('catOther');
          }
        }

        function sectionLabel(key, chapterKind, t) {
          switch (key) {
            case 'main': return chapterKind === 'mainline' ? t('sectionMainline') : t('sectionMainEvent');
            case 'ex': return t('sectionEx');
            case 'story': return t('sectionStory');
            case 'tutorial': return t('sectionTutorial');
            case 'extra': return t('sectionExtra');
            case 'interlude': return t('sectionInterlude');
            default: return t('sectionOther');
          }
        }

        function modeLabel(mode, t) {
          if (mode === 'raid') return t('modeRaid');
          if (mode === 'hard') return t('modeHard');
          if (mode === 'extra') return t('modeExtra');
          return t('modeNormal');
        }

        function makeVariantRow(mode, variant) {
          if (!variant) return null;
          return { mode, variant };
        }

        function StageCard({ stage, chapter, isCurrentChapter, t, lang }) {
          const variants = [
            makeVariantRow('normal', stage.normal),
            makeVariantRow('raid', stage.raid),
            makeVariantRow('hard', stage.hard),
            ...(stage.extras || []).map((variant) => makeVariantRow('extra', variant)),
          ].filter(Boolean);
          const showMode = variants.length > 1;
          const complete = variants.length > 0 && variants.every(({ variant }) => variant.cleared);
          const cardClass = ['akp-stage'];
          if (stage.current) cardClass.push('is-current');
          if (complete) cardClass.push('is-complete');
          return h(
            'article',
            { className: cardClass.join(' '), 'data-stage-code': stage.code },
            h(
              'div',
              { className: 'akp-stage-head' },
              h('span', { className: 'akp-stage-code', title: stage.code }, stage.code),
              h('span', { className: 'akp-stage-name', title: stage.name }, stage.name)
            ),
            h(
              'div',
              { className: 'akp-stage-modes' },
              variants.length > 0
                ? variants.map(({ mode, variant }, index) => {
                    const isCurrent = Boolean(stage.current && stage.current.mode === mode);
                    const state = variantState(variant, isCurrent, isCurrentChapter, t);
                    const chipClassName =
                      state.key === 'none' || state.key === 'idle'
                        ? 'akp-chip'
                        : `akp-chip is-${state.key}`;
                    return h(
                      'span',
                      {
                        key: `${mode}-${index}`,
                        className: chipClassName,
                        title: variant.attempts > 0 || variant.lastAttemptAt
                          ? `${t('attemptCount', { n: variant.attempts })}${variant.lastAttemptAt ? ` · ${formatStamp(variant.lastAttemptAt, lang)}` : ''}`
                          : undefined,
                      },
                      showMode ? `${modeLabel(mode, t)} · ` : '',
                      state.label,
                      variant.cleared && [2, 3].includes(variant.stars)
                        ? h('span', { className: 'akp-chip-star' }, `${variant.stars}★`)
                        : null
                    );
                  })
                : h('span', { className: 'akp-chip-empty' }, '—')
            )
          );
        }

        function ChapterButton({ summary, isCurrent, isSelected, onSelect, t }) {
          const pct = percentOf(summary.clearedEntries, summary.entryCount);
          return h(
            'button',
            {
              type: 'button',
              className: `akp-chapter${isSelected ? ' is-selected' : ''}`,
              'aria-pressed': isSelected,
              onClick: () => onSelect(summary.key),
            },
            h(
              'div',
              { className: 'akp-chapter-top' },
              summary.kind !== 'mainline' && summary.prefix
                ? h('span', { className: 'akp-chapter-prefix', title: summary.prefix }, summary.prefix)
                : null,
              h('span', { className: 'akp-chapter-title', title: summary.title }, summary.title),
              isCurrent ? h('span', { className: 'akp-current-pill' }, t('current')) : null
            ),
            h(
              'div',
              { className: 'akp-chapter-sub' },
              h('span', null, t('nodesCount', { n: summary.nodeCount })),
              h('span', { className: 'akp-sep' }, '·'),
              h('span', null, t('entriesCount', { n: summary.entryCount }))
            ),
            summary.hasRecords
              ? h(
                  'div',
                  { className: 'akp-chapter-sub' },
                  h('span', null, `${summary.clearedEntries} / ${summary.entryCount}`),
                  h('span', { className: 'akp-sep' }, '·'),
                  h('span', null, `${pct}%`)
                )
              : null,
            summary.hasRecords
              ? h(
                  'div',
                  { className: 'akp-bar', 'aria-hidden': true },
                  h('div', { className: 'akp-bar-fill', style: { width: `${pct}%` } })
                )
              : null
          );
        }

        function CategoryStrip({ summary, t }) {
          if (!summary.categories || summary.categories.length === 0) return null;
          return h(
            'div',
            { className: 'akp-cats' },
            summary.categories.map((category) => {
              const pct = percentOf(category.cleared, category.total);
              const showProgress = summary.hasRecords;
              const complete = showProgress && category.total > 0 && category.cleared === category.total;
              return h(
                'div',
                { key: category.key, className: 'akp-cat' },
                h(
                  'div',
                  { className: 'akp-cat-head' },
                  h('span', { className: 'akp-cat-label' }, categoryLabel(category.key, t)),
                  h(
                    'span',
                    { className: 'akp-cat-value' },
                    showProgress ? `${category.cleared} / ${category.total}` : String(category.total)
                  )
                ),
                h(
                  'div',
                  { className: 'akp-bar', 'aria-hidden': true },
                  h('div', {
                    className: `akp-bar-fill${complete ? ' is-success' : ''}`,
                    style: { width: `${showProgress ? pct : 0}%` },
                  })
                )
              );
            })
          );
        }

        function CurrentBanner({ current, lang, t }) {
          if (!current) return null;
          const isCleared = Boolean(current.cleared && current.attemptStatus === 'cleared');
          const isFailed = current.attemptStatus === 'failed';
          const stars =
            Number.isInteger(current.stars) && current.stars >= 1 && current.stars <= 3 ? current.stars : null;
          const starsText = stars ? ` · ${'★'.repeat(stars)}${'☆'.repeat(3 - stars)}` : '';
          const heading = current.cleared
            ? current.attemptStatus === 'cleared'
              ? t('latestClear')
              : t('latestAttempt')
            : t('currentStage');
          const cardClass = ['akp-card', 'akp-current-card'];
          if (current.cleared) cardClass.push('is-cleared');
          else if (isFailed) cardClass.push('is-failed');
          return h(
            'div',
            { className: cardClass.join(' ') },
            h(
              'div',
              { className: 'akp-current-main' },
              h(
                'div',
                { className: `akp-current-kicker${current.cleared ? ' is-cleared' : isFailed ? ' is-failed' : ''}` },
                heading
              ),
              h(
                'div',
                { className: 'akp-current-stage' },
                h('span', { className: 'akp-stage-code' }, current.code),
                h('span', null, current.name),
                h('span', { className: 'akp-current-mode' }, modeLabel(current.mode, t))
              ),
              h(
                'div',
                { className: 'akp-current-meta' },
                `${t('latestAttempt')} ${formatStamp(current.at, lang)} · ${resultLabel(current.attemptStatus, t)}${
                  current.attempts > 0 ? ` · ${t('attemptCount', { n: current.attempts })}` : ''
                }${starsText}`
              )
            )
          );
        }

        function ChapterDetail({ data, chapter, selectedKey, onSelect, loadingDetail, t, lang }) {
          const isCurrentChapter = chapter.key === data.currentChapterKey;
          const pct = percentOf(chapter.clearedEntries, chapter.entryCount);
          const backToCurrent = chapter.key !== data.currentChapterKey;
          return h(
            'section',
            { className: 'akp-detail', 'aria-label': t('chapters') },
            h(
              'div',
              { className: 'akp-detail-head' },
              h(
                'div',
                null,
                h(
                  'div',
                  { className: 'akp-detail-kicker' },
                  `${chapter.kind === 'mainline' ? t('mainlineTag') : t('eventTag')}${
                    chapter.kind !== 'mainline' && chapter.prefix ? ` · ${chapter.prefix}` : ''
                  }`
                ),
                h('h2', { className: 'akp-detail-title' }, chapter.title),
                h(
                  'div',
                  { className: 'akp-detail-meta' },
                  h('span', null, t('nodesCount', { n: chapter.nodeCount })),
                  h('span', null, t('entriesCount', { n: chapter.entryCount })),
                  chapter.hasRecords
                    ? h('span', { className: 'akp-progress-inline' }, `${chapter.clearedEntries} / ${chapter.entryCount}`)
                    : null
                )
              ),
              backToCurrent
                ? h(
                    'button',
                    { type: 'button', className: 'akp-button akp-button-ghost', onClick: () => onSelect(null) },
                    t('backToCurrent')
                  )
                : null
            ),
            loadingDetail
              ? h('div', { className: 'akp-panel-loading' }, h('span', { className: 'akp-spinner akp-spinner-small' }), t('loadingDetail'))
              : null,
            !loadingDetail && chapter.hasRecords
              ? h(CurrentBanner, { current: chapter.current, lang, t })
              : null,
            !loadingDetail && chapter.hasRecords
              ? h(
                  'div',
                  { className: 'akp-card' },
                  h('div', { className: 'akp-section-head', style: { paddingTop: 0 } },
                    h('h3', { className: 'akp-section-title' }, t('statProgress')),
                    h('span', { className: 'akp-section-count' }, `${pct}%`)
                  ),
                  h(CategoryStrip, { summary: chapter, t })
                )
              : null,
            !loadingDetail && !chapter.hasRecords && chapter.entryCount > 0
              ? h('div', { className: 'akp-card' }, h('div', { className: 'akp-empty' }, t('noCurrentRecord')))
              : null,
            !loadingDetail && (!chapter.sections || chapter.sections.length === 0)
              ? h('div', { className: 'akp-card' }, h('div', { className: 'akp-empty' }, t('emptyChapter')))
              : null,
            !loadingDetail
              ? (chapter.sections || []).map((section) =>
                  h(
                    'div',
                    { key: section.key },
                    h(
                      'div',
                      { className: 'akp-section-head' },
                      h('h3', { className: 'akp-section-title' }, sectionLabel(section.key, chapter.kind, t)),
                      h('span', { className: 'akp-section-count' }, t('nodesCount', { n: section.total }))
                    ),
                    h(
                      'div',
                      { className: 'akp-grid' },
                      section.stages.map((stage) =>
                        h(StageCard, {
                          key: stage.code,
                          stage,
                          chapter,
                          isCurrentChapter,
                          t,
                          lang,
                        })
                      )
                    )
                  )
                )
              : null,
            h(
              'div',
              { className: 'akp-footnote' },
              h('span', null, t('sourcePrefix')),
              h('span', null, data.sources.stageTable),
              h('span', { className: 'akp-sep' }, '·'),
              h('span', null, data.sources.runtime),
              data.sources.manualStatePresent
                ? h('span', { className: 'akp-sep' }, '·')
                : null,
              data.sources.manualStatePresent ? h('span', null, `${t('sourceManual')} ${data.sources.manualState}`) : null
            )
          );
        }

        function StatCard({ label, value, hint, barPct, tone, valueIsText }) {
          return h(
            'div',
            { className: 'akp-stat' },
            h('span', { className: 'akp-stat-label' }, label),
            h(
              'span',
              { className: `akp-stat-value${valueIsText ? ' is-text' : ''}`, title: typeof value === 'string' ? value : undefined },
              value
            ),
            hint ? h('span', { className: 'akp-stat-hint' }, hint) : null,
            typeof barPct === 'number'
              ? h(
                  'div',
                  { className: 'akp-bar', 'aria-hidden': true },
                  h('div', {
                    className: `akp-bar-fill${tone === 'success' ? ' is-success' : ''}`,
                    style: { width: `${barPct}%` },
                  })
                )
              : null
          );
        }

        function ProgressPanel() {
          React.useSyncExternalStore(subscribeLocale, getLocaleSnapshot);
          const localeSnapshot = ctx.locale.getSnapshot();
          const lang = String(localeSnapshot && localeSnapshot.active ? localeSnapshot.active : 'en')
            .toLowerCase()
            .startsWith('zh')
            ? 'zh'
            : 'en';
          const t = translate;
          const [selectedKey, setSelectedKey] = React.useState(null);
          const [nonce, setNonce] = React.useState(0);
          const [data, setData] = React.useState(null);
          const [error, setError] = React.useState(null);
          const [initialLoading, setInitialLoading] = React.useState(true);
          const [launching, setLaunching] = React.useState(false);
          const [launchError, setLaunchError] = React.useState(null);

          React.useEffect(() => {
            let cancelled = false;
            let timer = null;
            const controller = new AbortController();
            const suffix = selectedKey ? `?chapter=${encodeURIComponent(selectedKey)}` : '';
            const url = `${ENDPOINT}${suffix}`;

            async function load() {
              try {
                const response = await fetch(url, {
                  cache: 'no-store',
                  headers: { accept: 'application/json' },
                  signal: controller.signal,
                });
                if (!response.ok) {
                  let message = `HTTP ${response.status}`;
                  try {
                    const body = await response.json();
                    if (body && body.error) message = String(body.error);
                  } catch {
                    // Keep the status text when the body is not JSON.
                  }
                  throw new Error(message);
                }
                const next = await response.json();
                if (!cancelled) {
                  setData(next);
                  setError(null);
                }
              } catch (reason) {
                if (!cancelled && !(reason && reason.name === 'AbortError')) {
                  setError(reason && reason.message ? reason.message : String(reason));
                }
              } finally {
                if (!cancelled) {
                  setInitialLoading(false);
                  timer = setTimeout(load, POLL_MS);
                }
              }
            }

            load();
            return () => {
              cancelled = true;
              if (timer) clearTimeout(timer);
              controller.abort();
            };
          }, [selectedKey, nonce]);

          async function openDesktop() {
            if (launching) return;
            setLaunching(true);
            setLaunchError(null);
            const controller = new AbortController();
            const timeout = setTimeout(() => controller.abort(), 15000);
            try {
              const response = await fetch(`${ENDPOINT}/desktop`, {
                method: 'POST',
                cache: 'no-store',
                headers: {
                  accept: 'application/json',
                  'content-type': 'application/json',
                },
                body: '{}',
                signal: controller.signal,
              });
              let body = null;
              try {
                body = await response.json();
              } catch {
                // The host route should always reply with JSON; a non-JSON
                // response is a failure even when the HTTP status is 200.
              }
              if (!response.ok) {
                // The client can be newer than the in-memory Host plugin (HMR
                // updates browser modules first). A bare 404 means the new
                // launch route has not loaded yet; a 404 from the route itself
                // carries a structured body.error for the missing launcher.
                if (response.status === 404 && !(body && body.error)) {
                  throw new Error(t('desktopUnavailable'));
                }
                throw new Error(body && body.error ? String(body.error) : `HTTP ${response.status}`);
              }
              if (!body || body.ok !== true) throw new Error(t('desktopUnconfirmed'));
            } catch (reason) {
              if (reason && reason.name === 'AbortError') setLaunchError(t('desktopTimeout'));
              else setLaunchError(reason && reason.message ? reason.message : String(reason));
            } finally {
              clearTimeout(timeout);
              setLaunching(false);
            }
          }

          const header = h(
            'header',
            { className: 'akp-header' },
            h(
              'div',
              { className: 'akp-heading' },
              h('div', { className: 'akp-eyebrow' }, t('eyebrow')),
              h('h1', { className: 'akp-title' }, t('title')),
              h('p', { className: 'akp-subtitle' }, t('subtitle'))
            ),
            h(
              'div',
              { className: 'akp-header-actions' },
              h(
                'span',
                { className: `akp-live${error ? ' is-error' : ''}`, title: t('pollNote') },
                h('span', { className: 'akp-live-dot' }),
                t('autoRefresh')
              ),
              data
                ? h('span', { className: 'akp-updated' }, `${t('updatedAt')} ${formatStamp(data.generatedAt, lang)}`)
                : null,
              h(
                'button',
                {
                  type: 'button',
                  className: `akp-button akp-button-desktop${launching ? ' is-busy' : ''}`,
                  onClick: openDesktop,
                  title: t('desktopHint'),
                  'aria-disabled': launching ? 'true' : undefined,
                  'aria-busy': launching ? 'true' : undefined,
                },
                h(DesktopIcon),
                h('span', null, launching ? t('desktopOpening') : t('desktop'))
              ),
              h(
                'button',
                {
                  type: 'button',
                  className: 'akp-button',
                  onClick: () => setNonce((value) => value + 1),
                },
                t('refresh')
              )
            )
          );

          const launchAlert = launchError
            ? h(
                'div',
                { className: 'akp-alert', role: 'alert' },
                h('span', { className: 'akp-alert-message' }, `${t('desktopError')}: ${launchError}`)
              )
            : null;

          const warnings =
            data && data.warnings && data.warnings.length > 0
              ? h(
                  'div',
                  { className: 'akp-alert akp-alert-warn', role: 'status' },
                  h('span', { className: 'akp-alert-message' }, data.warnings.join('；'))
                )
              : null;

          if (!data && error) {
            return h(
              'div',
              { className: 'akp-root', 'data-arknights-progress-root': true },
              h('style', null, CSS),
              header,
              launchAlert,
              h(
                'div',
                { className: 'akp-error-page', role: 'alert' },
                h('div', { className: 'akp-error-title' }, t('loadError')),
                h('div', { className: 'akp-error-detail' }, error),
                h(
                  'button',
                  { type: 'button', className: 'akp-button', onClick: () => setNonce((value) => value + 1) },
                  t('retry')
                )
              )
            );
          }

          if (!data) {
            return h(
              'div',
              { className: 'akp-root', 'data-arknights-progress-root': true },
              h('style', null, CSS),
              header,
              launchAlert,
              h(
                'div',
                { className: 'akp-loading', role: 'status' },
                h('span', { className: 'akp-spinner' }),
                t('loading')
              )
            );
          }

          const overview = data.overview;
          const currentChapter = data.currentChapter || data.chapter;
          const currentPct = currentChapter
            ? percentOf(currentChapter.clearedEntries, currentChapter.entryCount)
            : 0;
          const events = data.chapters.events;
          const mainline = data.chapters.mainline;
          const activeSelectedKey = selectedKey || data.selectedChapterKey;
          const loadingDetail = Boolean(selectedKey && data.selectedChapterKey !== selectedKey);

          return h(
            'div',
            { className: 'akp-root', 'data-arknights-progress-root': true },
            h('style', null, CSS),
            header,
            launchAlert,
            error
              ? h(
                  'div',
                  { className: 'akp-alert', role: 'alert' },
                  h(
                    'span',
                    { className: 'akp-alert-message' },
                    `${t('loadError')}: ${error}`
                  ),
                  h(
                    'button',
                    { type: 'button', className: 'akp-button', onClick: () => setNonce((value) => value + 1) },
                    t('retry')
                  )
                )
              : null,
            warnings,
            h(
              'div',
              { className: 'akp-stats' },
              h(StatCard, {
                label: t('statCurrent'),
                value: currentChapter ? currentChapter.title : '—',
                hint: currentChapter
                  ? `${currentChapter.kind !== 'mainline' && currentChapter.prefix ? `${currentChapter.prefix} · ` : ''}${t('nodesCount', {
                      n: currentChapter.nodeCount,
                    })} / ${t('entriesCount', { n: currentChapter.entryCount })}`
                  : '',
                valueIsText: true,
              }),
              h(StatCard, {
                label: t('statProgress'),
                value: currentChapter ? `${currentChapter.clearedEntries} / ${currentChapter.entryCount}` : '—',
                hint: currentChapter && currentChapter.hasRecords ? `${currentPct}%` : '',
                barPct: currentChapter && currentChapter.hasRecords ? currentPct : undefined,
                tone: currentChapter && currentChapter.clearedEntries >= currentChapter.entryCount ? 'success' : undefined,
              }),
              h(StatCard, {
                label: t('statChapters'),
                value: String(overview.totalChapters),
                hint: t('statChaptersHint', { main: overview.mainlineChapters, activity: overview.activityChapters }),
              }),
              h(StatCard, {
                label: t('statEntries'),
                value: String(overview.totalEntries),
                hint: t('statEntriesHint', { other: overview.otherEntries }),
              })
            ),
            h(
              'div',
              { className: 'akp-layout' },
              h(
                'aside',
                { className: 'akp-aside', 'aria-label': t('chapters') },
                h('div', { className: 'akp-aside-heading' }, t('chapters')),
                h(
                  'div',
                  { className: 'akp-group-head' },
                  h('span', null, t('eventChapters')),
                  h('span', { className: 'akp-group-count' }, t('shownOfTotal', {
                    shown: events.length,
                    total: overview.activityChapters,
                  }))
                ),
                h('div', { className: 'akp-aside-note' }, t('eventsNote')),
                h(
                  'div',
                  { className: 'akp-group' },
                  events.map((summary) =>
                    h(ChapterButton, {
                      key: summary.key,
                      summary,
                      isCurrent: summary.key === data.currentChapterKey,
                      isSelected: summary.key === activeSelectedKey,
                      onSelect: setSelectedKey,
                      t,
                    })
                  )
                ),
                h(
                  'div',
                  { className: 'akp-group-head' },
                  h('span', null, t('mainlineChapters')),
                  h('span', { className: 'akp-group-count' }, String(mainline.length))
                ),
                h(
                  'div',
                  { className: 'akp-group' },
                  mainline.map((summary) =>
                    h(ChapterButton, {
                      key: summary.key,
                      summary,
                      isCurrent: summary.key === data.currentChapterKey,
                      isSelected: summary.key === activeSelectedKey,
                      onSelect: setSelectedKey,
                      t,
                    })
                  )
                )
              ),
              loadingDetail
                ? h(
                    'section',
                    { className: 'akp-detail' },
                    h(
                      'div',
                      { className: 'akp-panel-loading', role: 'status' },
                      h('span', { className: 'akp-spinner akp-spinner-small' }),
                      t('loadingDetail')
                    )
                  )
                : h(ChapterDetail, {
                    data,
                    chapter: data.chapter,
                    selectedKey,
                    onSelect: setSelectedKey,
                    loadingDetail,
                    t,
                    lang,
                  })
            )
          );
        }

        ctx.effect(
          () =>
            ctx.slots.inject('sidebar.panellist', () => {
              const disposePanel = ctx.slots.register(
                { name: 'main', key: PANEL_ID, locale: NS },
                ProgressPanel
              );
              const disposeIcon = ctx.slots.register(
                {
                  name: 'sidebar.panellist',
                  id: PANEL_ID,
                  order: 20,
                  label: () => translate('nav'),
                  locale: NS,
                },
                ProgressIcon
              );
              return () => {
                if (typeof disposePanel === 'function') disposePanel();
                if (typeof disposeIcon === 'function') disposeIcon();
              };
            }),
          'arknights-progress: panel registration'
        );
      },
    };
  },
});
