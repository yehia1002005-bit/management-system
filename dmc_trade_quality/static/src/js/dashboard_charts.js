/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const coverageKeys = ["populated", "empty", "blocked", "restricted"];
const targetKeys = ["met", "missed"];
function count(value) {
    return Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

export function buildSegments(keys, values, total) {
    let offset = 0;
    return keys.map((key) => {
        const number = count(values[key]);
        const percent = total ? (100 * number) / total : 0;
        const segment = {
            key,
            count: number,
            percent: percent.toFixed(1) + "%",
            dash: percent + " " + (100 - percent),
            offset: -offset,
            width: "width:" + percent + "%",
        };
        offset += percent;
        return segment;
    });
}

const workspaceKeys = new Set(["area:inventory","area:hr","area:sales","area:purchase","area:logistics","area:transport","area:collections","area:finance","area:grc","area:construction","area:assets","area:manufacturing","audit","review","risk","quality","control"]);
const workspaceIcons = Object.freeze({
    "area:inventory":"fa-cubes", "area:hr":"fa-users", "area:sales":"fa-line-chart",
    "area:purchase":"fa-shopping-basket", "area:logistics":"fa-exchange", "area:transport":"fa-truck",
    "area:collections":"fa-credit-card", "area:finance":"fa-calculator", "area:grc":"fa-shield",
    "area:construction":"fa-building", "area:assets":"fa-wrench", "area:manufacturing":"fa-industry",
    audit:"fa-check-square-o", review:"fa-calendar-check-o", risk:"fa-exclamation-triangle",
    quality:"fa-certificate", control:"fa-balance-scale",
});
const tones = new Set(["neutral", "teal", "amber", "green", "red"]);
function parseOperations(values) {
    if (!Array.isArray(values)) return [];
    return values.filter(v => v && typeof v.title === "string" && typeof v.basis === "string").map((v, index) => {
        const total = count(v.total);
        const raw = Array.isArray(v.segments) ? v.segments : [];
        const segments = raw.filter(s => s && typeof s.label === "string" && tones.has(s.tone)).map((s, i) => ({
            key: i, label: s.label, tone: s.tone, count: count(s.count),
            width: "width:" + (total ? 100 * count(s.count) / total : 0) + "%",
        }));
        return { key: index, title: v.title, basis: v.basis, total, segments,
            unavailable: !!v.unavailable || segments.reduce((n, s) => n + s.count, 0) !== total };
    });
}
function parseCards(values) {
    if (!Array.isArray(values)) return [];
    return values.filter(v => v && workspaceKeys.has(v.key) && typeof v.title === "string" && v.coverage && v.targets).map(v => ({
        key: v.key, title: v.title, total: count(v.total),
        populated: count(v.coverage.populated), met: count(v.targets.met), eligible: count(v.targets.eligible),
        blocked: count(v.coverage.blocked) + count(v.coverage.restricted),
        icon: workspaceIcons[v.key],
        coveragePercent: count(v.total) ? (100 * count(v.coverage.populated) / count(v.total)).toFixed(0) + "%" : "—",
        coverageWidth: "width:" + (count(v.total) ? 100 * count(v.coverage.populated) / count(v.total) : 0) + "%",
    })).filter(v => v.populated <= v.total && v.met <= v.eligible && v.eligible <= v.populated);
}

export function parseDashboardChart(raw) {
    let data;
    try {
        data = JSON.parse(raw || "{}");
    } catch {
        return null;
    }
    if (!data || !data.coverage || !data.targets) {
        return null;
    }
    const total = count(data.total);
    const coverage = coverageKeys.map(key => count(data.coverage[key]));
    const target = targetKeys.map(key => count(data.targets[key]));
    const eligible = count(data.targets.eligible);
    if (coverage.reduce((a, b) => a + b, 0) !== total ||
        target.reduce((a, b) => a + b, 0) !== eligible ||
        eligible > coverage[0] ||
        count(data.targets.excluded) !== total - eligible) {
        return null;
    }
    return {
        operations: parseOperations(data.operations),
        cards: parseCards(data.cards),
        total,
        populated: coverage[0],
        eligible,
        excluded: total - eligible,
        coveragePercent: total ? (100 * coverage[0] / total).toFixed(1) + "%" : "—",
        targetPercent: eligible ? (100 * target[0] / eligible).toFixed(1) + "%" : "—",
        coverageSegments: buildSegments(coverageKeys, data.coverage, total),
        targetSegments: buildSegments(targetKeys, data.targets, eligible),
    };
}

export class DashboardCharts extends Component {
    static template = "dmc_trade_quality.DashboardCharts";
    static props = { ...standardFieldProps };
    setup() {
        this.actionService = useService("action");
        this.orm = useService("orm");
    }
    async openDepartment(key) {
        if (!workspaceKeys.has(key) || !this.props.record.resId) return;
        const action = await this.orm.call("dmc.trade.kpi.review", "action_open_workspace_from_review",
            [[this.props.record.resId], key]);
        if (action) return this.actionService.doAction(action);
    }
    get chartData() {
        return parseDashboardChart(this.props.record.data[this.props.name]);
    }
}
registry.category("fields").add("dmc_dashboard_charts", {
    component: DashboardCharts,
    supportedTypes: ["char"],
});
