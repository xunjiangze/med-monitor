/* 规则与通知模板页（D）。依赖 base.html 提供的 api()/showToast()。 */
(function () {
  "use strict";

  const metricMeta = {
    heart_rate: { label: "心率", unit: "次/分" },
    systolic: { label: "收缩压", unit: "mmHg" },
    diastolic: { label: "舒张压", unit: "mmHg" },
    spo2: { label: "血氧饱和度", unit: "%" },
    temperature: { label: "体温", unit: "℃" },
  };

  function unwrap(payload) {
    if (payload && typeof payload === "object" && Object.prototype.hasOwnProperty.call(payload, "code")) {
      if (payload.code !== 0) throw new Error(payload.message || "请求失败");
      return payload.data;
    }
    return payload;
  }

  function notify(message, type) {
    if (typeof window.showToast === "function") window.showToast(message, type || "info");
  }

  async function request(path, options) {
    const config = options || {};
    let body = config.body;
    if (typeof body === "string") {
      try { body = JSON.parse(body); } catch (_) { /* api() will surface the request error */ }
    }
    return unwrap(await window.api(config.method || "GET", path, body));
  }

  function emptyRule() {
    return { name: "", metric: "heart_rate", min_value: "", max_value: "", level: "warning", enabled: true };
  }

  function mount() {
    if (!window.Vue || !document.getElementById("rules-app")) return;
    const app = window.Vue.createApp({
      data() {
        return {
          metrics: metricMeta,
          rules: [],
          busy: false,
          template: { title_template: "", body_template: "", placeholders: [] },
          preview: null,
          ruleDialog: { open: false, editing: false, id: null },
          ruleForm: emptyRule(),
        };
      },
      methods: {
        metricLabel(metric) { return this.metrics[metric] ? this.metrics[metric].label : metric; },
        levelLabel(level) { return level === "critical" ? "严重" : "预警"; },
        formatNumber(value) {
          if (value === null || value === undefined || value === "") return "-";
          const number = Number(value);
          return Number.isFinite(number) ? String(number) : "-";
        },
        clearPreview() { this.preview = null; },
        async loadTemplate() {
          try {
            const data = await request("/api/notify/template");
            this.template = {
              title_template: data && data.title_template ? data.title_template : "",
              body_template: data && data.body_template ? data.body_template : "",
              placeholders: data && Array.isArray(data.placeholders) ? data.placeholders : [],
            };
          } catch (error) { notify(error.message, "error"); }
        },
        async loadRules() {
          try {
            const data = await request("/api/rules");
            this.rules = Array.isArray(data) ? data : (data && Array.isArray(data.items) ? data.items : []);
          } catch (error) { notify(error.message, "error"); }
        },
        async saveTemplate() {
          if (!this.template.title_template.trim() || !this.template.body_template.trim()) {
            notify("标题和正文模板不能为空", "error"); return;
          }
          this.busy = true;
          try {
            const data = await request("/api/notify/template", {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ title_template: this.template.title_template, body_template: this.template.body_template }),
            });
            if (data && data.placeholders) this.template.placeholders = data.placeholders;
            notify("模板已保存", "success");
          } catch (error) { notify(error.message, "error"); }
          finally { this.busy = false; }
        },
        async previewTemplate() {
          if (!this.template.title_template.trim() || !this.template.body_template.trim()) {
            notify("标题和正文模板不能为空", "error"); return;
          }
          this.busy = true;
          try {
            this.preview = await request("/api/notify/preview", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ title_template: this.template.title_template, body_template: this.template.body_template }),
            });
          } catch (error) { notify(error.message, "error"); }
          finally { this.busy = false; }
        },
        openRuleForm(rule) {
          if (rule) {
            this.ruleForm = {
              name: rule.name || "", metric: rule.metric || "heart_rate",
              min_value: rule.min_value === null || rule.min_value === undefined ? "" : rule.min_value,
              max_value: rule.max_value === null || rule.max_value === undefined ? "" : rule.max_value,
              level: rule.level || "warning", enabled: Boolean(rule.enabled),
            };
            this.ruleDialog = { open: true, editing: true, id: rule.id };
          } else {
            this.ruleForm = emptyRule();
            this.ruleDialog = { open: true, editing: false, id: null };
          }
        },
        closeRuleForm() { this.ruleDialog.open = false; },
        async submitRule() {
          const min = this.ruleForm.min_value === "" ? null : Number(this.ruleForm.min_value);
          const max = this.ruleForm.max_value === "" ? null : Number(this.ruleForm.max_value);
          if (!this.ruleForm.name.trim()) { notify("请输入规则名称", "error"); return; }
          if (min === null && max === null) { notify("下限与上限至少填写一个", "error"); return; }
          if ((min !== null && !Number.isFinite(min)) || (max !== null && !Number.isFinite(max))) { notify("阈值必须是数字", "error"); return; }
          if (min !== null && max !== null && min >= max) { notify("下限必须小于上限", "error"); return; }
          const payload = { name: this.ruleForm.name, metric: this.ruleForm.metric, min_value: min, max_value: max, level: this.ruleForm.level, enabled: Boolean(this.ruleForm.enabled) };
          this.busy = true;
          try {
            const path = this.ruleDialog.editing ? `/api/rules/${this.ruleDialog.id}` : "/api/rules";
            await request(path, { method: this.ruleDialog.editing ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
            this.closeRuleForm(); await this.loadRules(); notify(this.ruleDialog.editing ? "规则已更新" : "规则已创建", "success");
          } catch (error) { notify(error.message, "error"); }
          finally { this.busy = false; }
        },
        async removeRule(rule) {
          if (!window.confirm(`确定删除规则“${rule.name}”吗？`)) return;
          this.busy = true;
          try { await request(`/api/rules/${rule.id}`, { method: "DELETE" }); await this.loadRules(); notify("规则已删除", "success"); }
          catch (error) { notify(error.message, "error"); }
          finally { this.busy = false; }
        },
      },
      mounted() { this.loadTemplate(); this.loadRules(); },
    });
    app.mount("#rules-app");
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
