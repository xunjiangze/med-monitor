/* 操作日志（D）。 */
(function () {
  "use strict";
  const actionLabels = {
    REGISTER: "注册用户", LOGIN: "用户登录", LOGOUT: "用户登出", UPDATE_PROFILE: "修改个人资料", DELETE_USER: "删除用户",
    CREATE_PATIENT: "新增患者", UPDATE_PATIENT: "修改患者", DELETE_PATIENT: "删除患者", CREATE_RULE: "新增规则", UPDATE_RULE: "修改规则",
    DELETE_RULE: "删除规则", UPDATE_TEMPLATE: "保存通知模板", ACK_ALERT: "处理告警",
  };
  const actions = Object.keys(actionLabels).map((value) => ({ value, label: actionLabels[value] }));
  const unwrap = (payload) => { if (payload && typeof payload === "object" && Object.prototype.hasOwnProperty.call(payload, "code")) { if (payload.code !== 0) throw new Error(payload.message || "请求失败"); return payload.data; } return payload; };
  const notify = (message, type) => { if (typeof window.showToast === "function") window.showToast(message, type || "info"); };
  const request = async (path, options) => {
    const config = options || {};
    return unwrap(await window.api(config.method || "GET", path, config.body));
  };
  function mount() {
    const root = document.getElementById("logs-app"); if (!root || !window.Vue) return;
    const app = window.Vue.createApp({
      data() { return { items: [], total: 0, page: 1, pageSize: 20, loading: false, actions, filters: { action: "", username: "", start: "", end: "" } }; },
      computed: { totalPages() { return Math.max(1, Math.ceil(this.total / this.pageSize)); } },
      methods: {
        actionLabel(action) { return actionLabels[action] || action; },
        async load() {
          this.loading = true;
          try { const params = new URLSearchParams({ page: String(this.page), page_size: String(this.pageSize) }); Object.entries(this.filters).forEach(([key, value]) => { if (value) params.set(key, value); }); const data = await request(`/api/logs?${params}`); this.items = data && Array.isArray(data.items) ? data.items : []; this.total = data && Number(data.total) >= 0 ? Number(data.total) : 0; if (this.page > this.totalPages) this.page = this.totalPages; }
          catch (error) { notify(error.message, "error"); }
          finally { this.loading = false; }
        },
        search() { this.page = 1; this.load(); }, reset() { this.filters = { action: "", username: "", start: "", end: "" }; this.page = 1; this.load(); },
        goPage(page) { if (page < 1 || page > this.totalPages || page === this.page) return; this.page = page; this.load(); },
      }, mounted() { this.load(); },
    });
    app.mount("#logs-app");
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
})();
