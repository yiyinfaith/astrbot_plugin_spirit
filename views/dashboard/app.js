/**
 * 精灵对战 · AstrBot v4.30 内嵌管理面板
 * 纯原生 ES Module 单页应用，通过 window.AstrBotPluginView 与插件后端通信。
 */

const ASSET_VERSION = '1.0.0.20261213d';
const bridge = window.AstrBotPluginView || window.AstrBotPluginPage;
const appEl = document.getElementById('app');
const noticesEl = document.getElementById('notices');
const modalRoot = document.getElementById('modal-root');

const ICONS = {
  dashboard: 'M13,3V9H21V3M13,21H21V11H13M3,21H11V15H3M3,13H11V3H3V13Z',
  users: 'M16,13C15.71,13 15.38,13 15.03,13.05C16.19,13.89 17,15 17,16.5V19H23V16.5C23,14.17 18.33,13 16,13M8,13C5.67,13 1,14.17 1,16.5V19H15V16.5C15,14.17 10.33,13 8,13M8,11A3,3 0 0,0 11,8A3,3 0 0,0 8,5A3,3 0 0,0 5,8A3,3 0 0,0 8,11M16,11A3,3 0 0,0 19,8A3,3 0 0,0 16,5A3,3 0 0,0 13,8A3,3 0 0,0 16,11Z',
  spirit: 'M12,2A10,10 0 0,1 22,12A10,10 0 0,1 12,22A10,10 0 0,1 2,12A10,10 0 0,1 12,2M12,4A8,8 0 0,0 4.06,11H8.13A4,4 0 0,1 15.87,11H19.94A8,8 0 0,0 12,4M12,20A8,8 0 0,0 19.94,13H15.87A4,4 0 0,1 8.13,13H4.06A8,8 0 0,0 12,20M12,10A2,2 0 0,0 10,12A2,2 0 0,0 12,14A2,2 0 0,0 14,12A2,2 0 0,0 12,10Z',
  skill: 'M13,10H20L11,23V14H4L13,1V10Z',
  map: 'M15,19L9,16.89V5L15,7.11M20.5,3C20.44,3 20.39,3 20.34,3L15,5.1L9,3L3.36,4.9C3.15,4.97 3,5.15 3,5.38V20.5A0.5,0.5 0 0,0 3.5,21C3.55,21 3.61,21 3.66,21L9,18.9L15,21L20.64,19.1C20.85,19 21,18.85 21,18.62V3.5A0.5,0.5 0 0,0 20.5,3Z',
  shop: 'M18.36,9L18.96,12H5.04L5.64,9H18.36M20,4H4V6H20V4M20,7H4L3,12V14H4V20H14V14H18V20H20V14H21V12L20,7M6,18V14H12V18H6Z',
  rules: 'M12,15.5A3.5,3.5 0 0,1 8.5,12A3.5,3.5 0 0,1 12,8.5A3.5,3.5 0 0,1 15.5,12A3.5,3.5 0 0,1 12,15.5M19.43,12.97C19.47,12.65 19.5,12.33 19.5,12C19.5,11.67 19.47,11.34 19.43,11L21.54,9.37C21.73,9.22 21.78,8.95 21.66,8.73L19.66,5.27C19.54,5.05 19.27,4.96 19.05,5.05L16.56,6.05C16.04,5.66 15.5,5.32 14.87,5.07L14.5,2.42C14.46,2.18 14.25,2 14,2H10C9.75,2 9.54,2.18 9.5,2.42L9.13,5.07C8.5,5.32 7.96,5.66 7.44,6.05L4.95,5.05C4.73,4.96 4.46,5.05 4.34,5.27L2.34,8.73C2.21,8.95 2.27,9.22 2.46,9.37L4.57,11C4.53,11.34 4.5,11.67 4.5,12C4.5,12.33 4.53,12.65 4.57,12.97L2.46,14.63C2.27,14.78 2.21,15.05 2.34,15.27L4.34,18.73C4.46,18.95 4.73,19.03 4.95,18.95L7.44,17.94C7.96,18.34 8.5,18.68 9.13,18.93L9.5,21.58C9.54,21.82 9.75,22 10,22H14C14.25,22 14.46,21.82 14.5,21.58L14.87,18.93C15.5,18.67 16.04,18.34 16.56,17.94L19.05,18.95C19.27,19.03 19.54,18.95 19.66,18.73L21.66,15.27C21.78,15.05 21.73,14.78 21.54,14.63L19.43,12.97Z',
  trophy: 'M18,2C17.1,2 16,3 16,4H8C8,3 6.9,2 6,2H2V11C2,12 3,13 4,13H6.2C6.6,15 7.9,16.7 11,17V19.08C8,19.54 8,22 8,22H16C16,22 16,19.54 13,19.08V17C16.1,16.7 17.4,15 17.8,13H20C21,13 22,12 22,11V2H18M6,11H4V4H6V11M20,11H18V4H20V11Z',
  broadcast: 'M12,8H4A2,2 0 0,0 2,10V14A2,2 0 0,0 4,16H5V20A1,1 0 0,0 6,21H8A1,1 0 0,0 9,20V16H12L17,20V4L12,8M21.5,12C21.5,13.71 20.54,15.26 19,16V8C20.53,8.75 21.5,10.3 21.5,12Z',
  refresh: 'M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z',
  plus: 'M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z',
  back: 'M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z',
  close: 'M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z',
  chevron: 'M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z',
};

const NAV = [
  { group: '核心管理' },
  { id: 'overview', label: '总览', icon: 'dashboard' },
  { id: 'players', label: '玩家管理', icon: 'users' },
  { group: '数据配置' },
  { id: 'monsters', label: '精灵图鉴', icon: 'spirit' },
  { id: 'skills', label: '技能库', icon: 'skill' },
  { id: 'world', label: '区域与首领', icon: 'map' },
  { id: 'items', label: '商店与道具', icon: 'shop' },
  { id: 'rules', label: '世界设定', icon: 'rules' },
  { group: '排行与运维' },
  { id: 'rankings', label: '排行榜', icon: 'trophy' },
  { id: 'ops', label: '全服与运维', icon: 'broadcast' },
];

const ITEM_TYPE_LABELS = {
  capture: '精灵球',
  heal: '治疗药水',
  revive: '复活道具',
  evolution: '进化石',
  equipment: '携带装备',
  stamina: '体力补给',
  exp: '经验糖果',
  buff: '增益道具',
  tool: '功能道具',
  gift: '礼包',
  material: '材料',
  special: '特殊药剂',
  subscription: '订阅卡',
  cure_status: '异常解除',
  full_restore: '全恢复',
};

const SKILL_CATEGORY_LABELS = {
  physical: '物理',
  special: '特殊',
  status: '变化',
};

const STAT_LABELS = {
  hp: '生命',
  attack: '攻击',
  defense: '防御',
  sp_attack: '特攻',
  sp_defense: '特防',
  speed: '速度',
};

const state = {
  meta: null,
  tab: 'overview',
  subview: null, // { type: 'assets', userId, tab: 'monsters'|'items'|'bosses' }
  playersQuery: { page: 1, page_size: 15, search: '', sort_by: 'level', state: '' },
  monstersFilter: { search: '', type_filter: '' },
  skillsFilter: { search: '', type_filter: '' },
  worldTab: 'regions',
  worldSearch: '',
  itemsFilter: { search: '', type_filter: '', shop_only: '' },
  rulesTab: 'natures',
  rulesSearch: '',
  rankKind: 'wins',
  data: {},
  fatal: null,
};

function esc(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function icon(name) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[name] || ''}"/></svg>`;
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

function stars(n) {
  const c = Math.max(1, Math.min(5, Number(n || 1)));
  return '★'.repeat(c);
}

function typeLabel(tid) {
  const found = (state.meta?.types || []).find(t => t.id === tid);
  return found ? `${found.icon || ''} ${found.name}` : tid;
}

function stateBadge(st) {
  if (st === 'exploring') return '<span class="badge warn">探索中</span>';
  if (st === 'battling') return '<span class="badge bad">战斗中</span>';
  return '<span class="badge off">空闲</span>';
}

function cleanParams(params = {}) {
  const out = {};
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') out[k] = String(v);
  }
  return out;
}

const get = (endpoint, params = {}) => bridge.apiGet(endpoint, cleanParams(params));
const post = (endpoint, body = {}) => bridge.apiPost(endpoint, body);

