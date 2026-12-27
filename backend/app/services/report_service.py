"""Comprehensive PDF Report Generator (ReportLab + Matplotlib/Seaborn charts) & Exports."""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.config import settings
from app.models import MLModelRun, ReportRecord
from app.services.analytics_service import compute_overview_dashboard, compute_satisfaction_intelligence
from app.services.cleaning_service import get_cleaning_history
from app.services.eda_service import generate_eda_report
from app.services.filtering import get_dataset_and_df
from app.services.insights_service import compute_verified_findings, generate_rule_based_insights
from app.utils.security import safe_resolve_path
from app.utils.stats_helpers import clean_json


# Enterprise White & Blue Palette for Matplotlib figures
PRIMARY_BLUE = "#2563EB"
DARK_NAVY = "#102A56"
SECONDARY_BLUE = "#60A5FA"
BORDER_COLOR = "#E5EAF3"
TEXT_PRIMARY = "#14213D"
TEXT_SECONDARY = "#64748B"


def _style_ax(ax, title: str, xlabel: str = "", ylabel: str = "") -> None:
    ax.set_title(title, fontsize=11, fontweight="bold", color=DARK_NAVY, pad=10)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=9, color=TEXT_SECONDARY)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9, color=TEXT_SECONDARY)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors=TEXT_PRIMARY, labelsize=8)
    ax.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")


def _render_chart_png(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return buf


def render_backend_chart_png(
    db: Session,
    dataset_id: str,
    chart_key: str,
    version: str = "original",
    model_id: Optional[str] = None,
) -> bytes:
    """Render high-DPI Matplotlib/Seaborn PNG chart for direct download or PDF embedding."""
    _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, version)
    overview = compute_overview_dashboard(df, role_map, col_profiles)
    charts = overview.get("charts", {})

    fig, ax = plt.subplots(figsize=(6.8, 3.6))

    if chart_key == "csat_distribution" and charts.get("csat_distribution"):
        rows = charts["csat_distribution"]
        ax.bar([r["score"] for r in rows], [r["count"] for r in rows], color=PRIMARY_BLUE, width=0.6)
        _style_ax(ax, "CSAT Score Distribution", "Score", "Interactions")
    elif chart_key == "channel_volume" and charts.get("interactions_by_channel"):
        rows = charts["interactions_by_channel"][:10]
        ax.barh([r["channel"] for r in reversed(rows)], [r["count"] for r in reversed(rows)], color=PRIMARY_BLUE)
        _style_ax(ax, "Customer Interactions by Channel", "Interactions", "")
    elif chart_key == "category_satisfaction" and charts.get("satisfaction_by_category"):
        rows = [r for r in charts["satisfaction_by_category"] if r.get("avg_csat") is not None][:12]
        if rows:
            ax.barh([r["category"][:28] for r in reversed(rows)], [r["avg_csat"] for r in reversed(rows)], color=SECONDARY_BLUE)
            _style_ax(ax, "Average Satisfaction by Issue Category", "Avg CSAT", "")
        else:
            ax.text(0.5, 0.5, "CSAT not mapped for category chart", ha="center", va="center")
    elif chart_key == "confusion_matrix" and model_id:
        run = db.query(MLModelRun).filter(MLModelRun.id == model_id).first()
        met = (run.metrics_json or {}) if run else {}
        cm = met.get("confusion_matrix")
        labels = met.get("class_names") or []
        if cm:
            sns.heatmap(np.array(cm), annot=True, fmt="d", cmap="Blues", xticklabels=labels, yticklabels=labels, ax=ax, cbar=False)
            _style_ax(ax, f"Confusion Matrix — {run.display_name}", "Predicted Class", "Actual Class")
        else:
            ax.text(0.5, 0.5, "Confusion matrix unavailable", ha="center", va="center")
    elif chart_key == "feature_importance" and model_id:
        run = db.query(MLModelRun).filter(MLModelRun.id == model_id).first()
        exp = (run.explainability_json or {}) if run else {}
        imp = (exp.get("permutation_importance") or exp.get("native_importance") or [])[:10]
        if imp:
            key = "importance_mean" if "importance_mean" in imp[0] else "importance"
            ax.barh([r["feature"][:28] for r in reversed(imp)], [r[key] for r in reversed(imp)], color=DARK_NAVY)
            _style_ax(ax, f"Top Predictive Features — {run.display_name}", "Importance Score", "")
        else:
            ax.text(0.5, 0.5, "Feature importance unavailable", ha="center", va="center")
    else:
        ax.text(0.5, 0.5, f"No data available for chart '{chart_key}'", ha="center", va="center", color=TEXT_SECONDARY)
        ax.axis("off")

    return _render_chart_png(fig).getvalue()


