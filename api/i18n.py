"""
i18n.py — UI strings for Gaia Acquisition Platform
Single language: English (en).

Usage in routers:
    from i18n import make_t
    t = make_t()
    return templates.TemplateResponse("page.html", {"request": request, "t": t, "lang": "en"})

Usage in Jinja2 templates:
    {{ t("nav.datasources") }}
    {{ t("common.save") }}

Keys are organised by area:
    nav.*         — navigation bar
    common.*      — generic UI labels (save, cancel, edit …)
    period.*      — time period / sampling selectors
    export.*      — data export wizard (gaia_live)
    summary.*     — summary export (gaia_summary)
    status.*      — system status page
    ds.*          — datasources page (list, row, form, preview panel)
    live.*        — live display settings page
    policy.*      — data policy / retention / summary rules
    admin.*       — user management
"""
from __future__ import annotations
from typing import Callable
from fastapi import Request

# ---------------------------------------------------------------------------
# English strings (single dictionary — no multilang overhead)
# ---------------------------------------------------------------------------

_STRINGS: dict[str, str] = {
    # ── Navbar ───────────────────────────────────────────────────────────
    "nav.brand":              "Gaia Acquisition",
    "nav.system_status":      "System Status",
    "nav.ingestor_data":      "Ingestor & Data",
    "nav.datasources":        "Data Sources",
    "nav.data_export":        "Data Export",
    "nav.summary_export":     "Summary Export",
    "nav.live_display":       "Live Display",
    "nav.data_policy":        "Data Policy",
    "nav.dashboards":         "Dashboards",
    "nav.admin":              "Admin",
    "nav.users":              "Users",
    "nav.logout":             "Logout",

    # ── Common UI ────────────────────────────────────────────────────────
    "common.save":            "Save",
    "common.cancel":          "Cancel",
    "common.back":            "← Back",
    "common.next":            "Next →",
    "common.download":        "⬇ Download",
    "common.edit":            "Edit",
    "common.delete":          "Delete",
    "common.yes":             "Yes",
    "common.no":              "No",
    "common.loading":         "Loading…",
    "common.error":           "Error",
    "common.success":         "Operation completed",
    "common.confirm_delete":  "Confirm deletion?",
    "common.active":          "Active",
    "common.inactive":        "Inactive",
    "common.enabled":         "enabled",
    "common.disabled":        "disabled",
    "common.select_all":      "Select all",
    "common.deselect_all":    "Deselect all",
    "common.no_data":         "No data available",
    "common.select":          "Select…",
    "common.never":           "Never",
    "common.days":            "days",
    "common.updated":         "Updated",
    "common.name":            "Name",
    "common.description":     "Description",
    "common.notes":           "Notes",
    "common.status":          "Status",
    "common.actions":         "Actions",
    "common.new":             "+ New",
    "common.save_changes":    "Save changes",
    "common.create":          "Create",
    "common.run_now":         "Run now",
    "common.readonly":        "Read-only",
    "common.optional":        "optional",

    # ── Time period ──────────────────────────────────────────────────────
    "period.start":           "Start date/time",
    "period.end":             "End date/time",
    "period.duration":        "Selected duration",
    "period.utc_note":        "Time interpreted as UTC",
    "period.quick":           "Quick:",
    "period.last_1h":         "1h",
    "period.last_6h":         "6h",
    "period.last_24h":        "24h",
    "period.last_7d":         "7 days",
    "period.last_30d":        "30 days",
    "period.interval":        "Sampling interval",
    "period.format":          "Output format",
    "period.interval_note":   "Aggregated value per interval (raw = all points)",
    "period.required":        "Specify start and end date before continuing.",

    # ── Data Export (gaia_live) ──────────────────────────────────────────
    "export.title":           "Data Export",
    "export.step1_label":     "Period & Format",
    "export.step2_label":     "Parameters",
    "export.step3_label":     "Download",
    "export.step1_desc":      "Step 1 of 2 — Define period and format",
    "export.step2_desc":      "Step 2 of 2 — Select parameters to export",
    "export.no_channels":     "Select at least one parameter before downloading.",
    "export.no_data_influx":  "No data available in InfluxDB",
    "export.no_data_hint":    "Check that the ingestor is running and data sources are configured.",
    "export.selected":        "{n} parameters selected",
    "export.selected_one":    "1 parameter selected",
    "export.selected_zero":   "0 parameters selected",
    "export.aggregation":     "Aggregation",
    "export.data_ok":         "Data available in period",
    "export.data_empty":      "No data in period",
    "export.data_checking":   "Checking…",
    "export.download_btn":    "⬇ Download file",
    "export.modify":          "✎ Edit period",

    # ── Summary Export (gaia_summary) ────────────────────────────────────
    "summary.title":          "Summary Export",
    "summary.desc":           "Export aggregated data from gaia_summary",
    "summary.select_rule":    "Select aggregation rule",
    "summary.no_rules":       "No active rules.",
    "summary.no_rules_hint":  "Configure rules in Admin → Data Policy.",
    "summary.rule_info":      "Rule information",
    "summary.measurement":    "Measurement",
    "summary.agg_function":   "Function",
    "summary.agg_window":     "Window",
    "summary.fields":         "Fields",
    "summary.download_btn":   "⬇ Download summary",
    "summary.no_rule_sel":    "Select a rule before proceeding.",
    "summary.source":         "Source",
    "summary.dest":           "Destination",

    # ── System Status ────────────────────────────────────────────────────
    "status.title":           "System Status",
    "status.autorefresh":     "auto-refresh 30s",
    "status.influxdb":        "InfluxDB",
    "status.influx_ok":       "Operational v{ver}",
    "status.influx_err":      "Unreachable",
    "status.open_ui":         "Open InfluxDB UI ↗",
    "status.last_nmea":       "Last NMEA data:",
    "status.no_nmea":         "No NMEA data in last 24h",
    "status.cpu":             "CPU",
    "status.ram":             "RAM Memory",
    "status.disk":            "Disk Space",
    "status.usage":           "Usage",
    "status.load_1m":         "Load 1m",
    "status.load_5m":         "Load 5m",
    "status.load_15m":        "Load 15m",
    "status.processes":       "Processes",
    "status.total":           "Total",
    "status.used":            "Used",
    "status.mount":           "Mount",
    "status.device":          "Device",
    "status.free":            "Free",
    "status.docker_vols":     "Docker Volumes",
    "status.vol_name":        "Volume",
    "status.vol_size":        "Size on disk",
    "status.vol_filesystem":  "Host filesystem",
    "status.vol_refs":        "Containers",
    "status.no_docker_vols":  "Cannot read Docker volumes.",

    # ── Datasources ──────────────────────────────────────────────────────
    "ds.title":               "NMEA Datasources",
    "ds.subtitle":            "Status updated by ingestor every 30s. "
                              "🟢 active = data received  "
                              "🟡 idle = no data >60s  "
                              "🔴 error = socket error",
    "ds.new":                 "+ New Source",
    "ds.none":                "No sources configured.",
    "ds.col_name":            "Name",
    "ds.col_protocol":        "Protocol",
    "ds.col_host":            "Host",
    "ds.col_port":            "Port",
    "ds.col_parser":          "Parser",
    "ds.col_status":          "Status",
    "ds.col_total_msg":       "Total msg",
    "ds.rt_receiving":        "Receiving data",
    "ds.rt_idle":             "No data >60s",
    "ds.rt_error":            "Adapter error",
    "ds.rt_waiting":          "Waiting for ingestor poll",
    "ds.last_seen":           "last:",
    "ds.preview_title":       "📊 Last 10 records",
    "ds.preview_source":      "source:",
    "ds.preview_loading":     "Loading…",
    "ds.preview_no_data":     "No data in last 24h for this source.",
    "ds.btn_raw":             "Raw",
    "ds.btn_parsed":          "Parsed",
    "ds.btn_edit":            "Edit",
    "ds.btn_disable":         "Disable",
    "ds.btn_enable":          "Enable",
    # Form
    "ds.form_new":            "New NMEA Source",
    "ds.form_edit":           "Edit: {name}",
    "ds.field_name":          "Name *",
    "ds.field_name_hint":     "Unique identifier used as source_id in InfluxDB tags.",
    "ds.field_protocol":      "Protocol *",
    "ds.field_host":          "Source IP *",
    "ds.field_host_hint":     "Use 0.0.0.0 to accept from any host (broadcast).",
    "ds.field_port":          "UDP/TCP Port *",
    "ds.field_parser":        "Parser hint",
    "ds.field_parser_hint":   "Leave blank for auto-detect from sentence ID.",
    "ds.field_desc":          "Description",
    "ds.field_notes":         "Notes",
    "ds.save_new":            "Create Source",
    "ds.save_edit":           "Save Changes",

    # ── Live Display Settings ─────────────────────────────────────────────
    "live.title":             "Live Display Settings",
    "live.subtitle":          "Select up to {max} fields to show in the live bar. "
                              "This configuration is global and shared by all users.",
    "live.saved":             "✓ Configuration saved successfully.",
    "live.readonly_warn":     "Read-only — only admin and chief scientist can edit live fields.",
    "live.active_fields":     "Active fields ({n}/{max})",
    "live.no_fields":         "No fields configured. Select one from the catalog below.",
    "live.catalog_title":     "InfluxDB field catalog",
    "live.catalog_hint":      "select up to {max} fields",
    "live.counter":           "{n}/{max} selected",
    "live.no_catalog":        "No fields available in InfluxDB.",
    "live.no_catalog_hint":   "Check that the ingestor is receiving data.",
    "live.max_alert":         "You can select at most {max} fields.",
    "live.active_count":      "{n} active",
    "live.save_btn":          "Save configuration",

    # ── Data Policy ───────────────────────────────────────────────────────
    "policy.title":           "Data Policy Manager",
    "policy.subtitle":        "InfluxDB retention and aggregation rules gaia_live → gaia_summary",
    "policy.retention_title": "🕐 Retention Policies (InfluxDB)",
    "policy.retention_hint":  "How many days data is kept in each bucket. "
                              "0 = keep forever. "
                              "Changes are applied immediately via the InfluxDB API.",
    "policy.indefinite":      "∞ forever",
    "policy.influx_days":     "InfluxDB: {n}d",
    "policy.save_retention":  "Save",
    "policy.rules_title":     "📊 Summary Rules",
    "policy.rules_hint":      "aggregation gaia_live → gaia_summary",
    "policy.new_rule":        "+ New Rule",
    "policy.col_name":        "Name",
    "policy.col_source":      "Source",
    "policy.col_fields":      "Fields",
    "policy.col_function":    "Function",
    "policy.col_window":      "Window",
    "policy.col_dest":        "Destination",
    "policy.col_status":      "Status",
    "policy.col_last_run":    "Last run",
    "policy.col_actions":     "Actions",
    "policy.rule_active":     "Active",
    "policy.rule_inactive":   "Inactive",
    "policy.no_rules":        "No rules configured.",
    "policy.create_first":    "Create first rule →",
    "policy.scheduler_info":  "⏱ Scheduler: Active rules run automatically every hour. "
                              "Use ▶ to trigger a manual run immediately. "
                              "Aggregated data is stored in the gaia_summary bucket.",
    "policy.confirm_delete":  "Delete rule '{name}'?",
    "policy.updated_at":      "Updated:",
    # Rule form
    "policy.rf_new":          "New Summary Rule",
    "policy.rf_edit":         "Edit Summary Rule",
    "policy.rf_identity":     "Identity",
    "policy.rf_name":         "Name *",
    "policy.rf_name_hint":    "Unique slug identifier (letters, numbers, _ only)",
    "policy.rf_desc":         "Description",
    "policy.rf_source":       "Source",
    "policy.rf_source_hint":  "bucket: gaia_live",
    "policy.rf_measurement":  "Measurement *",
    "policy.rf_measurement_hint": "gaia_live measurement — loaded from InfluxDB",
    "policy.rf_fields":       "Fields *",
    "policy.rf_fields_hint":  "Comma-separated — use the exact InfluxDB field names",
    "policy.rf_filter":       "Flux filter (optional)",
    "policy.rf_filter_hint":  "Flux expression added to the filter. Leave blank to aggregate all sources.",
    "policy.rf_agg":          "Aggregation",
    "policy.rf_function":     "Function",
    "policy.rf_function_hint":"mean = average · min/max = extremes · last = last value · sum = total",
    "policy.rf_window":       "Time window",
    "policy.rf_dest":         "Destination",
    "policy.rf_dest_hint":    "bucket: gaia_summary",
    "policy.rf_dest_meas":    "Destination measurement *",
    "policy.rf_dest_conv":    "Convention: {measurement}_{window}  e.g. navigation_5m",
    "policy.rf_active":       "Rule active (executed by scheduler)",
    "policy.rf_save":         "Save changes",
    "policy.rf_create":       "Create rule",

    # ── Admin — User Management ───────────────────────────────────────────
    "admin.users_title":      "User Management",
    "admin.new_user":         "+ New User",
    "admin.col_username":     "Username",
    "admin.col_display":      "Display Name",
    "admin.col_email":        "Email",
    "admin.col_role":         "Role",
    "admin.col_status":       "Status",
    "admin.btn_disable":      "Disable",
    "admin.btn_enable":       "Enable",
    "admin.btn_reset_pwd":    "Reset pwd",
    "admin.you":              "(you)",
    "admin.new_password":     "New password",
    "admin.set_password":     "Set password",
    "admin.form_new_title":   "New User",
    "admin.field_username":   "Username *",
    "admin.field_display":    "Display Name *",
    "admin.field_email":      "Email",
    "admin.field_role":       "Role *",
    "admin.field_password":   "Initial Password *",
    "admin.btn_create":       "Create User",
}

# ---------------------------------------------------------------------------
# Public API  (backward-compatible: get_lang and make_t still exist)
# ---------------------------------------------------------------------------

DEFAULT_LANG = "en"


def get_lang(request: Request) -> str:  # noqa: ARG001
    """Always returns 'en' — single-language build."""
    return DEFAULT_LANG


def make_t(lang: str = DEFAULT_LANG) -> Callable[[str], str]:  # noqa: ARG001
    """Return a translation function t(key, **kwargs).
    Falls back to the bare key if a key is not found.
    Keyword arguments are interpolated with str.format().
    """
    def t(key: str, **kwargs) -> str:
        val = _STRINGS.get(key, key)
        return val.format(**kwargs) if kwargs else val
    return t
