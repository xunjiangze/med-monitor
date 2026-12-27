/* 用户管理（D）。 */
(function () {
  "use strict";
  const unwrap = (payload) => { if (payload && typeof payload === "object" && Object.prototype.hasOwnProperty.call(payload, "code")) { if (payload.code !== 0) throw new Error(payload.message || "请求失败"); return payload.data; } return payload; };
  const notify = (message, type) => { if (typeof window.showToast === "function") window.showToast(message, type || "info"); };
  const request = async (path, options) => {
    const config = options || {};
    return unwrap(await window.api(config.method || "GET", path, config.body));
  };
  function mount() {
    const root = document.getElementById("users-app"); if (!root || !window.Vue) return;
    const app = window.Vue.createApp({
      data() { return { items: [], total: 0, page: 1, pageSize: 20, keyword: "", loading: false, currentUserId: Number(window.MED_CURRENT_USER_ID) || 0 }; },
      computed: { totalPages() { return Math.max(1, Math.ceil(this.total / this.pageSize)); } },
      methods: {
        roleLabel(role) { return role === "admin" ? "管理员" : "医护人员"; },
        async load() {
          this.loading = true;
          try { const query = new URLSearchParams({ page: String(this.page), page_size: String(this.pageSize), keyword: this.keyword }); const data = await request(`/api/users?${query}`); this.items = data && Array.isArray(data.items) ? data.items : []; this.total = data && Number(data.total) >= 0 ? Number(data.total) : 0; if (this.page > this.totalPages) this.page = this.totalPages; }
          catch (error) { notify(error.message, "error"); }
          finally { this.loading = false; }
        },
        search() { this.page = 1; this.load(); }, reset() { this.keyword = ""; this.page = 1; this.load(); },
        goPage(page) { if (page < 1 || page > this.totalPages || page === this.page) return; this.page = page; this.load(); },
        async removeUser(item) {
          if (item.id === this.currentUserId) { notify("不能删除自己", "error"); return; }
          if (!window.confirm(`确定删除用户“${item.username}”吗？`)) return;
          this.loading = true;
          try { await request(`/api/users/${item.id}`, { method: "DELETE" }); await this.load(); notify("用户已删除", "success"); }
          catch (error) { notify(error.message, "error"); }
          finally { this.loading = false; }
        },
      }, mounted() { this.load(); },
    });
    app.mount("#users-app");
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
})();