def _rl_table(data: List[List[str]], col_widths: Optional[List[float]] = None) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(DARK_NAVY)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.5),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor(TEXT_PRIMARY)),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return tbl


def generate_executive_pdf_report(
    db: Session,
    dataset_id: str,
    dataset_version: str = "original",
    model_id: Optional[str] = None,
    min_agent_samples: int = 20,
) -> Dict[str, Any]:
    """Generate complete 15-section executive PDF report grounded strictly in actual completed analysis."""
    dataset, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, dataset_version)
    overview = compute_overview_dashboard(df, role_map, col_profiles)
    eda = generate_eda_report(df, role_map, col_profiles)
    csat_intel = compute_satisfaction_intelligence(df, role_map, min_agent_samples=min_agent_samples)
    cleaning_hist = get_cleaning_history(db, dataset_id)
    verified_facts = compute_verified_findings(db, dataset_id, df, role_map, col_profiles, min_agent_samples)
    insights = generate_rule_based_insights(verified_facts)

    all_models = (
        db.query(MLModelRun)
        .filter(MLModelRun.dataset_id == dataset_id, MLModelRun.status == "completed")
        .order_by(MLModelRun.is_selected.desc(), MLModelRun.created_at.desc())
        .all()
    )
    focus_model = None
    if model_id:
        focus_model = next((m for m in all_models if m.id == model_id), None)
    if focus_model is None and all_models:
        focus_model = all_models[0]

    report_id = str(uuid.uuid4())
    pdf_filename = f"Flipkart_CSAT_Report_{dataset.id[:8]}_{report_id[:6]}.pdf"
    pdf_path = safe_resolve_path(settings.reports_dir, pdf_filename)

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontSize=16, textColor=colors.HexColor(DARK_NAVY), spaceAfter=8)
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=12.5, textColor=colors.HexColor(PRIMARY_BLUE), spaceBefore=10, spaceAfter=5)
    body = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9.5, leading=13.5, textColor=colors.HexColor(TEXT_PRIMARY), spaceAfter=6)
    muted = ParagraphStyle("Muted", parent=styles["Normal"], fontSize=8.5, leading=11.5, textColor=colors.HexColor(TEXT_SECONDARY), spaceAfter=5)

    story: List[Any] = []

    # 1. Project Overview
    story.append(Paragraph("Flipkart Customer Service Satisfaction Intelligence Report", h1))
    story.append(Paragraph(
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} | Dataset: <b>{dataset.name}</b> ({dataset_version} version) | "
        f"Rows: {len(df):,} | Columns: {df.shape[1]}",
        muted,
    ))
    story.append(Spacer(1, 0.1 * inch))
    story.append(Paragraph("1. Project Overview", h2))
    story.append(Paragraph(
        "This automated intelligence report summarizes observed customer service interaction volume, satisfaction performance, "
        "exploratory statistical diagnostics, preprocessing audit history, machine learning benchmark results, and verified operational recommendations.",
        body,
    ))

    # 2. Dataset Description
    story.append(Paragraph("2. Dataset Description", h2))
    prof = dataset.cleaned_profile_json if (dataset_version == "cleaned" and dataset.cleaned_profile_json) else dataset.profile_json
    tg = (prof or {}).get("type_groups", {})
    story.append(Paragraph(
        f"Source File: <b>{dataset.original_filename}</b> | Encoding: {dataset.encoding} | Delimiter: '{dataset.delimiter}' | "
        f"Numerical: {len(tg.get('numerical', []))}, Categorical: {len(tg.get('categorical', []))}, "
        f"Datetime: {len(tg.get('datetime', []))}, Text: {len(tg.get('text', []))}, Identifier: {len(tg.get('identifier', []))}.",
        body,
    ))

    # 3. Dataset Quality Report
    story.append(Paragraph("3. Dataset Quality Report", h2))
    q_rows = [
        ["Metric", "Value", "Metric", "Value"],
        ["Completeness Score", f"{(prof or {}).get('completeness_pct', 0)}%", "Quality Score", f"{(prof or {}).get('quality_score', 0)}/100"],
        ["Duplicate Rows", f"{(prof or {}).get('duplicate_row_count', 0):,}", "Missing Rows", f"{(prof or {}).get('missing_rows_count', 0):,}"],
        ["IQR Outliers", f"{(prof or {}).get('total_outliers_iqr', 0):,}", "Constant Columns", f"{len((prof or {}).get('constant_columns', []))}"],
    ]
    story.append(_rl_table(q_rows, col_widths=[1.6 * inch, 1.5 * inch, 1.6 * inch, 1.5 * inch]))

    # 4. Exploratory Data Analysis
    story.append(Paragraph("4. Exploratory Data Analysis", h2))
    num_list = eda.get("numerical") or []
    if num_list:
        eda_tbl = [["Numerical Feature", "Mean", "Median", "Std Dev", "Min", "Max", "Skew"]]
        for n in num_list[:8]:
            if not n.get("empty"):
                eda_tbl.append([
                    str(n["column"])[:24], str(n["mean"]), str(n["median"]),
                    str(n["std"]), str(n["min"]), str(n["max"]), str(n["skewness"]),
                ])
        story.append(_rl_table(eda_tbl))
    else:
        story.append(Paragraph("No numerical columns available for summary statistics.", muted))

    # Embedded CSAT & Channel charts
    charts_dict = overview.get("charts", {})
    if charts_dict.get("csat_distribution"):
        png_bytes = render_backend_chart_png(db, dataset_id, "csat_distribution", dataset_version)
        story.append(Spacer(1, 0.1 * inch))
        story.append(RLImage(io.BytesIO(png_bytes), width=5.8 * inch, height=3.0 * inch))

    # 5. Statistical Findings
    story.append(Paragraph("5. Statistical Findings", h2))
    rels = (eda.get("target_relationships") or [])[:6]
    if rels:
        rel_tbl = [["Feature", "Type", "Association Metric", "Value", "p-value"]]
        for r in rels:
            val = r.get("spearman_rho", r.get("eta", r.get("cramers_v", "")))
            rel_tbl.append([str(r["feature"])[:26], str(r["feature_type"]), str(r["metric"]), str(val), str(r.get("p_value", "N/A"))])
        story.append(_rl_table(rel_tbl))
    else:
        story.append(Paragraph("Target relationships will populate once a satisfaction target column is mapped.", muted))

    # 6. Customer Satisfaction Analysis
    story.append(Paragraph("6. Customer Satisfaction Analysis", h2))
    kpis = overview.get("kpis", {})
    csat_k = kpis.get("csat", {})
    if csat_k.get("available") and not csat_k.get("is_categorical"):
        story.append(Paragraph(
            f"Average {csat_k.get('column')}: <b>{csat_k.get('avg_csat')}</b> | Median: <b>{csat_k.get('median_csat')}</b> | "
            f"Satisfaction Rate: <b>{csat_k.get('satisfaction_rate_pct')}%</b> | Low Satisfaction Count: <b>{csat_k.get('low_satisfaction_count'):,}</b>.",
            body,
        ))
    if charts_dict.get("interactions_by_channel"):
        png_ch = render_backend_chart_png(db, dataset_id, "channel_volume", dataset_version)
        story.append(RLImage(io.BytesIO(png_ch), width=5.8 * inch, height=2.9 * inch))
    ch_rows = (csat_intel.get("channels") or [])[:8]
    if ch_rows:
        ch_tbl = [["Channel", "Volume", "Share %", "Avg CSAT", "Avg Handling Time"]]
        for c in ch_rows:
            ch_tbl.append([str(c["name"]), f"{c['interaction_count']:,}", f"{c['volume_share_pct']}%", str(c.get("avg_csat", "N/A")), str(c.get("avg_handling_time", "N/A"))])
        story.append(Spacer(1, 0.08 * inch))
        story.append(_rl_table(ch_tbl))

    # 7. Data Preprocessing Methodology
    story.append(Paragraph("7. Data Preprocessing Methodology", h2))
    steps = cleaning_hist.get("steps") or []
    if steps:
        for st in steps[:10]:
            details = "; ".join((st.get("summary") or {}).get("details", []))
            story.append(Paragraph(f"• Step {st['step_order']} ({st['operation']}): {details}", body))
    else:
        story.append(Paragraph("No manual cleaning steps applied; ML pipelines perform in-fold imputation, scaling, and encoding solely on training data.", body))

    # 8–12. Machine Learning Section
    story.append(PageBreak())
    story.append(Paragraph("8. ML Model Configurations & Leakage Safeguards", h2))
    if all_models:
        cfg = focus_model.config_json or {}
        story.append(Paragraph(
            f"Target: <b>{focus_model.target_column}</b> | Split: {cfg.get('split_strategy', 'stratified')} (test_size={cfg.get('test_size', 0.2)}, seed={cfg.get('random_seed', 42)}) | "
            f"CV Folds: {cfg.get('cv_folds', 5)} | Leakage Safeguards: Unique IDs & post-outcome columns excluded; preprocessing fitted strictly inside training folds.",
            body,
        ))

        story.append(Paragraph("9. Model Comparison", h2))
        comp_tbl = [["Model", "Accuracy", "Macro F1", "Weighted F1", "ROC-AUC", "CV Macro F1", "Selected"]]
        for m in all_models:
            met = m.metrics_json or {}
            cv_m = (met.get("cv") or {}).get("mean_f1_macro", "N/A")
            comp_tbl.append([
                m.display_name[:22],
                str(met.get("accuracy", "")),
                str(met.get("f1_macro", "")),
                str(met.get("f1_weighted", "")),
                str(met.get("roc_auc", "N/A")),
                str(cv_m),
                "Champion" if m.is_selected else "-",
            ])
        story.append(_rl_table(comp_tbl))
        if focus_model.selection_reason:
            story.append(Spacer(1, 0.06 * inch))
            story.append(Paragraph(f"<b>Selection Justification:</b> {focus_model.selection_reason}", body))

        story.append(Paragraph(f"10. Held-Out Evaluation Metrics ({focus_model.display_name})", h2))
        creport = (focus_model.metrics_json or {}).get("classification_report") or {}
        cls_names = (focus_model.metrics_json or {}).get("class_names") or []
        if cls_names and creport:
            rep_tbl = [["Class", "Precision", "Recall", "F1-Score", "Support"]]
            for cname in cls_names:
                cdict = creport.get(cname, {})
                rep_tbl.append([
                    str(cname),
                    f"{cdict.get('precision', 0):.3f}",
                    f"{cdict.get('recall', 0):.3f}",
                    f"{cdict.get('f1-score', 0):.3f}",
                    str(int(cdict.get("support", 0))),
                ])
            story.append(_rl_table(rep_tbl))

        story.append(Paragraph("11. Confusion Matrix (Held-Out Test Set)", h2))
        cm_png = render_backend_chart_png(db, dataset_id, "confusion_matrix", dataset_version, focus_model.id)
        story.append(RLImage(io.BytesIO(cm_png), width=5.0 * inch, height=2.9 * inch))

        story.append(Paragraph("12. Feature Importance & Explainability", h2))
        fi_png = render_backend_chart_png(db, dataset_id, "feature_importance", dataset_version, focus_model.id)
        story.append(RLImage(io.BytesIO(fi_png), width=5.6 * inch, height=2.9 * inch))
        story.append(Paragraph(
            "Note: Permutation importance and feature attributions quantify predictive value within the trained model and do not establish causal proof.",
            muted,
        ))
    else:
        story.append(Paragraph("No completed ML models trained yet for this dataset. Train models in the ML Laboratory to populate Sections 8-12.", muted))
        story.append(Paragraph("9. Model Comparison — Pending model training.", muted))
        story.append(Paragraph("10. Evaluation Metrics — Pending model training.", muted))
        story.append(Paragraph("11. Confusion Matrices — Pending model training.", muted))
        story.append(Paragraph("12. Feature Importance — Pending model training.", muted))

    # 13. Business Insights
    story.append(Paragraph("13. Business Insights", h2))
    for card in insights.get("summary_cards") or []:
        story.append(Paragraph(f"• <b>{card['title']} ({card['metric']}):</b> {card['detail']}", body))

    # 14. Recommendations
    story.append(Paragraph("14. Recommendations", h2))
    for rec in insights.get("recommendations") or []:
        story.append(Paragraph(f"• {rec}", body))

    # 15. Conclusion
    story.append(Paragraph("15. Conclusion", h2))
    story.append(Paragraph(
        f"This report synthesized {len(df):,} interactions from '{dataset.name}'. Operational teams should focus interventions "
        "on the lowest-scoring channels and issue categories identified above, monitor statistically reliable agent cohorts, "
        "and continuously validate ML predictions against live held-out customer feedback.",
        body,
    ))

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        rightMargin=0.6 * inch,
        leftMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
    )
    doc.build(story)

    rec_row = ReportRecord(
        id=report_id,
        dataset_id=dataset_id,
        model_id=focus_model.id if focus_model else None,
        filename=pdf_filename,
        file_path=str(pdf_path),
        sections_json=[
            "Project Overview", "Dataset Description", "Dataset Quality Report", "Exploratory Data Analysis",
            "Statistical Findings", "Customer Satisfaction Analysis", "Data Preprocessing Methodology",
            "ML Model Configurations", "Model Comparison", "Evaluation Metrics", "Confusion Matrices",
            "Feature Importance", "Business Insights", "Recommendations", "Conclusion",
        ],
    )
    db.add(rec_row)
    db.commit()

    return clean_json({
        "report_id": report_id,
        "filename": pdf_filename,
        "file_path": str(pdf_path),
        "sections": rec_row.sections_json,
        "created_at": rec_row.created_at.isoformat(),
    })
