/* 告警中心（D）。 */
(function () {
  "use strict";
  const metrics = {
    heart_rate: { label: "心率", unit: "次/分" }, systolic: { label: "收缩压", unit: "mmHg" },
    diastolic: { label: "舒张压", unit: "mmHg" }, spo2: { label: "血氧饱和度", unit: "%" }, temperature: { label: "体温", unit: "℃" },
  };
  const unwrap = (payload) => {
    if (payload && typeof payload === "object" && Object.prototype.hasOwnProperty.call(payload, "code")) {
      if (payload.code !== 0) throw new Error(payload.message || "请求失败"); return payload.data;
    }
    return payload;
  };
  const notify = (message, type) => { if (typeof window.showToast === "function") window.showToast(message, type || "info"); };
  const request = async (path, options) => {
    const config = options || {};
    let body = config.body;
    if (typeof body === "string") { try { body = JSON.parse(body); } catch (_) {} }
    return unwrap(await window.api(config.method || "GET", path, body));
  };
  const esc = (value) => encodeURIComponent(value == null ? "" : value);

  function mount() {
    const root = document.getElementById("alerts-app"); if (!root || !window.Vue) return;
    const app = window.Vue.createApp({
      data() { return { items: [], total: 0, page: 1, pageSize: 20, loading: false, filters: { status: "pending" }, statusOptions: [{ value: "pending", label: "待处理" }, { value: "acked", label: "已处理" }, { value: "all", label: "全部" }], ackDialog: { open: false, item: null, note: "" } }; },
      computed: { totalPages() { return Math.max(1, Math.ceil(this.total / this.pageSize)); } },
      methods: {
        metricLabel(metric) { return metrics[metric] ? metrics[metric].label : metric; }, metricUnit(metric) { return metrics[metric] ? metrics[metric].unit : ""; },
        levelLabel(level) { return level === "critical" ? "严重" : "预警"; },
        formatNumber(value) { if (value === null || value === undefined) return "-"; const n = Number(value); return Number.isFinite(n) ? String(n) : "-"; },
        async load() {
          this.loading = true;
          try {
            const data = await request(`/api/alerts?status=${esc(this.filters.status)}&page=${this.page}&page_size=${this.pageSize}`);
            this.items = data && Array.isArray(data.items) ? data.items : []; this.total = data && Number(data.total) >= 0 ? Number(data.total) : 0;
            if (this.page > this.totalPages) this.page = this.totalPages;
          } catch (error) { notify(error.message, "error"); }
          finally { this.loading = false; }
        },
        changeStatus(status) { if (this.filters.status === status) return; this.filters.status = status; this.page = 1; this.load(); },
        goPage(page) { if (page < 1 || page > this.totalPages || page === this.page) return; this.page = page; this.load(); },
        openAck(item) { if (item.status !== "pending") return; this.ackDialog = { open: true, item, note: "" }; },
        closeAck() { this.ackDialog.open = false; },
        async submitAck() {
          if (!this.ackDialog.item) return;
          this.loading = true;
          try { await request(`/api/alerts/${this.ackDialog.item.id}/ack`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ handle_note: this.ackDialog.note }) }); this.closeAck(); await this.load(); notify("告警已处理", "success"); }
          catch (error) { notify(error.message, "error"); }
          finally { this.loading = false; }
        },
      },
      mounted() { this.load(); },
    });
    app.mount("#alerts-app");
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount); else mount();
})();