function notify(message, type = 'success') {
  const el = document.createElement('div');
  el.className = `notice ${type}`;
  el.textContent = message;
  noticesEl.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

/* ==================== 自绘下拉菜单（保留原生 select） ==================== */
let openSelectMenu = null;
function closeSelectMenu() {
  if (!openSelectMenu) return;
  openSelectMenu.menu.remove();
  openSelectMenu.trigger.classList.remove('open');
  openSelectMenu = null;
}

function enhanceSelects(root = document) {
  root.querySelectorAll('select:not(.native)').forEach(sel => {
    const wrap = document.createElement('div');
    wrap.className = 'select';
    sel.parentNode.insertBefore(wrap, sel);
    sel.classList.add('native');
    wrap.appendChild(sel);

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'select-trigger';
    const valSpan = document.createElement('span');
    valSpan.className = 'select-value';
    trigger.appendChild(valSpan);
    trigger.insertAdjacentHTML('beforeend', icon('chevron'));
    wrap.appendChild(trigger);

    const syncLabel = () => {
      const opt = sel.options[sel.selectedIndex];
      valSpan.textContent = opt ? opt.textContent : '';
    };
    syncLabel();
    sel.addEventListener('change', syncLabel);

    trigger.addEventListener('click', e => {
      e.stopPropagation();
      if (openSelectMenu && openSelectMenu.trigger === trigger) {
        closeSelectMenu();
        return;
      }
      closeSelectMenu();
      const menu = document.createElement('div');
      menu.className = 'select-menu';
      Array.from(sel.options).forEach((opt, idx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `select-option${idx === sel.selectedIndex ? ' selected' : ''}`;
        btn.textContent = opt.textContent;
        btn.addEventListener('click', () => {
          sel.selectedIndex = idx;
          syncLabel();
          sel.dispatchEvent(new Event('change', { bubbles: true }));
          closeSelectMenu();
        });
        menu.appendChild(btn);
      });
      document.body.appendChild(menu);
      const rect = trigger.getBoundingClientRect();
      menu.style.minWidth = `${rect.width}px`;
      menu.style.left = `${Math.min(rect.left, window.innerWidth - menu.offsetWidth - 8)}px`;
      const spaceBelow = window.innerHeight - rect.bottom - 12;
      if (spaceBelow < Math.min(260, menu.offsetHeight) && rect.top > spaceBelow) {
        menu.style.top = `${Math.max(8, rect.top - menu.offsetHeight - 4)}px`;
      } else {
        menu.style.top = `${rect.bottom + 4}px`;
      }
      trigger.classList.add('open');
      openSelectMenu = { menu, trigger };
    });
  });
}

document.addEventListener('click', closeSelectMenu);
window.addEventListener('resize', closeSelectMenu);
window.addEventListener('scroll', e => {
  if (openSelectMenu && e.target !== openSelectMenu.menu && !openSelectMenu.menu.contains(e.target)) {
    closeSelectMenu();
  }
}, true);

/* ==================== 弹窗与二次确认 ==================== */
function closeModal() {
  closeSelectMenu();
  modalRoot.innerHTML = '';
}

function openDialog({ title, subtitle = '', bodyHtml, submitLabel = '保存', wide = false, onSubmit }) {
  closeSelectMenu();
  modalRoot.innerHTML = `
    <div class="modal-backdrop" id="modal-backdrop">
      <div class="modal${wide ? ' wide' : ''}" role="dialog" aria-modal="true">
        <div class="modal-head">
          <div>
            <h3>${esc(title)}</h3>
            ${subtitle ? `<p>${esc(subtitle)}</p>` : ''}
          </div>
          <button type="button" class="modal-close" data-close-modal aria-label="关闭">${icon('close')}</button>
        </div>
        <form id="modal-form">
          ${bodyHtml}
          <div class="inline-error" id="modal-error"></div>
          <div class="modal-actions">
            <button type="button" class="btn text" data-close-modal>取消</button>
            ${onSubmit ? `<button type="submit" class="btn primary">${esc(submitLabel)}</button>` : ''}
          </div>
        </form>
      </div>
    </div>`;

  const backdrop = document.getElementById('modal-backdrop');
  backdrop.addEventListener('click', e => {
    if (e.target === backdrop || e.target.closest('[data-close-modal]')) closeModal();
  });
  enhanceSelects(backdrop);

  const form = document.getElementById('modal-form');
  if (onSubmit) {
    form.addEventListener('submit', async e => {
      e.preventDefault();
      const errEl = document.getElementById('modal-error');
      errEl.textContent = '';
      const submitBtn = form.querySelector('button[type="submit"]');
      submitBtn.disabled = true;
      try {
        await onSubmit(new FormData(form), form);
        closeModal();
      } catch (err) {
        errEl.textContent = err?.message || String(err);
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }
}

function confirmAction({ title, message, confirmLabel = '确认执行', onConfirm }) {
  openDialog({
    title,
    bodyHtml: `<div class="modal-warning">${esc(message)}</div>`,
    submitLabel: confirmLabel,
    onSubmit: async () => {
      await onConfirm();
    },
  });
}

document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (openSelectMenu) closeSelectMenu();
    else if (modalRoot.innerHTML) closeModal();
  }
});

/* ==================== 数据加载 ==================== */
async function reloadMeta() {
  state.meta = await get('meta');
}

async function loadCurrentView() {
  if (state.subview?.type === 'assets') {
    state.data.assets = await get('players/assets', { user_id: state.subview.userId });
    return;
  }
  switch (state.tab) {
    case 'overview':
      state.data.overview = await get('overview');
      break;
    case 'players': {
      let res = await get('players', state.playersQuery);
      const maxPage = Math.max(1, Math.ceil((res.total || 0) / (res.page_size || 15)));
      if (state.playersQuery.page > maxPage) {
        state.playersQuery.page = maxPage;
        res = await get('players', state.playersQuery);
      }
      state.data.players = res;
      break;
    }
    case 'monsters':
      state.data.monsters = await get('config/list', { kind: 'monsters', ...state.monstersFilter });
      break;
    case 'skills':
      state.data.skills = await get('config/list', { kind: 'skills', ...state.skillsFilter });
      break;
    case 'world':
      state.data.world = await get('config/list', { kind: state.worldTab, search: state.worldSearch });
      break;
    case 'items':
      state.data.items = await get('config/list', { kind: 'items', ...state.itemsFilter });
      break;
    case 'rules':
      state.data.rules = await get('config/list', { kind: state.rulesTab, search: state.rulesSearch });
      break;
    case 'rankings':
      state.data.rankings = await get('rankings', { kind: state.rankKind, limit: 30 });
      break;
    case 'ops':
      state.data.overview = await get('overview');
      break;
  }
}

async function refresh(withMeta = false) {
  try {
    if (withMeta) await reloadMeta();
    await loadCurrentView();
    render();
  } catch (err) {
    notify(err?.message || '加载数据失败', 'error');
  }
}

/* ==================== 侧边栏与视图渲染 ==================== */
function renderSidebar() {
  const navHtml = NAV.map(item => {
    if (item.group) return `<div class="nav-label">${esc(item.group)}</div>`;
    const active = !state.subview && state.tab === item.id;
    return `<button type="button" class="tab${active ? ' active' : ''}" data-nav="${item.id}">${icon(item.icon)}<span>${esc(item.label)}</span></button>`;
  }).join('');

  return `
    <aside class="sidebar">
      <div class="brand">
        <img src="./logo.png?v=${ASSET_VERSION}" alt="精灵对战" />
        <div>
          <strong>精灵对战</strong>
          <span>管理控制台</span>
        </div>
      </div>
      <nav class="nav">${navHtml}</nav>
      <div class="sidebar-foot">v${esc(state.meta?.version || '1.0.0')}</div>
    </aside>`;
}

function renderOverview() {
  const d = state.data.overview || {};
  const m = d.metrics || {};
  const c = d.config_counts || {};
  const activeSessions = d.active_sessions || [];
  const topWins = d.top_wins || [];
  const topLevel = d.top_level || [];

  const sessionRows = activeSessions.map(s => `
    <tr>
      <td><strong>${esc(s.name)}</strong><span class="cell-sub code">${esc(s.user_id)}</span></td>
      <td class="num">Lv.${s.level}</td>
      <td>${stateBadge(s.game_state)}</td>
      <td>${esc(s.game_state_data?.region_name || (s.game_state === 'battling' ? '野外战斗' : '—'))}</td>
      <td class="nowrap">${esc(s.updated_at || '')}</td>
      <td>
        <div class="row-actions">
          <button type="button" class="danger-text" data-action="player-reset-state" data-id="${esc(s.user_id)}" data-name="${esc(s.name)}">重置状态</button>
        </div>
      </td>
    </tr>`).join('') || '<tr><td colspan="6" class="empty">当前没有进行中的探索或战斗会话</td></tr>';

  const makeRankRows = (list, field, unit) => list.map((p, idx) => `
    <div class="row">
      <div>
        <h4>${idx + 1}. ${esc(p.name)}</h4>
        <p>Lv.${p.level} · 精灵 ${p.monster_count || 0} 只 · ${p.wins}胜/${p.losses}负</p>
      </div>
      <span class="badge">${fmtNum(p[field])} ${unit}</span>
    </div>`).join('') || '<div class="empty">暂无排行数据</div>';

  return `
    <div class="page-head">
      <div>
        <h2>精灵对战总览</h2>
        <p>实时掌握玩家活跃、精灵资产、经济数据与活跃探索战斗状态。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>

    <div class="stack">
      <div class="grid metrics">
        <div class="metric">
          <span>注册玩家</span>
          <strong>${fmtNum(m.player_count)}</strong>
          <small>探索中 ${fmtNum(m.exploring_count)} · 战斗中 ${fmtNum(m.battling_count)}</small>
        </div>
        <div class="metric">
          <span>精灵实例总数</span>
          <strong>${fmtNum(m.monster_count)}</strong>
          <small>图鉴模板 ${fmtNum(c.monsters)} 种</small>
        </div>
        <div class="metric">
          <span>累计战斗场次</span>
          <strong>${fmtNum(m.battle_count)}</strong>
          <small>${fmtNum(m.total_wins)} 胜 / ${fmtNum(m.total_losses)} 负</small>
        </div>
        <div class="metric">
          <span>流通金币总量</span>
          <strong>${fmtNum(m.total_coins)}</strong>
          <small>钻石总量 ${fmtNum(m.total_diamonds)}</small>
        </div>
      </div>

      <div class="grid metrics">
        <div class="metric">
          <span>技能库</span>
          <strong>${fmtNum(c.skills)}</strong>
          <small>属性 ${fmtNum(c.types)} 种</small>
        </div>
        <div class="metric">
          <span>探索区域 / 首领</span>
          <strong>${fmtNum(c.regions)} / ${fmtNum(c.bosses)}</strong>
          <small>天气 ${fmtNum(c.weathers)} 种</small>
        </div>
        <div class="metric">
          <span>道具与商店</span>
          <strong>${fmtNum(c.items)}</strong>
          <small>商店在售 ${fmtNum(c.shop_items)} 件</small>
        </div>
        <div class="metric">
          <span>性格与队伍上限</span>
          <strong>${fmtNum(c.natures)}</strong>
          <small>队伍上限 ${state.meta?.settings?.max_team_size || 3} 只 · 全局前缀「${esc(state.meta?.settings?.command_prefix || '/')}」</small>
        </div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div>
            <h3>活跃探索与战斗监控</h3>
            <p>若玩家遇到探索或战斗卡死，可在此一键重置为空闲状态。</p>
          </div>
          ${activeSessions.length ? '<button type="button" class="btn tonal-danger" data-action="ops-clear-states">清空全部活跃状态</button>' : ''}
        </div>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>玩家</th><th class="num">等级</th><th>当前状态</th><th>位置/场景</th><th>更新时间</th><th>操作</th></tr></thead>
            <tbody>${sessionRows}</tbody>
          </table>
        </div>
      </div>

      <div class="grid two">
        <div class="panel list-card">
          <h3>胜场榜 Top 5</h3>
          ${makeRankRows(topWins, 'wins', '胜')}
        </div>
        <div class="panel list-card">
          <h3>等级榜 Top 5</h3>
          ${makeRankRows(topLevel, 'level', '级')}
        </div>
      </div>
    </div>`;
}

function renderPlayers() {
  const d = state.data.players || { items: [], total: 0, page: 1, page_size: 15 };
  const q = state.playersQuery;
  const maxPage = Math.max(1, Math.ceil((d.total || 0) / (d.page_size || 15)));

  const rows = (d.items || []).map(p => `
    <tr>
      <td><strong>${esc(p.name)}</strong><span class="cell-sub code">${esc(p.user_id)}</span></td>
      <td class="num">Lv.${p.level}<span class="cell-sub">EXP ${fmtNum(p.exp)}</span></td>
      <td class="num">${fmtNum(p.coins)}<span class="cell-sub">💎 ${fmtNum(p.diamonds)}</span></td>
      <td class="num">${p.stamina}/${p.max_stamina}</td>
      <td class="num">${p.monster_count} 只<span class="cell-sub">队伍 ${p.team_count} · 道具 ${p.item_count}</span></td>
      <td class="num">${p.wins}胜/${p.losses}负</td>
      <td>${stateBadge(p.game_state)}</td>
      <td>
        <div class="row-actions">
          <button type="button" data-action="player-assets" data-id="${esc(p.user_id)}">精灵/背包</button>
          <button type="button" data-action="player-adjust" data-id="${esc(p.user_id)}" data-name="${esc(p.name)}">调资源</button>
          <button type="button" data-action="player-edit" data-id="${esc(p.user_id)}">编辑</button>
          ${p.game_state ? `<button type="button" data-action="player-reset-state" data-id="${esc(p.user_id)}" data-name="${esc(p.name)}">脱困</button>` : ''}
          <button type="button" class="danger-text" data-action="player-delete" data-id="${esc(p.user_id)}" data-name="${esc(p.name)}">删除</button>
        </div>
      </td>
    </tr>`).join('') || '<tr><td colspan="8" class="empty">未找到匹配的玩家</td></tr>';

  return `
    <div class="page-head">
      <div>
        <h2>玩家管理</h2>
        <p>共 ${fmtNum(d.total)} 位注册玩家，支持编辑数值、调资源及进入二级页管理精灵与背包。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn primary" data-action="player-create">${icon('plus')}新建玩家</button>
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>

    <div class="panel">
      <div class="toolbar">
        <input class="grow" type="search" id="players-search" placeholder="搜索昵称或用户 ID…" value="${esc(q.search)}" />
        <select id="players-state">
          <option value=""${q.state === '' ? ' selected' : ''}>全部状态</option>
          <option value="active"${q.state === 'active' ? ' selected' : ''}>仅活跃中</option>
          <option value="exploring"${q.state === 'exploring' ? ' selected' : ''}>探索中</option>
          <option value="battling"${q.state === 'battling' ? ' selected' : ''}>战斗中</option>
          <option value="idle"${q.state === 'idle' ? ' selected' : ''}>空闲</option>
        </select>
        <select id="players-sort">
          <option value="level"${q.sort_by === 'level' ? ' selected' : ''}>按等级排序</option>
          <option value="wins"${q.sort_by === 'wins' ? ' selected' : ''}>按胜场排序</option>
          <option value="coins"${q.sort_by === 'coins' ? ' selected' : ''}>按金币排序</option>
          <option value="diamonds"${q.sort_by === 'diamonds' ? ' selected' : ''}>按钻石排序</option>
          <option value="monsters"${q.sort_by === 'monsters' ? ' selected' : ''}>按精灵数排序</option>
          <option value="created"${q.sort_by === 'created' ? ' selected' : ''}>按注册时间</option>
        </select>
        <button type="button" class="btn tonal" data-action="players-search-btn">搜索</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>玩家</th><th class="num">等级/经验</th><th class="num">金币/钻石</th><th class="num">体力</th><th class="num">资产</th><th class="num">战绩</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      <div class="pagination">
        <span>第 ${d.page} / ${maxPage} 页（共 ${fmtNum(d.total)} 条）</span>
        <button type="button" class="btn text" data-action="players-page" data-page="${d.page - 1}" ${d.page <= 1 ? 'disabled' : ''}>上一页</button>
        <button type="button" class="btn text" data-action="players-page" data-page="${d.page + 1}" ${d.page >= maxPage ? 'disabled' : ''}>下一页</button>
      </div>
    </div>`;
}

function renderPlayerAssets() {
  const d = state.data.assets || {};
  const p = d.player || {};
  const monsters = d.monsters || [];
  const items = d.items || [];
  const bosses = d.boss_records || [];
  const activeTab = state.subview?.tab || 'monsters';

  let body = '';
  if (activeTab === 'monsters') {
    const rows = monsters.map(m => `
      <tr>
        <td>
          <strong>${esc(m.nickname || m.name)}</strong>
          ${m.nickname ? `<span class="cell-sub">原名：${esc(m.name)}</span>` : ''}
        </td>
        <td class="num">Lv.${m.level}</td>
        <td><span class="tag-list">${(m.types || []).map(t => `<span class="badge">${esc(typeLabel(t))}</span>`).join('')}</span></td>
        <td>${esc(m.nature_name)}</td>
        <td class="num">${m.current_hp}/${m.max_hp}${m.status ? ` <span class="badge warn">${esc(m.status)}</span>` : ''}</td>
        <td>${m.is_in_team ? `<span class="badge good">出战 #${m.team_position + 1}</span>` : '<span class="badge off">待命</span>'}</td>
        <td><span class="small muted">${esc((m.skills || []).join(' / ') || '无')}</span></td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="monster-inst-edit" data-id="${esc(m.instance_id)}">编辑</button>
            <button type="button" class="danger-text" data-action="monster-inst-delete" data-id="${esc(m.instance_id)}" data-name="${esc(m.nickname || m.name)}">移除</button>
          </div>
        </td>
      </tr>`).join('') || '<tr><td colspan="8" class="empty">该玩家暂无精灵</td></tr>';
    body = `
      <div class="toolbar">
        <span class="muted">持有 ${monsters.length} / ${d.max_monster_capacity || 100} 只（队伍上限 ${d.max_team_size || 3} 只）</span>
        <div style="margin-left:auto;display:flex;gap:8px;">
          <button type="button" class="btn tonal" data-action="player-heal-all">一键治疗全部</button>
          <button type="button" class="btn primary" data-action="monster-inst-give">${icon('plus')}发放精灵</button>
        </div>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>精灵</th><th class="num">等级</th><th>属性</th><th>性格</th><th class="num">血量/状态</th><th>位置</th><th>技能</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  } else if (activeTab === 'items') {
    const rows = items.map(it => `
      <tr>
        <td><strong>${esc(it.name)}</strong><span class="cell-sub code">${esc(it.item_id)}</span></td>
        <td><span class="badge">${esc(ITEM_TYPE_LABELS[it.type] || it.type)}</span></td>
        <td>${stars(it.rarity)}</td>
        <td class="num">${fmtNum(it.amount)}</td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="player-item-edit" data-id="${esc(it.item_id)}" data-name="${esc(it.name)}" data-amount="${it.amount}">改数量</button>
            <button type="button" class="danger-text" data-action="player-item-clear" data-id="${esc(it.item_id)}" data-name="${esc(it.name)}">清空</button>
          </div>
        </td>
      </tr>`).join('') || '<tr><td colspan="5" class="empty">该玩家道具背包为空</td></tr>';
    body = `
      <div class="toolbar">
        <span class="muted">共持有 ${items.length} 种道具</span>
        <div style="margin-left:auto;">
          <button type="button" class="btn primary" data-action="player-item-give">${icon('plus')}发放道具</button>
        </div>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>道具</th><th>类型</th><th>稀有度</th><th class="num">数量</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  } else {
    const rows = bosses.map(b => `
      <tr>
        <td><strong>${esc(b.boss_id)}</strong></td>
        <td>${b.first_clear ? '<span class="badge good">已首通</span>' : '<span class="badge off">未首通</span>'}</td>
        <td class="num">${fmtNum(b.clear_count)} 次</td>
        <td class="nowrap">${esc(b.last_clear_time || '—')}</td>
        <td>
          <div class="row-actions">
            <button type="button" class="danger-text" data-action="boss-record-delete" data-boss="${esc(b.boss_id)}">清除记录</button>
          </div>
        </td>
      </tr>`).join('') || '<tr><td colspan="5" class="empty">暂无首领通关记录</td></tr>';
    body = `
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>首领</th><th>首通状态</th><th class="num">通关次数</th><th>最近通关</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>`;
  }

  return `
    <button type="button" class="back" data-action="back-players">${icon('back')}返回玩家列表</button>
    <div class="page-head">
      <div>
        <h2>${esc(p.name || p.user_id)} 的精灵与背包</h2>
        <p>ID: ${esc(p.user_id)} · Lv.${p.level || 1} · 💰 ${fmtNum(p.coins)} · 💎 ${fmtNum(p.diamonds)} · ⚡ ${p.stamina || 0}/${p.max_stamina || 100}</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn tonal" data-action="player-adjust" data-id="${esc(p.user_id)}" data-name="${esc(p.name)}">调资源</button>
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="subtabs">
        <button type="button" class="subtab${activeTab === 'monsters' ? ' active' : ''}" data-assets-tab="monsters">精灵背包 (${monsters.length})</button>
        <button type="button" class="subtab${activeTab === 'items' ? ' active' : ''}" data-assets-tab="items">道具背包 (${items.length})</button>
        <button type="button" class="subtab${activeTab === 'bosses' ? ' active' : ''}" data-assets-tab="bosses">首领通关 (${bosses.length})</button>
      </div>
      ${body}
    </div>`;
}

function renderMonstersConfig() {
  const d = state.data.monsters || { items: [], total: 0 };
  const f = state.monstersFilter;
  const types = state.meta?.types || [];

  const rows = (d.items || []).map(m => {
    const s = m.base_stats || {};
    const evo = m.evolution?.to ? `→ ${m.evolution.to} (Lv.${m.evolution.level})` : '—';
    return `
      <tr>
        <td><strong>${esc(m.name)}</strong><span class="cell-sub code">${esc(m.id)}</span></td>
        <td><span class="tag-list">${(m.types || []).map(t => `<span class="badge">${esc(typeLabel(t))}</span>`).join('')}</span></td>
        <td>${stars(m.rarity)}</td>
        <td class="small">HP ${s.hp || 0} / 攻 ${s.attack || 0} / 防 ${s.defense || 0} / 特攻 ${s.sp_attack || 0} / 特防 ${s.sp_defense || 0} / 速 ${s.speed || 0}</td>
        <td class="small">${esc(evo)}</td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="cfg-edit" data-kind="monsters" data-id="${esc(m.id)}">编辑</button>
            <button type="button" class="danger-text" data-action="cfg-delete" data-kind="monsters" data-id="${esc(m.id)}" data-name="${esc(m.name)}">删除</button>
          </div>
        </td>
      </tr>`;
  }).join('') || '<tr><td colspan="6" class="empty">暂无符合条件的精灵模板</td></tr>';

  return `
    <div class="page-head">
      <div>
        <h2>精灵图鉴模板</h2>
        <p>共 ${fmtNum(d.total)} 种精灵，修改保存后立即热生效，无需重启机器人。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn primary" data-action="cfg-add" data-kind="monsters">${icon('plus')}新增精灵</button>
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <input class="grow" type="search" id="monsters-search" placeholder="搜索精灵名称、ID 或描述…" value="${esc(f.search)}" />
        <select id="monsters-type">
          <option value=""${!f.type_filter ? ' selected' : ''}>全部属性</option>
          ${types.map(t => `<option value="${esc(t.id)}"${f.type_filter === t.id ? ' selected' : ''}>${esc(t.icon || '')} ${esc(t.name)}</option>`).join('')}
        </select>
        <button type="button" class="btn tonal" data-action="monsters-filter-btn">筛选</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>精灵</th><th>属性</th><th>稀有度</th><th>基础六维</th><th>进化路线</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
}

function renderSkillsConfig() {
  const d = state.data.skills || { items: [], total: 0 };
  const f = state.skillsFilter;
  const types = state.meta?.types || [];

  const rows = (d.items || []).map(sk => `
    <tr>
      <td><strong>${esc(sk.name)}</strong><span class="cell-sub code">${esc(sk.id)}</span></td>
      <td><span class="badge">${esc(typeLabel(sk.type))}</span></td>
      <td>${esc(SKILL_CATEGORY_LABELS[sk.category] || sk.category)}</td>
      <td class="num">${sk.power || 0}</td>
      <td class="num">${sk.accuracy || 100}%</td>
      <td class="small muted">${esc(sk.description || '')}</td>
      <td>
        <div class="row-actions">
          <button type="button" data-action="cfg-edit" data-kind="skills" data-id="${esc(sk.id)}">编辑</button>
          <button type="button" class="danger-text" data-action="cfg-delete" data-kind="skills" data-id="${esc(sk.id)}" data-name="${esc(sk.name)}">删除</button>
        </div>
      </td>
    </tr>`).join('') || '<tr><td colspan="7" class="empty">暂无符合条件的技能</td></tr>';

  return `
    <div class="page-head">
      <div>
        <h2>技能库</h2>
        <p>共 ${fmtNum(d.total)} 个技能，支持物理/特殊/变化分类与附加状态效果配置。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn primary" data-action="cfg-add" data-kind="skills">${icon('plus')}新增技能</button>
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <input class="grow" type="search" id="skills-search" placeholder="搜索技能名称或描述…" value="${esc(f.search)}" />
        <select id="skills-type">
          <option value=""${!f.type_filter ? ' selected' : ''}>全部属性</option>
          <option value="normal"${f.type_filter === 'normal' ? ' selected' : ''}>普通</option>
          ${types.map(t => `<option value="${esc(t.id)}"${f.type_filter === t.id ? ' selected' : ''}>${esc(t.icon || '')} ${esc(t.name)}</option>`).join('')}
        </select>
        <button type="button" class="btn tonal" data-action="skills-filter-btn">筛选</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>技能</th><th>属性</th><th>分类</th><th class="num">威力</th><th class="num">命中</th><th>描述</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
}

function renderWorldConfig() {
  const d = state.data.world || { items: [], total: 0 };
  const isRegions = state.worldTab === 'regions';

  let tableHtml = '';
  if (isRegions) {
    const rows = (d.items || []).map(r => {
      const lv = r.level_range || [1, 10];
      const u = r.unlock_requires;
      const unlockText = !u ? '无条件' : (u.type === 'level' ? `等级 ≥ ${u.value}` : `首通 ${u.id}`);
      return `
        <tr>
          <td><strong>${esc(r.name)}</strong><span class="cell-sub code">${esc(r.id)}</span></td>
          <td class="nowrap">Lv.${lv[0]} ~ ${lv[1]}</td>
          <td class="num">⚡ ${r.stamina_cost ?? 10}</td>
          <td>${esc(r.map_size || 'medium')}</td>
          <td>${esc(unlockText)}</td>
          <td>${r.boss ? `<span class="badge warn">${esc(r.boss)}</span>` : '<span class="muted">无</span>'}</td>
          <td class="num">${(r.wild_monsters || []).length} 种</td>
          <td>
            <div class="row-actions">
              <button type="button" data-action="cfg-edit" data-kind="regions" data-id="${esc(r.id)}">编辑</button>
              <button type="button" class="danger-text" data-action="cfg-delete" data-kind="regions" data-id="${esc(r.id)}" data-name="${esc(r.name)}">删除</button>
            </div>
          </td>
        </tr>`;
    }).join('') || '<tr><td colspan="8" class="empty">暂无区域配置</td></tr>';
    tableHtml = `
      <table class="table">
        <thead><tr><th>区域</th><th>等级范围</th><th class="num">体力</th><th>尺寸</th><th>解锁条件</th><th>首领</th><th class="num">野生池</th><th>操作</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  } else {
    const rows = (d.items || []).map(b => {
      const rw = b.rewards || {};
      return `
        <tr>
          <td><strong>${esc(b.name)}</strong><span class="cell-sub code">${esc(b.id)}</span></td>
          <td><span class="tag-list">${(b.types || []).map(t => `<span class="badge">${esc(typeLabel(t))}</span>`).join('')}</span></td>
          <td class="num">Lv.${b.level || 20}</td>
          <td>${b._region_name ? `<span class="badge">${esc(b._region_name)}</span>` : '<span class="muted">未关联</span>'}</td>
          <td class="small">EXP ${rw.exp || 0} / 💰 ${rw.coins || 0} / 💎 ${rw.diamonds || 0}</td>
          <td>
            <div class="row-actions">
              <button type="button" data-action="cfg-edit" data-kind="bosses" data-id="${esc(b.id)}">编辑</button>
              <button type="button" class="danger-text" data-action="cfg-delete" data-kind="bosses" data-id="${esc(b.id)}" data-name="${esc(b.name)}">删除</button>
            </div>
          </td>
        </tr>`;
    }).join('') || '<tr><td colspan="6" class="empty">暂无首领配置</td></tr>';
    tableHtml = `
      <table class="table">
        <thead><tr><th>首领</th><th>属性</th><th class="num">等级</th><th>所属区域</th><th>通关奖励</th><th>操作</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  }

  return `
    <div class="page-head">
      <div>
        <h2>区域与首领</h2>
        <p>管理探索地图区域、野生精灵分布、解锁条件与区域守关首领。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn primary" data-action="cfg-add" data-kind="${state.worldTab}">${icon('plus')}${isRegions ? '新增区域' : '新增首领'}</button>
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="subtabs">
        <button type="button" class="subtab${isRegions ? ' active' : ''}" data-world-tab="regions">探索区域</button>
        <button type="button" class="subtab${!isRegions ? ' active' : ''}" data-world-tab="bosses">区域首领 (BOSS)</button>
      </div>
      <div class="toolbar">
        <input class="grow" type="search" id="world-search" placeholder="搜索名称或描述…" value="${esc(state.worldSearch)}" />
        <button type="button" class="btn tonal" data-action="world-search-btn">搜索</button>
      </div>
      <div class="table-wrap">${tableHtml}</div>
    </div>`;
}

function renderItemsConfig() {
  const d = state.data.items || { items: [], total: 0 };
  const f = state.itemsFilter;

  const rows = (d.items || []).map(it => {
    const curIcon = it.currency === 'diamonds' ? '💎' : '💰';
    return `
      <tr>
        <td><strong>${esc(it.name)}</strong><span class="cell-sub code">${esc(it.id)}</span></td>
        <td><span class="badge">${esc(ITEM_TYPE_LABELS[it.type] || it.type)}</span></td>
        <td>${stars(it.rarity)}</td>
        <td class="num">${curIcon} ${fmtNum(it.price)}</td>
        <td>${it.shop_available ? '<span class="badge good">商店在售</span>' : '<span class="badge off">未上架</span>'}</td>
        <td class="num">${it.sellable ? `💰 ${fmtNum(it.sell_price)}` : '<span class="muted">不可卖</span>'}</td>
        <td class="small muted">${esc(it.description || '')}</td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="cfg-edit" data-kind="items" data-id="${esc(it.id)}">编辑</button>
            <button type="button" class="danger-text" data-action="cfg-delete" data-kind="items" data-id="${esc(it.id)}" data-name="${esc(it.name)}">删除</button>
          </div>
        </td>
      </tr>`;
  }).join('') || '<tr><td colspan="8" class="empty">暂无符合条件的道具</td></tr>';

  return `
    <div class="page-head">
      <div>
        <h2>商店与道具</h2>
        <p>共 ${fmtNum(d.total)} 件物品，可在此控制商品上架、定价、货币类型与使用效果。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn primary" data-action="cfg-add" data-kind="items">${icon('plus')}新增道具</button>
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <input class="grow" type="search" id="items-search" placeholder="搜索物品名称、ID 或描述…" value="${esc(f.search)}" />
        <select id="items-type">
          <option value=""${!f.type_filter ? ' selected' : ''}>全部类型</option>
          ${Object.entries(ITEM_TYPE_LABELS).map(([k, v]) => `<option value="${k}"${f.type_filter === k ? ' selected' : ''}>${v}</option>`).join('')}
        </select>
        <select id="items-shop">
          <option value=""${!f.shop_only ? ' selected' : ''}>全部状态</option>
          <option value="1"${f.shop_only === '1' ? ' selected' : ''}>仅看商店在售</option>
        </select>
        <button type="button" class="btn tonal" data-action="items-filter-btn">筛选</button>
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>物品</th><th>类型</th><th>稀有度</th><th class="num">售价</th><th>商店状态</th><th class="num">回收价</th><th>描述</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
}

function renderRulesConfig() {
  const tab = state.rulesTab;
  const d = state.data.rules || {};
  let content = '';

  if (tab === 'catch_config') {
    const c = d.data || {};
    const rr = c.rarity_catch_rates || {};
    const hp = c.hp_modifier || {};
    const balls = c.ball_multipliers || {};
    content = `
      <form id="catch-config-form" class="stack">
        <div class="form-grid three">
          ${['1', '2', '3', '4', '5'].map(s => `
            <div class="field">
              <label>${s}★ 精灵基础捕捉率（0.01~1.0）</label>
              <input type="number" step="0.01" min="0.01" max="1" name="rarity_${s}" value="${rr[s] ?? 0.5}" required />
            </div>`).join('')}
        </div>
        <div class="form-grid">
          <div class="field"><label>满血时血量倍率下限</label><input type="number" step="0.05" min="0" max="2" name="hp_min" value="${hp.min_multiplier ?? 0}" required /><span class="hint">0 表示满血无法捕捉，需先削弱血量</span></div>
          <div class="field"><label>残血时血量倍率上限</label><input type="number" step="0.05" min="0" max="5" name="hp_max" value="${hp.max_multiplier ?? 1}" required /></div>
          <div class="field"><label>最低捕捉成功率</label><input type="number" step="0.01" min="0" max="1" name="min_catch_rate" value="${c.min_catch_rate ?? 0.01}" required /></div>
          <div class="field"><label>最高捕捉成功率</label><input type="number" step="0.01" min="0" max="1" name="max_catch_rate" value="${c.max_catch_rate ?? 0.95}" required /></div>
          <div class="field full">
            <label>精灵球倍率映射（JSON 对象）</label>
            <textarea class="mono" name="ball_multipliers" rows="5">${esc(JSON.stringify(balls, null, 2))}</textarea>
          </div>
        </div>
        <div style="display:flex;justify-content:flex-end;">
          <button type="submit" class="btn primary">保存捕捉参数</button>
        </div>
      </form>`;
  } else if (tab === 'natures') {
    const rows = (d.items || []).map(n => `
      <tr>
        <td><strong>${esc(n.name)}</strong><span class="cell-sub code">${esc(n.id)}</span></td>
        <td>${n.buff_stat ? `<span class="badge good">${STAT_LABELS[n.buff_stat] || n.buff_stat} +${n.buff_percent || 0}%</span>` : '<span class="muted">无</span>'}</td>
        <td>${n.debuff_stat ? `<span class="badge bad">${STAT_LABELS[n.debuff_stat] || n.debuff_stat} -${n.debuff_percent || 0}%</span>` : '<span class="muted">无</span>'}</td>
        <td class="num">${n.weight ?? 10}</td>
        <td class="small muted">${esc(n.description || '')}</td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="cfg-edit" data-kind="natures" data-id="${esc(n.id)}">编辑</button>
            <button type="button" class="danger-text" data-action="cfg-delete" data-kind="natures" data-id="${esc(n.id)}" data-name="${esc(n.name)}">删除</button>
          </div>
        </td>
      </tr>`).join('') || '<tr><td colspan="6" class="empty">暂无性格配置</td></tr>';
    content = `<div class="table-wrap"><table class="table"><thead><tr><th>性格</th><th>正向加成</th><th>负向削弱</th><th class="num">权重</th><th>描述</th><th>操作</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  } else if (tab === 'types') {
    const rows = (d.items || []).map(t => `
      <tr>
        <td><span class="color-dot" style="background:${esc(t.color || '#3C96CA')}"></span><strong>${esc(t.icon || '')} ${esc(t.name)}</strong><span class="cell-sub code">${esc(t.id)}</span></td>
        <td><span class="tag-list">${(t.strong_against || []).map(x => `<span class="badge good">${esc(typeLabel(x))}</span>`).join('') || '<span class="muted">无</span>'}</span></td>
        <td><span class="tag-list">${(t.weak_against || []).map(x => `<span class="badge bad">${esc(typeLabel(x))}</span>`).join('') || '<span class="muted">无</span>'}</span></td>
        <td class="small muted">${esc(t.description || '')}</td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="cfg-edit" data-kind="types" data-id="${esc(t.id)}">编辑</button>
            <button type="button" class="danger-text" data-action="cfg-delete" data-kind="types" data-id="${esc(t.id)}" data-name="${esc(t.name)}">删除</button>
          </div>
        </td>
      </tr>`).join('') || '<tr><td colspan="5" class="empty">暂无属性配置</td></tr>';
    content = `<div class="table-wrap"><table class="table"><thead><tr><th>属性</th><th>克制（伤害加成）</th><th>弱点（受击加深）</th><th>描述</th><th>操作</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  } else {
    const rows = (d.items || []).map(w => `
      <tr>
        <td><strong>${esc(w.icon || '')} ${esc(w.name)}</strong><span class="cell-sub code">${esc(w.id)}</span></td>
        <td class="num">${w.dot_damage ? `${w.dot_damage}% / 回合` : '无'}</td>
        <td>${(w.dot_immune_types || []).map(x => `<span class="badge">${esc(typeLabel(x))}</span>`).join(' ') || '<span class="muted">—</span>'}</td>
        <td class="small muted">${esc(w.description || '')}</td>
        <td>
          <div class="row-actions">
            <button type="button" data-action="cfg-edit" data-kind="weathers" data-id="${esc(w.id)}">编辑</button>
            <button type="button" class="danger-text" data-action="cfg-delete" data-kind="weathers" data-id="${esc(w.id)}" data-name="${esc(w.name)}">删除</button>
          </div>
        </td>
      </tr>`).join('') || '<tr><td colspan="5" class="empty">暂无天气配置</td></tr>';
    content = `<div class="table-wrap"><table class="table"><thead><tr><th>天气</th><th class="num">持续伤害</th><th>免疫属性</th><th>效果说明</th><th>操作</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  return `
    <div class="page-head">
      <div>
        <h2>世界设定</h2>
        <p>管理性格成长修正、属性克制表、动态天气与野生精灵捕捉公式参数。</p>
      </div>
      <div class="page-actions">
        ${tab !== 'catch_config' ? `<button type="button" class="btn primary" data-action="cfg-add" data-kind="${tab}">${icon('plus')}新增条目</button>` : ''}
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="subtabs">
        <button type="button" class="subtab${tab === 'natures' ? ' active' : ''}" data-rules-tab="natures">性格配置</button>
        <button type="button" class="subtab${tab === 'types' ? ' active' : ''}" data-rules-tab="types">属性克制</button>
        <button type="button" class="subtab${tab === 'weathers' ? ' active' : ''}" data-rules-tab="weathers">动态天气</button>
        <button type="button" class="subtab${tab === 'catch_config' ? ' active' : ''}" data-rules-tab="catch_config">捕捉参数</button>
      </div>
      ${content}
    </div>`;
}

function renderRankings() {
  const d = state.data.rankings || { kind: 'wins', items: [] };
  const kinds = [
    ['wins', '胜场榜'],
    ['level', '等级榜'],
    ['coins', '金币榜'],
    ['diamonds', '钻石榜'],
    ['monsters', '精灵收集榜'],
    ['tower', '无尽塔榜'],
    ['pvp', '切磋榜'],
  ];

  const rows = (d.items || []).map((p, idx) => `
    <tr>
      <td class="num"><strong>#${idx + 1}</strong></td>
      <td><strong>${esc(p.name)}</strong><span class="cell-sub code">${esc(p.user_id)}</span></td>
      <td class="num">Lv.${p.level}</td>
      <td class="num">${p.wins} 胜 / ${p.losses} 负</td>
      <td class="num">${fmtNum(p.coins)}</td>
      <td class="num">${fmtNum(p.diamonds)}</td>
      <td class="num">${fmtNum(p.monster_count)} 只</td>
      <td class="num">${fmtNum(p.tower_floor)} 层</td>
      <td class="num">${fmtNum(p.pvp_score)} 分<span class="cell-sub">${p.pvp_wins} 胜 / ${p.pvp_losses} 负</span></td>
    </tr>`).join('') || '<tr><td colspan="9" class="empty">暂无排行数据</td></tr>';

  return `
    <div class="page-head">
      <div>
        <h2>全服排行榜</h2>
        <p>实时展示全服玩家各类榜单 Top 30。</p>
      </div>
      <div class="page-actions">
        <button type="button" class="btn tonal" data-action="refresh">${icon('refresh')}刷新</button>
      </div>
    </div>
    <div class="panel">
      <div class="subtabs">
        ${kinds.map(([k, label]) => `<button type="button" class="subtab${state.rankKind === k ? ' active' : ''}" data-rank-kind="${k}">${label}</button>`).join('')}
      </div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th class="num">排名</th><th>玩家</th><th class="num">等级</th><th class="num">战绩</th><th class="num">金币</th><th class="num">钻石</th><th class="num">精灵数</th><th class="num">无尽塔</th><th class="num">切磋</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
}

function renderOps() {
  const items = state.meta?.items || [];
  const cfgLabels = state.meta?.config_labels || {};

  return `
    <div class="page-head">
      <div>
        <h2>全服福利与运维操作</h2>
        <p>向全体注册玩家发放活动福利，以及热重载、同步默认设定与一键维护。</p>
      </div>
    </div>

    <div class="stack">
      <div class="grid two">
        <div class="panel">
          <h3>全服发放 / 扣除资源</h3>
          <p class="muted small" style="margin-bottom:14px;">正数为全体发放，负数为全体扣除（不会扣成负数）。</p>
          <form id="broadcast-currency-form" class="form-grid">
            <div class="field"><label>金币变动</label><input type="number" name="coins" value="0" /></div>
            <div class="field"><label>钻石变动</label><input type="number" name="diamonds" value="0" /></div>
            <div class="field"><label>经验变动</label><input type="number" name="exp" value="0" /></div>
            <div class="field"><label>体力变动</label><input type="number" name="stamina" value="0" /></div>
            <div class="field full" style="display:flex;justify-content:flex-end;">
              <button type="submit" class="btn primary">执行全服资源变动</button>
            </div>
          </form>
        </div>

        <div class="panel">
          <h3>全服发放道具</h3>
          <p class="muted small" style="margin-bottom:14px;">向所有已注册玩家的背包统一发放指定道具。</p>
          <form id="broadcast-item-form" class="form-grid">
            <div class="field full">
              <label>选择道具</label>
              <select name="item_id">
                ${items.map(it => `<option value="${esc(it.id)}">${esc(it.name)}（${esc(ITEM_TYPE_LABELS[it.type] || it.type)}）</option>`).join('')}
              </select>
            </div>
            <div class="field full"><label>每人发放数量</label><input type="number" name="amount" value="5" min="1" max="99999" required /></div>
            <div class="field full" style="display:flex;justify-content:flex-end;">
              <button type="submit" class="btn primary">执行全服发放道具</button>
            </div>
          </form>
        </div>
      </div>

      <div class="grid two">
        <div class="panel list-card">
          <h3>日常维护操作</h3>
          <div class="row">
            <div><h4>全服一键治疗精灵</h4><p>恢复所有玩家精灵的满血状态并清除全部异常状态。</p></div>
            <button type="button" class="btn tonal" data-action="ops-heal-all">立即治疗</button>
          </div>
          <div class="row">
            <div><h4>清空全部活跃探索/战斗状态</h4><p>强制解除所有玩家的探索地图与战斗状态，解决异常卡死。</p></div>
            <button type="button" class="btn tonal-danger" data-action="ops-clear-states">强制清理</button>
          </div>
          <div class="row">
            <div><h4>热重载全部配置与插件设置</h4><p>从磁盘重新读取全部 JSON 数据与插件配置，无需重启机器人。</p></div>
            <button type="button" class="btn tonal" data-action="ops-reload">热重载</button>
          </div>
          <div class="row">
            <div><h4>同步出厂默认新增设定</h4><p>将插件自带的默认精灵、技能、区域或道具补齐到运行时目录，不覆盖已有自定义项。</p></div>
            <button type="button" class="btn tonal" data-action="ops-sync-defaults">同步默认</button>
          </div>
        </div>

        <div class="panel">
          <h3>重置单个配置文件</h3>
          <p class="muted small" style="margin-bottom:14px;">将该分类的运行时 JSON 恢复为插件内置默认值（会覆盖该分类的自定义修改，请谨慎操作）。</p>
          <form id="reset-config-form" class="form-grid">
            <div class="field full">
              <label>选择配置分类</label>
              <select name="kind">
                ${Object.entries(cfgLabels).map(([k, label]) => `<option value="${esc(k)}">${esc(label)} (${esc(k)}.json)</option>`).join('')}
              </select>
            </div>
            <div class="field full" style="display:flex;justify-content:flex-end;">
              <button type="submit" class="btn tonal-danger">恢复出厂默认</button>
            </div>
          </form>
        </div>
      </div>
    </div>`;
}

function renderContent() {
  if (state.fatal) {
    return `<div class="panel"><div class="empty">${esc(state.fatal)}</div></div>`;
  }
  if (state.subview?.type === 'assets') return renderPlayerAssets();
  switch (state.tab) {
    case 'overview': return renderOverview();
    case 'players': return renderPlayers();
    case 'monsters': return renderMonstersConfig();
    case 'skills': return renderSkillsConfig();
    case 'world': return renderWorldConfig();
    case 'items': return renderItemsConfig();
    case 'rules': return renderRulesConfig();
    case 'rankings': return renderRankings();
    case 'ops': return renderOps();
    default: return renderOverview();
  }
}

function render() {
  closeSelectMenu();
  if (state.fatal) {
    appEl.className = 'loading-screen';
    appEl.innerHTML = `<div class="panel" style="max-width:480px;"><div class="empty">${esc(state.fatal)}</div></div>`;
    return;
  }
  appEl.className = 'layout';
  appEl.innerHTML = `${renderSidebar()}<main class="content">${renderContent()}</main>`;
  enhanceSelects(appEl);
  bindPageEvents();
}

/* ==================== 弹窗构造器 ==================== */
function openCreatePlayerDialog() {
  const monsters = state.meta?.monsters || [];
  openDialog({
    title: '新建玩家',
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>用户 ID（QQ/平台 ID）</label><input name="user_id" required /></div>
        <div class="field"><label>玩家昵称</label><input name="name" required /></div>
        <div class="field"><label>初始等级</label><input type="number" name="level" value="1" min="1" max="100" /></div>
        <div class="field"><label>初始体力</label><input type="number" name="stamina" value="${state.meta?.settings?.max_stamina || 100}" min="0" /></div>
        <div class="field"><label>初始金币</label><input type="number" name="coins" value="1000" min="0" /></div>
        <div class="field"><label>初始钻石</label><input type="number" name="diamonds" value="0" min="0" /></div>
        <div class="field full">
          <label>赠送初始精灵（可选）</label>
          <select name="starter_monster_id">
            <option value="">暂不赠送</option>
            ${monsters.map(m => `<option value="${esc(m.id)}">${esc(m.name)} (${stars(m.rarity)})</option>`).join('')}
          </select>
        </div>
      </div>`,
    submitLabel: '创建',
    onSubmit: async fd => {
      const r = await post('players/create', {
        user_id: fd.get('user_id'),
        name: fd.get('name'),
        level: Number(fd.get('level') || 1),
        stamina: Number(fd.get('stamina') || 100),
        coins: Number(fd.get('coins') || 0),
        diamonds: Number(fd.get('diamonds') || 0),
        starter_monster_id: fd.get('starter_monster_id'),
      });
      notify(r.message);
      await refresh();
    },
  });
}

async function openEditPlayerDialog(userId) {
  const d = await get('players/detail', { user_id: userId });
  const p = d.player;
  openDialog({
    title: `编辑玩家：${p.name}`,
    subtitle: `ID: ${p.user_id} · 精灵 ${d.monster_count} 只 · 道具 ${d.item_count} 件`,
    wide: true,
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>昵称</label><input name="name" value="${esc(p.name)}" required /></div>
        <div class="field"><label>当前区域</label><input name="current_region" value="${esc(p.current_region || '')}" /></div>
        <div class="field"><label>等级</label><input type="number" name="level" value="${p.level}" min="1" max="100" /></div>
        <div class="field"><label>经验</label><input type="number" name="exp" value="${p.exp}" min="0" /></div>
        <div class="field"><label>金币</label><input type="number" name="coins" value="${p.coins}" min="0" /></div>
        <div class="field"><label>钻石</label><input type="number" name="diamonds" value="${p.diamonds}" min="0" /></div>
        <div class="field"><label>当前体力</label><input type="number" name="stamina" value="${p.stamina}" min="0" /></div>
        <div class="field"><label>体力上限</label><input type="number" name="max_stamina" value="${p.max_stamina}" min="10" /></div>
        <div class="field"><label>胜场</label><input type="number" name="wins" value="${p.wins}" min="0" /></div>
        <div class="field"><label>败场</label><input type="number" name="losses" value="${p.losses}" min="0" /></div>
        <div class="field full"><label class="check"><input type="checkbox" name="reset_state" value="1" /><span>强制重置探索与战斗状态为空闲</span></label></div>
      </div>`,
    onSubmit: async fd => {
      const r = await post('players/update', {
        user_id: p.user_id,
        name: fd.get('name'),
        current_region: fd.get('current_region'),
        level: Number(fd.get('level')),
        exp: Number(fd.get('exp')),
        coins: Number(fd.get('coins')),
        diamonds: Number(fd.get('diamonds')),
        stamina: Number(fd.get('stamina')),
        max_stamina: Number(fd.get('max_stamina')),
        wins: Number(fd.get('wins')),
        losses: Number(fd.get('losses')),
        reset_state: Boolean(fd.get('reset_state')),
      });
      notify(r.message);
      await refresh();
    },
  });
}

function openAdjustPlayerDialog(userId, name) {
  openDialog({
    title: `快捷调整资源：${name}`,
    subtitle: '正数增加，负数扣除',
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>金币变动</label><input type="number" name="coins_delta" value="0" /></div>
        <div class="field"><label>钻石变动</label><input type="number" name="diamonds_delta" value="0" /></div>
        <div class="field"><label>经验变动</label><input type="number" name="exp_delta" value="0" /></div>
        <div class="field"><label>体力变动</label><input type="number" name="stamina_delta" value="0" /></div>
      </div>`,
    submitLabel: '应用',
    onSubmit: async fd => {
      const r = await post('players/adjust', {
        user_id: userId,
        coins_delta: Number(fd.get('coins_delta') || 0),
        diamonds_delta: Number(fd.get('diamonds_delta') || 0),
        exp_delta: Number(fd.get('exp_delta') || 0),
        stamina_delta: Number(fd.get('stamina_delta') || 0),
      });
      notify(r.message);
      await refresh();
    },
  });
}

function openGiveMonsterDialog(userId) {
  const monsters = state.meta?.monsters || [];
  const natures = state.meta?.natures || [];
  openDialog({
    title: '发放精灵给玩家',
    bodyHtml: `
      <div class="form-grid">
        <div class="field full">
          <label>精灵模板</label>
          <select name="template_id">
            ${monsters.map(m => `<option value="${esc(m.id)}">${esc(m.name)} (${stars(m.rarity)})</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>等级（1~100）</label><input type="number" name="level" value="10" min="1" max="100" required /></div>
        <div class="field">
          <label>性格</label>
          <select name="nature">
            <option value="">随机性格</option>
            ${natures.map(n => `<option value="${esc(n.id)}">${esc(n.name)}</option>`).join('')}
          </select>
        </div>
        <div class="field full"><label>自定义昵称（可选）</label><input name="nickname" maxlength="12" placeholder="留空使用默认名" /></div>
        <div class="field full"><label class="check"><input type="checkbox" name="add_to_team" value="1" /><span>若队伍有空位则自动上阵</span></label></div>
      </div>`,
    submitLabel: '发放',
    onSubmit: async fd => {
      const r = await post('players/monsters/give', {
        user_id: userId,
        template_id: fd.get('template_id'),
        level: Number(fd.get('level') || 5),
        nature: fd.get('nature'),
        nickname: fd.get('nickname'),
        add_to_team: Boolean(fd.get('add_to_team')),
      });
      notify(r.message);
      await refresh();
    },
  });
}

function openEditMonsterInstDialog(userId, inst) {
  openDialog({
    title: `编辑精灵：${inst.nickname || inst.name}`,
    subtitle: `实例 ID: ${inst.instance_id}`,
    bodyHtml: `
      <div class="form-grid">
        <div class="field"><label>昵称（留空恢复原名）</label><input name="nickname" value="${esc(inst.nickname || '')}" maxlength="12" /></div>
        <div class="field"><label>等级（1~100）</label><input type="number" name="level" value="${inst.level}" min="1" max="100" required /></div>
        <div class="field"><label>当前 HP（上限 ${inst.max_hp}）</label><input type="number" name="current_hp" value="${inst.current_hp}" min="0" max="${inst.max_hp}" /></div>
        <div class="field">
          <label>队伍位置操作</label>
          <select name="team_action">
            <option value="">保持不变</option>
            ${inst.is_in_team ? '<option value="withdraw">移出队伍（下阵）</option>' : '<option value="deploy">加入队伍（上阵）</option>'}
          </select>
        </div>
        <div class="field full"><label class="check"><input type="checkbox" name="full_heal" value="1" /><span>一键回满血量并清除异常状态</span></label></div>
      </div>`,
    onSubmit: async fd => {
      const r = await post('players/monsters/update', {
        user_id: userId,
        instance_id: inst.instance_id,
        nickname: fd.get('nickname'),
        level: Number(fd.get('level')),
        current_hp: fd.get('current_hp'),
        team_action: fd.get('team_action'),
        full_heal: Boolean(fd.get('full_heal')),
      });
      notify(r.message);
      await refresh();
    },
  });
}

function openGivePlayerItemDialog(userId) {
  const items = state.meta?.items || [];
  openDialog({
    title: '发放道具给玩家',
    bodyHtml: `
      <div class="form-grid">
        <div class="field full">
          <label>选择道具</label>
          <select name="item_id">
            ${items.map(it => `<option value="${esc(it.id)}">${esc(it.name)}（${esc(ITEM_TYPE_LABELS[it.type] || it.type)}）</option>`).join('')}
          </select>
        </div>
        <div class="field full"><label>发放数量</label><input type="number" name="amount" value="5" min="1" max="999999" required /></div>
      </div>`,
    submitLabel: '发放',
    onSubmit: async fd => {
      const r = await post('players/items/set', {
        user_id: userId,
        item_id: fd.get('item_id'),
        mode: 'add',
        amount: Number(fd.get('amount')),
      });
      notify(r.message);
      await refresh();
    },
  });
}

function openEditPlayerItemDialog(userId, itemId, name, currentAmount) {
  openDialog({
    title: `调整道具数量：${name}`,
    subtitle: '设为 0 将从背包中移除该道具',
    bodyHtml: `
      <div class="form-grid">
        <div class="field full"><label>目标数量</label><input type="number" name="amount" value="${currentAmount}" min="0" max="999999" required /></div>
      </div>`,
    onSubmit: async fd => {
      const r = await post('players/items/set', {
        user_id: userId,
        item_id: itemId,
        mode: 'set',
        amount: Number(fd.get('amount')),
      });
      notify(r.message);
      await refresh();
    },
  });
}

/* ==================== 游戏配置 CRUD 弹窗 ==================== */
function openConfigDialog(kind, item = null) {
  const isNew = !item;
  const x = item || {};
  const label = state.meta?.config_labels?.[kind] || kind;
  let bodyHtml = '';

  if (kind === 'monsters') {
    const s = x.base_stats || { hp: 50, attack: 50, defense: 50, sp_attack: 50, sp_defense: 50, speed: 50 };
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>精灵 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>显示名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>属性（逗号分隔，如 fire,dark）</label><input name="types" value="${esc((x.types || ['fire']).join(', '))}" required /></div>
        <div class="field"><label>稀有度（1~5）</label><input type="number" name="rarity" value="${x.rarity ?? 3}" min="1" max="5" required /></div>
        <div class="field"><label>HP</label><input type="number" name="stat_hp" value="${s.hp ?? 50}" min="1" /></div>
        <div class="field"><label>攻击</label><input type="number" name="stat_attack" value="${s.attack ?? 50}" min="1" /></div>
        <div class="field"><label>防御</label><input type="number" name="stat_defense" value="${s.defense ?? 50}" min="1" /></div>
        <div class="field"><label>特攻</label><input type="number" name="stat_sp_attack" value="${s.sp_attack ?? 50}" min="1" /></div>
        <div class="field"><label>特防</label><input type="number" name="stat_sp_defense" value="${s.sp_defense ?? 50}" min="1" /></div>
        <div class="field"><label>速度</label><input type="number" name="stat_speed" value="${s.speed ?? 50}" min="1" /></div>
        <div class="field"><label>进化目标 ID（留空不进化）</label><input name="evolution_to" value="${esc(x.evolution?.to || '')}" /></div>
        <div class="field"><label>进化所需等级</label><input type="number" name="evolution_level" value="${x.evolution?.level ?? 0}" min="0" max="100" /></div>
        <div class="field full"><label>初始技能（逗号分隔）</label><input name="skills" value="${esc((x.skills || []).join(', '))}" /></div>
        <div class="field full"><label>升级学习技能 JSON（如 {"15":"喷射火焰"}）</label><textarea class="mono" name="learnable_skills" rows="3">${esc(JSON.stringify(x.learnable_skills || {}, null, 2))}</textarea></div>
        <div class="field full"><label>描述</label><textarea name="description" rows="2">${esc(x.description || '')}</textarea></div>
      </div>`;
  } else if (kind === 'skills') {
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>技能 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>技能名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>属性 ID（如 fire / normal）</label><input name="type" value="${esc(x.type || 'normal')}" required /></div>
        <div class="field">
          <label>分类</label>
          <select name="category">
            <option value="physical"${(x.category || 'physical') === 'physical' ? ' selected' : ''}>物理</option>
            <option value="special"${x.category === 'special' ? ' selected' : ''}>特殊</option>
            <option value="status"${x.category === 'status' ? ' selected' : ''}>变化</option>
          </select>
        </div>
        <div class="field"><label>威力（0~500）</label><input type="number" name="power" value="${x.power ?? 40}" min="0" max="500" /></div>
        <div class="field"><label>命中率（1~100）</label><input type="number" name="accuracy" value="${x.accuracy ?? 100}" min="1" max="100" /></div>
        <div class="field"><label>先制优先级（-5~5）</label><input type="number" name="priority" value="${x.priority ?? 0}" min="-5" max="5" /></div>
        <div class="field full"><label>附加效果 JSON 数组</label><textarea class="mono" name="effects" rows="4">${esc(JSON.stringify(x.effects || [], null, 2))}</textarea></div>
        <div class="field full"><label>描述</label><textarea name="description" rows="2">${esc(x.description || '')}</textarea></div>
      </div>`;
  } else if (kind === 'regions') {
    const lv = x.level_range || [1, 10];
    const u = x.unlock_requires;
    const uType = !u ? '' : (u.type || '');
    const bosses = state.meta?.bosses || [];
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>区域 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>区域名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>最低等级</label><input type="number" name="level_min" value="${lv[0] ?? 1}" min="1" max="100" /></div>
        <div class="field"><label>最高等级</label><input type="number" name="level_max" value="${lv[1] ?? 10}" min="1" max="100" /></div>
        <div class="field"><label>体力消耗</label><input type="number" name="stamina_cost" value="${x.stamina_cost ?? 10}" min="0" /></div>
        <div class="field">
          <label>地图尺寸</label>
          <select name="map_size">
            ${['small', 'medium', 'large', 'huge'].map(sz => `<option value="${sz}"${(x.map_size || 'medium') === sz ? ' selected' : ''}>${sz}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label>解锁条件</label>
          <select name="unlock_type">
            <option value=""${uType === '' ? ' selected' : ''}>无条件解锁</option>
            <option value="level"${uType === 'level' ? ' selected' : ''}>达到指定等级</option>
            <option value="boss"${uType === 'boss' ? ' selected' : ''}>首通指定首领</option>
          </select>
        </div>
        <div class="field"><label>解锁等级（按等级解锁时填）</label><input type="number" name="unlock_value" value="${u?.value ?? 5}" min="1" max="100" /></div>
        <div class="field"><label>解锁所需首领 ID（按首领解锁时填）</label><input name="unlock_boss" value="${esc(u?.id || '')}" /></div>
        <div class="field">
          <label>区域首领</label>
          <select name="boss">
            <option value="">无首领</option>
            ${bosses.map(b => `<option value="${esc(b.id)}"${x.boss === b.id ? ' selected' : ''}>${esc(b.name)}</option>`).join('')}
          </select>
        </div>
        <div class="field full"><label>区域事件（逗号分隔）</label><input name="events" value="${esc((x.events || []).join(', '))}" /></div>
        <div class="field full"><label>野生精灵权重 JSON 数组</label><textarea class="mono" name="wild_monsters" rows="5">${esc(JSON.stringify(x.wild_monsters || [], null, 2))}</textarea></div>
        <div class="field full"><label>天气权重 JSON 数组（留空为始终晴朗）</label><textarea class="mono" name="weather_pool" rows="3">${esc(JSON.stringify(x.weather_pool || [], null, 2))}</textarea></div>
        <div class="field full"><label>描述</label><textarea name="description" rows="2">${esc(x.description || '')}</textarea></div>
      </div>`;
  } else if (kind === 'bosses') {
    const s = x.base_stats || { hp: 150, attack: 60, defense: 60, sp_attack: 60, sp_defense: 60, speed: 50 };
    const rw = x.rewards || { exp: 500, coins: 300, diamonds: 5, drops: [] };
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>首领 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>首领名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>属性（逗号分隔）</label><input name="types" value="${esc((x.types || ['grass']).join(', '))}" required /></div>
        <div class="field"><label>等级</label><input type="number" name="level" value="${x.level ?? 20}" min="1" max="100" /></div>
        <div class="field"><label>HP</label><input type="number" name="stat_hp" value="${s.hp ?? 150}" min="1" /></div>
        <div class="field"><label>攻击</label><input type="number" name="stat_attack" value="${s.attack ?? 60}" min="1" /></div>
        <div class="field"><label>防御</label><input type="number" name="stat_defense" value="${s.defense ?? 60}" min="1" /></div>
        <div class="field"><label>特攻</label><input type="number" name="stat_sp_attack" value="${s.sp_attack ?? 60}" min="1" /></div>
        <div class="field"><label>特防</label><input type="number" name="stat_sp_defense" value="${s.sp_defense ?? 60}" min="1" /></div>
        <div class="field"><label>速度</label><input type="number" name="stat_speed" value="${s.speed ?? 50}" min="1" /></div>
        <div class="field"><label>经验奖励</label><input type="number" name="reward_exp" value="${rw.exp ?? 500}" min="0" /></div>
        <div class="field"><label>金币奖励</label><input type="number" name="reward_coins" value="${rw.coins ?? 300}" min="0" /></div>
        <div class="field"><label>钻石奖励</label><input type="number" name="reward_diamonds" value="${rw.diamonds ?? 5}" min="0" /></div>
        <div class="field full"><label>技能列表（逗号分隔）</label><input name="skills" value="${esc((x.skills || []).join(', '))}" /></div>
        <div class="field full"><label>掉落表 JSON 数组</label><textarea class="mono" name="drops" rows="4">${esc(JSON.stringify(rw.drops || [], null, 2))}</textarea></div>
        <div class="field full"><label>描述</label><textarea name="description" rows="2">${esc(x.description || '')}</textarea></div>
      </div>`;
  } else if (kind === 'items') {
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>物品 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>物品名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field">
          <label>类型</label>
          <select name="type">
            ${Object.entries(ITEM_TYPE_LABELS).map(([k, v]) => `<option value="${k}"${(x.type || 'tool') === k ? ' selected' : ''}>${v}</option>`).join('')}
          </select>
        </div>
        <div class="field"><label>子分类标识</label><input name="category" value="${esc(x.category || 'other')}" /></div>
        <div class="field"><label>稀有度（1~5）</label><input type="number" name="rarity" value="${x.rarity ?? 1}" min="1" max="5" /></div>
        <div class="field">
          <label>货币类型</label>
          <select name="currency">
            <option value="coins"${(x.currency || 'coins') === 'coins' ? ' selected' : ''}>金币</option>
            <option value="diamonds"${x.currency === 'diamonds' ? ' selected' : ''}>钻石</option>
          </select>
        </div>
        <div class="field"><label>商店售价</label><input type="number" name="price" value="${x.price ?? 0}" min="0" /></div>
        <div class="field"><label>回收价（金币）</label><input type="number" name="sell_price" value="${x.sell_price ?? 0}" min="0" /></div>
        <div class="field"><label>堆叠上限</label><input type="number" name="max_stack" value="${x.max_stack ?? 99}" min="1" /></div>
        <div class="field">
          <label class="check"><input type="checkbox" name="shop_available" value="1"${x.shop_available ? ' checked' : ''} /><span>上架到商店</span></label>
          <label class="check"><input type="checkbox" name="sellable" value="1"${x.sellable ? ' checked' : ''} /><span>允许玩家出售</span></label>
        </div>
        <div class="field full"><label>效果参数 JSON 对象</label><textarea class="mono" name="effect" rows="4">${esc(JSON.stringify(x.effect || {}, null, 2))}</textarea></div>
        <div class="field full"><label>描述</label><textarea name="description" rows="2">${esc(x.description || '')}</textarea></div>
      </div>`;
  } else if (kind === 'natures') {
    const statOpts = (cur) => `<option value=""${!cur ? ' selected' : ''}>无</option>` +
      Object.entries(STAT_LABELS).map(([k, v]) => `<option value="${k}"${cur === k ? ' selected' : ''}>${v}</option>`).join('');
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>性格 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>性格名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>正向加成属性</label><select name="buff_stat">${statOpts(x.buff_stat)}</select></div>
        <div class="field"><label>正向加成 (%)</label><input type="number" name="buff_percent" value="${x.buff_percent ?? 0}" min="0" max="100" /></div>
        <div class="field"><label>负向削弱属性</label><select name="debuff_stat">${statOpts(x.debuff_stat)}</select></div>
        <div class="field"><label>负向削弱 (%)</label><input type="number" name="debuff_percent" value="${x.debuff_percent ?? 0}" min="0" max="100" /></div>
        <div class="field"><label>随机权重</label><input type="number" name="weight" value="${x.weight ?? 10}" min="1" max="1000" /></div>
        <div class="field full"><label>描述</label><input name="description" value="${esc(x.description || '')}" /></div>
      </div>`;
  } else if (kind === 'types') {
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>属性 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>属性名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>图标 Emoji</label><input name="icon" value="${esc(x.icon || '✨')}" /></div>
        <div class="field"><label>主题色 HEX</label><input name="color" value="${esc(x.color || '#3C96CA')}" /></div>
        <div class="field full"><label>克制属性 ID（逗号分隔）</label><input name="strong_against" value="${esc((x.strong_against || []).join(', '))}" /></div>
        <div class="field full"><label>弱点属性 ID（逗号分隔）</label><input name="weak_against" value="${esc((x.weak_against || []).join(', '))}" /></div>
        <div class="field full"><label>描述</label><input name="description" value="${esc(x.description || '')}" /></div>
      </div>`;
  } else if (kind === 'weathers') {
    bodyHtml = `
      <div class="form-grid">
        <div class="field"><label>天气 ID</label><input name="id" value="${esc(x.id || '')}" ${isNew ? 'required' : 'readonly'} /></div>
        <div class="field"><label>天气名称</label><input name="name" value="${esc(x.name || '')}" required /></div>
        <div class="field"><label>图标 Emoji</label><input name="icon" value="${esc(x.icon || '☀️')}" /></div>
        <div class="field"><label>每回合扣血 (%)</label><input type="number" name="dot_damage" value="${x.dot_damage ?? 0}" min="0" max="50" /></div>
        <div class="field full"><label>免疫持续伤害属性（逗号分隔）</label><input name="dot_immune_types" value="${esc((x.dot_immune_types || []).join(', '))}" /></div>
        <div class="field full"><label>阻止的异常状态（逗号分隔，如 sleep）</label><input name="prevent_status" value="${esc((x.prevent_status || []).join(', '))}" /></div>
        <div class="field full"><label>属性/技能修正 JSON 对象</label><textarea class="mono" name="effects" rows="4">${esc(JSON.stringify(x.effects || {}, null, 2))}</textarea></div>
        <div class="field full"><label>描述</label><textarea name="description" rows="2">${esc(x.description || '')}</textarea></div>
      </div>`;
  }

  openDialog({
    title: `${isNew ? '新增' : '编辑'}${label}`,
    subtitle: isNew ? '保存后立即热生效' : `ID: ${x.id}`,
    wide: ['monsters', 'regions', 'bosses', 'items'].includes(kind),
    bodyHtml,
    submitLabel: isNew ? '创建' : '保存',
    onSubmit: async fd => {
      const payload = {};
      for (const [k, v] of fd.entries()) payload[k] = v;
      if (kind === 'items') {
        payload.shop_available = Boolean(fd.get('shop_available'));
        payload.sellable = Boolean(fd.get('sellable'));
      }
      const r = await post('config/save', {
        kind,
        is_new: isNew,
        id: payload.id,
        data: payload,
      });
      notify(r.message);
      await refresh(true);
    },
  });
}

/* ==================== 事件绑定与分发 ==================== */
function bindPageEvents() {
  // 侧边导航
  appEl.querySelectorAll('[data-nav]').forEach(btn => {
    btn.addEventListener('click', async () => {
      state.subview = null;
      state.tab = btn.dataset.nav;
      await refresh();
    });
  });

  // 子页签
  appEl.querySelectorAll('[data-assets-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.subview.tab = btn.dataset.assetsTab;
      render();
    });
  });
  appEl.querySelectorAll('[data-world-tab]').forEach(btn => {
    btn.addEventListener('click', async () => {
      state.worldTab = btn.dataset.worldTab;
      state.worldSearch = '';
      await refresh();
    });
  });
  appEl.querySelectorAll('[data-rules-tab]').forEach(btn => {
    btn.addEventListener('click', async () => {
      state.rulesTab = btn.dataset.rulesTab;
      await refresh();
    });
  });
  appEl.querySelectorAll('[data-rank-kind]').forEach(btn => {
    btn.addEventListener('click', async () => {
      state.rankKind = btn.dataset.rankKind;
      await refresh();
    });
  });

  // 筛选下拉与回车搜索
  const bindFilter = (id, fn) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (el.tagName === 'SELECT') el.addEventListener('change', fn);
    else el.addEventListener('keydown', e => { if (e.key === 'Enter') fn(); });
  };
  const applyPlayersFilter = async () => {
    state.playersQuery.search = document.getElementById('players-search')?.value.trim() || '';
    state.playersQuery.state = document.getElementById('players-state')?.value || '';
    state.playersQuery.sort_by = document.getElementById('players-sort')?.value || 'level';
    state.playersQuery.page = 1;
    await refresh();
  };
  bindFilter('players-search', applyPlayersFilter);
  bindFilter('players-state', applyPlayersFilter);
  bindFilter('players-sort', applyPlayersFilter);

  const applyMonstersFilter = async () => {
    state.monstersFilter.search = document.getElementById('monsters-search')?.value.trim() || '';
    state.monstersFilter.type_filter = document.getElementById('monsters-type')?.value || '';
    await refresh();
  };
  bindFilter('monsters-search', applyMonstersFilter);
  bindFilter('monsters-type', applyMonstersFilter);

  const applySkillsFilter = async () => {
    state.skillsFilter.search = document.getElementById('skills-search')?.value.trim() || '';
    state.skillsFilter.type_filter = document.getElementById('skills-type')?.value || '';
    await refresh();
  };
  bindFilter('skills-search', applySkillsFilter);
  bindFilter('skills-type', applySkillsFilter);

  const applyWorldSearch = async () => {
    state.worldSearch = document.getElementById('world-search')?.value.trim() || '';
    await refresh();
  };
  bindFilter('world-search', applyWorldSearch);

  const applyItemsFilter = async () => {
    state.itemsFilter.search = document.getElementById('items-search')?.value.trim() || '';
    state.itemsFilter.type_filter = document.getElementById('items-type')?.value || '';
    state.itemsFilter.shop_only = document.getElementById('items-shop')?.value || '';
    await refresh();
  };
  bindFilter('items-search', applyItemsFilter);
  bindFilter('items-type', applyItemsFilter);
  bindFilter('items-shop', applyItemsFilter);

  // 表单提交：捕捉参数
  const catchForm = document.getElementById('catch-config-form');
  if (catchForm) {
    catchForm.addEventListener('submit', async e => {
      e.preventDefault();
      const fd = new FormData(catchForm);
      const body = {};
      for (const [k, v] of fd.entries()) body[k] = v;
      try {
        const r = await post('config/catch/save', body);
        notify(r.message);
        await refresh();
      } catch (err) {
        notify(err?.message || '保存失败', 'error');
      }
    });
  }

  // 表单提交：全服货币/经验/体力
  const bcCurrencyForm = document.getElementById('broadcast-currency-form');
  if (bcCurrencyForm) {
    bcCurrencyForm.addEventListener('submit', e => {
      e.preventDefault();
      const fd = new FormData(bcCurrencyForm);
      const payload = {
        coins: Number(fd.get('coins') || 0),
        diamonds: Number(fd.get('diamonds') || 0),
        exp: Number(fd.get('exp') || 0),
        stamina: Number(fd.get('stamina') || 0),
      };
      confirmAction({
        title: '确认全服资源变动',
        message: `将对全体玩家应用：金币 ${payload.coins}、钻石 ${payload.diamonds}、经验 ${payload.exp}、体力 ${payload.stamina}。确定执行？`,
        onConfirm: async () => {
          const r = await post('broadcast/currency', payload);
          notify(r.message);
          bcCurrencyForm.reset();
        },
      });
    });
  }

  // 表单提交：全服发放道具
  const bcItemForm = document.getElementById('broadcast-item-form');
  if (bcItemForm) {
    bcItemForm.addEventListener('submit', e => {
      e.preventDefault();
      const fd = new FormData(bcItemForm);
      const itemId = fd.get('item_id');
      const amount = Number(fd.get('amount') || 1);
      confirmAction({
        title: '确认全服发放道具',
        message: `将向全体玩家每人发放「${itemId}」×${amount}，确定执行？`,
        onConfirm: async () => {
          const r = await post('broadcast/item', { item_id: itemId, amount });
          notify(r.message);
        },
      });
    });
  }

  // 表单提交：重置单个配置
  const resetCfgForm = document.getElementById('reset-config-form');
  if (resetCfgForm) {
    resetCfgForm.addEventListener('submit', e => {
      e.preventDefault();
      const fd = new FormData(resetCfgForm);
      const kind = fd.get('kind');
      const label = state.meta?.config_labels?.[kind] || kind;
      confirmAction({
        title: `重置「${label}」为出厂默认`,
        message: `此操作将用插件自带的默认数据覆盖运行时 ${kind}.json，自定义修改将丢失，确定继续吗？`,
        confirmLabel: '确认重置',
        onConfirm: async () => {
          const r = await post('ops/reset-config', { kind });
          notify(r.message);
          await refresh(true);
        },
      });
    });
  }

  // 通用按钮 action 分发
  appEl.querySelectorAll('[data-action]').forEach(btn => {
    btn.addEventListener('click', () => handleAction(btn.dataset.action, btn.dataset));
  });
}

async function handleAction(action, ds) {
  try {
    switch (action) {
      case 'refresh':
        await refresh();
        return;
      case 'back-players':
        state.subview = null;
        state.tab = 'players';
        await refresh();
        return;
      case 'players-search-btn':
        state.playersQuery.search = document.getElementById('players-search')?.value.trim() || '';
        state.playersQuery.state = document.getElementById('players-state')?.value || '';
        state.playersQuery.sort_by = document.getElementById('players-sort')?.value || 'level';
        state.playersQuery.page = 1;
        await refresh();
        return;
      case 'players-page':
        state.playersQuery.page = Math.max(1, Number(ds.page || 1));
        await refresh();
        return;
      case 'monsters-filter-btn':
        state.monstersFilter.search = document.getElementById('monsters-search')?.value.trim() || '';
        state.monstersFilter.type_filter = document.getElementById('monsters-type')?.value || '';
        await refresh();
        return;
      case 'skills-filter-btn':
        state.skillsFilter.search = document.getElementById('skills-search')?.value.trim() || '';
        state.skillsFilter.type_filter = document.getElementById('skills-type')?.value || '';
        await refresh();
        return;
      case 'world-search-btn':
        state.worldSearch = document.getElementById('world-search')?.value.trim() || '';
        await refresh();
        return;
      case 'items-filter-btn':
        state.itemsFilter.search = document.getElementById('items-search')?.value.trim() || '';
        state.itemsFilter.type_filter = document.getElementById('items-type')?.value || '';
        state.itemsFilter.shop_only = document.getElementById('items-shop')?.value || '';
        await refresh();
        return;
      case 'player-create':
        openCreatePlayerDialog();
        return;
      case 'player-edit':
        await openEditPlayerDialog(ds.id);
        return;
      case 'player-adjust':
        openAdjustPlayerDialog(ds.id, ds.name);
        return;
      case 'player-assets':
        state.subview = { type: 'assets', userId: ds.id, tab: 'monsters' };
        await refresh();
        return;
      case 'player-reset-state':
        confirmAction({
          title: '重置玩家状态',
          message: `确定强制解除「${ds.name}」的探索或战斗状态并恢复为空闲吗？`,
          onConfirm: async () => {
            const r = await post('players/reset-state', { user_id: ds.id });
            notify(r.message);
            await refresh();
          },
        });
        return;
      case 'player-delete':
        confirmAction({
          title: '删除玩家',
          message: `确定彻底删除玩家「${ds.name}」(${ds.id}) 及其全部精灵、道具和首领记录吗？此操作不可撤销！`,
          confirmLabel: '彻底删除',
          onConfirm: async () => {
            const r = await post('players/delete', { user_id: ds.id });
            notify(r.message);
            await refresh();
          },
        });
        return;
      case 'player-heal-all': {
        const r = await post('players/monsters/heal', { user_id: state.subview.userId });
        notify(r.message);
        await refresh();
        return;
      }
      case 'monster-inst-give':
        openGiveMonsterDialog(state.subview.userId);
        return;
      case 'monster-inst-edit': {
        const inst = (state.data.assets?.monsters || []).find(m => m.instance_id === ds.id);
        if (inst) openEditMonsterInstDialog(state.subview.userId, inst);
        return;
      }
      case 'monster-inst-delete':
        confirmAction({
          title: '移除精灵',
          message: `确定将精灵「${ds.name}」从该玩家背包中移除吗？`,
          confirmLabel: '确认移除',
          onConfirm: async () => {
            const r = await post('players/monsters/delete', {
              user_id: state.subview.userId,
              instance_id: ds.id,
            });
            notify(r.message);
            await refresh();
          },
        });
        return;
      case 'player-item-give':
        openGivePlayerItemDialog(state.subview.userId);
        return;
      case 'player-item-edit':
        openEditPlayerItemDialog(state.subview.userId, ds.id, ds.name, Number(ds.amount || 0));
        return;
      case 'player-item-clear':
        confirmAction({
          title: '清空道具',
          message: `确定清空该玩家的道具「${ds.name}」吗？`,
          onConfirm: async () => {
            const r = await post('players/items/set', {
              user_id: state.subview.userId,
              item_id: ds.id,
              mode: 'set',
              amount: 0,
            });
            notify(r.message);
            await refresh();
          },
        });
        return;
      case 'boss-record-delete':
        confirmAction({
          title: '清除首领通关记录',
          message: `确定清除该玩家击败首领「${ds.boss}」的通关记录吗？`,
          onConfirm: async () => {
            const r = await post('players/boss-records/delete', {
              user_id: state.subview.userId,
              boss_id: ds.boss,
            });
            notify(r.message);
            await refresh();
          },
        });
        return;
      case 'cfg-add':
        openConfigDialog(ds.kind, null);
        return;
      case 'cfg-edit': {
        const list = (
          ds.kind === 'monsters' ? state.data.monsters?.items :
          ds.kind === 'skills' ? state.data.skills?.items :
          ds.kind === 'items' ? state.data.items?.items :
          (ds.kind === 'regions' || ds.kind === 'bosses') ? state.data.world?.items :
          state.data.rules?.items
        ) || [];
        const target = list.find(x => x.id === ds.id);
        if (target) openConfigDialog(ds.kind, target);
        return;
      }
      case 'cfg-delete':
        confirmAction({
          title: `删除${state.meta?.config_labels?.[ds.kind] || '配置'}`,
          message: `确定删除「${ds.name || ds.id}」(${ds.id}) 吗？删除后立即热生效。`,
          confirmLabel: '确认删除',
          onConfirm: async () => {
            const r = await post('config/delete', { kind: ds.kind, id: ds.id });
            notify(r.message);
            await refresh(true);
          },
        });
        return;
      case 'ops-heal-all':
        confirmAction({
          title: '全服治疗所有精灵',
          message: '将恢复全服所有玩家全部精灵的 HP 并解除异常状态，确定执行？',
          onConfirm: async () => {
            const r = await post('ops/heal-all');
            notify(r.message);
          },
        });
        return;
      case 'ops-clear-states':
        confirmAction({
          title: '清空全部活跃状态',
          message: '将强制结束所有玩家当前的探索地图与活跃战斗状态，确定执行？',
          onConfirm: async () => {
            const r = await post('ops/clear-states');
            notify(r.message);
            await refresh();
          },
        });
        return;
      case 'ops-reload': {
        const r = await post('ops/reload');
        notify(r.message);
        await refresh(true);
        return;
      }
      case 'ops-sync-defaults': {
        const r = await post('ops/sync-defaults');
        notify(r.message);
        await refresh(true);
        return;
      }
    }
  } catch (err) {
    notify(err?.message || '操作失败', 'error');
  }
}

/* ==================== 启动入口 ==================== */
async function boot() {
  if (!bridge) {
    state.fatal = '请在 AstrBot 管理面板的插件详情页「精灵管理」中打开本页面。';
    render();
    return;
  }
  try {
    const ctx = await bridge.ready();
    const applyTheme = c => {
      document.documentElement.dataset.theme = c?.isDark ? 'dark' : 'light';
    };
    applyTheme(ctx);
    bridge.onContext?.(applyTheme);
    await reloadMeta();
    await loadCurrentView();
    render();
  } catch (err) {
    state.fatal = err?.message || '初始化精灵管理面板失败。';
    render();
  }
}

boot();
