"""AI Business Intelligence Engine: verified statistical facts + optional LLM narration + deterministic fallback."""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional

import httpx
import pandas as pd
from scipy import stats
from sqlalchemy.orm import Session

from app.config import get_effective_llm_config, get_effective_llm_secret, settings
from app.models import MLModelRun
from app.services.analytics_service import analyze_customer_remarks, infer_satisfaction_thresholds
from app.utils.stats_helpers import clean_json, correlation_ratio_eta, cramers_v_corrected, group_difference_pvalue


def compute_verified_findings(
    db: Session,
    dataset_id: str,
    df: pd.DataFrame,
    role_map: Dict[str, str],
    col_profiles: Dict[str, Dict[str, Any]],
    min_agent_samples: int = 20,
) -> Dict[str, Any]:
    """Compute strictly factual, verified statistical insights from actual data."""
    n_rows = int(len(df))
    if n_rows == 0:
        return clean_json({"empty": True})

    target_col = role_map.get("target_csat")
    target_num = pd.to_numeric(df[target_col], errors="coerce") if (target_col and target_col in df.columns) else None
    has_num_target = target_num is not None and int(target_num.notna().sum()) >= 5

    scale_info = infer_satisfaction_thresholds(target_num) if has_num_target else {"available": False}
    overall_avg = round(float(target_num.mean()), 3) if has_num_target else None
    overall_sat_rate = None
    if has_num_target and scale_info.get("available"):
        valid_t = target_num.dropna()
        overall_sat_rate = round(float((valid_t >= scale_info["high_threshold"]).mean() * 100.0), 2)

    # 1. Channel findings
    channel_finding: Dict[str, Any] = {"available": False}
    ch_col = role_map.get("channel")
    if ch_col and ch_col in df.columns and has_num_target:
        tmp = pd.DataFrame({"ch": df[ch_col].fillna("Missing").astype(str), "csat": target_num}).dropna(subset=["csat"])
        grp = tmp.groupby("ch", observed=True)["csat"].agg(["count", "mean", "median"]).reset_index()
        reliable_ch = grp[grp["count"] >= 5] if len(grp[grp["count"] >= 5]) >= 2 else grp
        if len(reliable_ch) >= 1:
            best = reliable_ch.sort_values("mean", ascending=False).iloc[0]
            worst = reliable_ch.sort_values("mean", ascending=True).iloc[0]
            pval = group_difference_pvalue(tmp["ch"], tmp["csat"])
            channel_finding = {
                "available": True,
                "best_channel": {"name": str(best["ch"]), "avg_csat": round(float(best["mean"]), 3), "count": int(best["count"])},
                "worst_channel": {"name": str(worst["ch"]), "avg_csat": round(float(worst["mean"]), 3), "count": int(worst["count"])},
                "kruskal_p_value": round(pval, 6) if pval is not None else None,
                "statistically_significant": bool(pval is not None and pval < 0.05),
            }

    # 2. Category findings
    category_finding: Dict[str, Any] = {"available": False}
    cat_col = role_map.get("category")
    if cat_col and cat_col in df.columns:
        tmp = pd.DataFrame({"cat": df[cat_col].fillna("Missing").astype(str)})
        if has_num_target:
            tmp["csat"] = target_num
            grp = tmp.dropna(subset=["csat"]).groupby("cat", observed=True)["csat"].agg(["count", "mean"]).reset_index()
            rel = grp[grp["count"] >= 5] if len(grp[grp["count"] >= 5]) >= 2 else grp
            if len(rel) >= 1:
                lowest = rel.sort_values("mean", ascending=True).iloc[0]
                highest = rel.sort_values("mean", ascending=False).iloc[0]
                most_vol = grp.sort_values("count", ascending=False).iloc[0]
                category_finding = {
                    "available": True,
                    "lowest_csat_category": {"name": str(lowest["cat"]), "avg_csat": round(float(lowest["mean"]), 3), "count": int(lowest["count"])},
                    "highest_csat_category": {"name": str(highest["cat"]), "avg_csat": round(float(highest["mean"]), 3), "count": int(highest["count"])},
                    "highest_volume_category": {"name": str(most_vol["cat"]), "count": int(most_vol["count"]), "avg_csat": round(float(most_vol["mean"]), 3)},
                }

    # 3. Handling time correlation
    ht_finding: Dict[str, Any] = {"available": False}
    ht_col = role_map.get("handling_time")
    if ht_col and ht_col in df.columns and has_num_target:
        ht_num = pd.to_numeric(df[ht_col], errors="coerce")
        paired = pd.DataFrame({"ht": ht_num, "csat": target_num}).dropna()
        if len(paired) >= 10 and paired["ht"].nunique() > 1 and paired["csat"].nunique() > 1:
            rho, pval = stats.spearmanr(paired["ht"], paired["csat"])
            low_thr = scale_info.get("low_threshold")
            high_thr = scale_info.get("high_threshold")
            avg_ht_low = float(paired.loc[paired["csat"] <= low_thr, "ht"].mean()) if low_thr is not None and (paired["csat"] <= low_thr).any() else None
            avg_ht_high = float(paired.loc[paired["csat"] >= high_thr, "ht"].mean()) if high_thr is not None and (paired["csat"] >= high_thr).any() else None
            ht_finding = {
                "available": True,
                "spearman_rho": round(float(rho), 4) if math.isfinite(float(rho)) else 0.0,
                "p_value": round(float(pval), 6) if math.isfinite(float(pval)) else None,
                "sample_size": int(len(paired)),
                "avg_ht_low_csat": round(avg_ht_low, 2) if avg_ht_low is not None else None,
                "avg_ht_high_csat": round(avg_ht_high, 2) if avg_ht_high is not None else None,
            }

    # 4. Associated drivers of CSAT (non-causal statistical associations)
    low_csat_drivers: List[Dict[str, Any]] = []
    if has_num_target:
        for col, prof in col_profiles.items():
            if col not in df.columns or col == target_col:
                continue
            dtype_k = prof.get("inferred_dtype")
            if dtype_k == "numerical":
                x = pd.to_numeric(df[col], errors="coerce")
                p = pd.DataFrame({"x": x, "y": target_num}).dropna()
                if len(p) >= 10 and p["x"].nunique() > 1:
                    rho, pv = stats.spearmanr(p["x"], p["y"])
                    if math.isfinite(float(rho)):
                        low_csat_drivers.append({
                            "feature": col,
                            "type": "numerical",
                            "statistic": "spearman_rho",
                            "value": round(float(rho), 4),
                            "strength": abs(float(rho)),
                            "p_value": round(float(pv), 6) if math.isfinite(float(pv)) else None,
                        })
            elif dtype_k == "categorical" and 2 <= df[col].nunique(dropna=True) <= 25:
                eta = correlation_ratio_eta(df[col], target_num)
                pv = group_difference_pvalue(df[col], target_num)
                if eta is not None:
                    low_csat_drivers.append({
                        "feature": col,
                        "type": "categorical",
                        "statistic": "correlation_ratio_eta",
                        "value": round(eta, 4),
                        "strength": eta,
                        "p_value": round(pv, 6) if pv is not None else None,
                    })
    low_csat_drivers.sort(key=lambda x: x["strength"], reverse=True)

    # 5. Agent & Shift & Tenure groups needing attention (with strict min sample size guard)
    agent_finding: Dict[str, Any] = {"available": False}
    ag_col = role_map.get("agent_name")
    if ag_col and ag_col in df.columns and has_num_target:
        tmp = pd.DataFrame({"ag": df[ag_col].dropna().astype(str), "csat": target_num}).dropna()
        grp = tmp.groupby("ag", observed=True)["csat"].agg(["count", "mean"]).reset_index()
        reliable_ag = grp[grp["count"] >= min_agent_samples].sort_values("mean", ascending=True)
        below_avg = reliable_ag[reliable_ag["mean"] < float(target_num.mean())] if overall_avg is not None else reliable_ag
        agent_finding = {
            "available": True,
            "min_sample_threshold": min_agent_samples,
            "total_agents": int(len(grp)),
            "reliable_agents_count": int(len(reliable_ag)),
            "attention_agents": [
                {"name": str(r["ag"]), "avg_csat": round(float(r["mean"]), 3), "interaction_count": int(r["count"])}
                for _, r in below_avg.head(5).iterrows()
            ],
        }

    shift_tenure: Dict[str, Any] = {}
    for role_key in ("agent_shift", "tenure_bucket"):
        c = role_map.get(role_key)
        if c and c in df.columns and has_num_target:
            tmp = pd.DataFrame({"dim": df[c].fillna("Missing").astype(str), "csat": target_num}).dropna(subset=["csat"])
            grp = tmp.groupby("dim", observed=True)["csat"].agg(["count", "mean"]).reset_index().sort_values("mean", ascending=True)
            shift_tenure[role_key] = [
                {"group": str(r["dim"]), "avg_csat": round(float(r["mean"]), 3), "count": int(r["count"])}
                for _, r in grp.iterrows()
            ]

    # 6. Feedback complaints NLP
    nlp_summary = analyze_customer_remarks(df, role_map.get("customer_remarks", ""), target_col)

    # 7. Selected ML Model summary
    selected_model = (
        db.query(MLModelRun)
        .filter(MLModelRun.dataset_id == dataset_id, MLModelRun.status == "completed")
        .order_by(MLModelRun.is_selected.desc(), MLModelRun.created_at.desc())
        .first()
    )
    ml_summary: Dict[str, Any] = {"available": False}
    if selected_model:
        met = selected_model.metrics_json or {}
        exp = selected_model.explainability_json or {}
        ml_summary = {
            "available": True,
            "model_name": selected_model.display_name,
            "target_column": selected_model.target_column,
            "accuracy": met.get("accuracy"),
            "f1_macro": met.get("f1_macro"),
            "f1_weighted": met.get("f1_weighted"),
            "roc_auc": met.get("roc_auc"),
            "top_predictive_features": (exp.get("permutation_importance") or exp.get("native_importance") or [])[:5],
        }

    return clean_json({
        "empty": False,
        "dataset_rows": n_rows,
        "target_column": target_col,
        "overall_avg_csat": overall_avg,
        "overall_satisfaction_rate_pct": overall_sat_rate,
        "scale_info": scale_info,
        "channel_finding": channel_finding,
        "category_finding": category_finding,
        "handling_time_finding": ht_finding,
        "associated_drivers": low_csat_drivers[:8],
        "agent_finding": agent_finding,
        "shift_tenure": shift_tenure,
        "feedback_nlp": nlp_summary,
        "ml_summary": ml_summary,
    })


def generate_rule_based_insights(facts: Dict[str, Any]) -> Dict[str, Any]:
    """Generate structured, verified business insights and recommendations purely in Python."""
    if facts.get("empty"):
        return {"available": False, "summary_cards": [], "recommendations": [], "llm_used": False}

    cards: List[Dict[str, str]] = []
    recommendations: List[str] = []

    if facts.get("overall_avg_csat") is not None:
        sat_txt = f" ({facts['overall_satisfaction_rate_pct']}% high satisfaction rate)" if facts.get("overall_satisfaction_rate_pct") is not None else ""
        cards.append({
            "title": "Overall Satisfaction Baseline",
            "metric": f"{facts['overall_avg_csat']} avg {facts.get('target_column', 'CSAT')}",
            "detail": f"Evaluated across {facts['dataset_rows']:,} filtered interactions{sat_txt}.",
            "severity": "info",
        })

    ch = facts.get("channel_finding", {})
    if ch.get("available"):
        best = ch["best_channel"]
        worst = ch["worst_channel"]
        sig = "statistically significant (p < 0.05)" if ch.get("statistically_significant") else "not statistically significant at p < 0.05"
        cards.append({
            "title": "Service Channel Performance Gap",
            "metric": f"{best['name']} ({best['avg_csat']}) vs {worst['name']} ({worst['avg_csat']})",
            "detail": f"Best channel is {best['name']} (n={best['count']:,}); lowest is {worst['name']} (n={worst['count']:,}). Group difference is {sig}.",
            "severity": "warning" if best["avg_csat"] - worst["avg_csat"] > 0.3 else "info",
        })
        if worst["name"] != best["name"]:
            recommendations.append(
                f"Audit operational workflows and escalation scripts in '{worst['name']}' (avg CSAT {worst['avg_csat']}, n={worst['count']:,}) against best-performing '{best['name']}' ({best['avg_csat']})."
            )

    cat = facts.get("category_finding", {})
    if cat.get("available"):
        low_c = cat["lowest_csat_category"]
        vol_c = cat["highest_volume_category"]
        cards.append({
            "title": "Issue Category Pain Point",
            "metric": f"{low_c['name']} ({low_c['avg_csat']} avg)",
            "detail": f"Lowest satisfaction category is '{low_c['name']}' (n={low_c['count']:,}). Highest ticket volume is '{vol_c['name']}' (n={vol_c['count']:,}, avg {vol_c['avg_csat']}).",
            "severity": "critical",
        })
        recommendations.append(
            f"Prioritize root-cause playbooks for '{low_c['name']}' (lowest avg CSAT {low_c['avg_csat']}) and streamline resolution templates for high-volume '{vol_c['name']}' ({vol_c['count']:,} tickets)."
        )

    ht = facts.get("handling_time_finding", {})
    if ht.get("available"):
        rho = ht["spearman_rho"]
        direction = "negatively" if rho < -0.05 else ("positively" if rho > 0.05 else "weakly")
        cards.append({
            "title": "Handling Time Association",
            "metric": f"Spearman ρ = {rho}",
            "detail": (
                f"Handling time is {direction} associated with satisfaction (n={ht['sample_size']:,}, p={ht['p_value']}). "
                + (f"Avg handling time: {ht['avg_ht_low_csat']} (low CSAT) vs {ht['avg_ht_high_csat']} (high CSAT)." if ht.get("avg_ht_low_csat") is not None else "")
            ),
            "severity": "warning" if abs(rho) >= 0.15 else "info",
        })

    nlp = facts.get("feedback_nlp", {})
    if nlp.get("available"):
        neg_pct = next((d["pct"] for d in nlp.get("sentiment_distribution", []) if d["sentiment"] == "Negative"), 0.0)
        top_neg = ", ".join(k["term"] for k in (nlp.get("negative_keywords") or [])[:5])
        cards.append({
            "title": "Customer Feedback Sentiment",
            "metric": f"{neg_pct}% Negative Remarks",
            "detail": f"Analyzed {nlp['evaluated_sample_size']:,} customer remarks ({nlp['method']}). Frequent terms in negative remarks: {top_neg or 'N/A'}.",
            "severity": "warning" if neg_pct >= 25 else "info",
        })
        if top_neg:
            recommendations.append(f"Address recurring customer verbatim pain points around: {top_neg}.")

    ag = facts.get("agent_finding", {})
    if ag.get("available") and ag.get("attention_agents"):
        first = ag["attention_agents"][0]
        cards.append({
            "title": "Coaching Focus (Sample-Guarded)",
            "metric": f"{len(ag['attention_agents'])} groups flagged (n >= {ag['min_sample_threshold']})",
            "detail": f"Lowest reliable-sample agent: {first['name']} (avg {first['avg_csat']}, n={first['interaction_count']}). Low-sample agents are excluded from ranking.",
            "severity": "warning",
        })
        recommendations.append(
            f"Target coaching toward reliable-sample agents below team mean (starting with {first['name']}, avg {first['avg_csat']}, n={first['interaction_count']}) while ignoring small-sample noise (<{ag['min_sample_threshold']} tickets)."
        )

    ml = facts.get("ml_summary", {})
    if ml.get("available"):
        top_feats = ", ".join(f["feature"] for f in (ml.get("top_predictive_features") or [])[:3])
        cards.append({
            "title": "Predictive ML Benchmark",
            "metric": f"{ml['model_name']}: {ml['f1_macro']} Macro F1",
            "detail": f"Held-out Weighted F1={ml['f1_weighted']}, Accuracy={ml['accuracy']}. Top predictive features: {top_feats or 'N/A'} (predictive association, not causation).",
            "severity": "info",
        })

    if not recommendations:
        recommendations.append("Upload and map target CSAT, channel, category, and handling time columns to unlock targeted operational recommendations.")

    return clean_json({
        "available": True,
        "llm_used": False,
        "llm_status": get_effective_llm_config(),
        "summary_cards": cards,
        "recommendations": recommendations,
        "verified_facts": facts,
    })


def _call_optional_llm(prompt: str, verified_facts: Dict[str, Any]) -> Optional[str]:
    """Call external LLM only when configured, grounding strictly in verified JSON facts."""
    provider, api_key, model = get_effective_llm_secret()
    if not provider or provider == "none" or not api_key:
        return None

    system_msg = (
        "You are a Principal Customer Experience Data Scientist. "
        "Explain ONLY the verified statistical numbers provided in the JSON below. "
        "NEVER invent numbers, percentages, sample sizes, or causal claims. "
        "Explicitly distinguish statistical association from causation."
    )
    user_msg = f"VERIFIED_STATISTICS_JSON:\n{json.dumps(verified_facts, default=str)[:9000]}\n\nQUESTION_OR_TASK:\n{prompt}"

    try:
        with httpx.Client(timeout=20.0) as client:
            if provider == "gemini":
                mdl = model or "gemini-2.0-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
                resp = client.post(url, json={
                    "contents": [{"parts": [{"text": f"{system_msg}\n\n{user_msg}"}]}],
                    "generationConfig": {"temperature": 0.2, "maxOutputTokens": 700},
                })
                resp.raise_for_status()
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
            elif provider in ("openai", "groq"):
                base_url = "https://api.openai.com/v1/chat/completions" if provider == "openai" else "https://api.groq.com/openai/v1/chat/completions"
                mdl = model or ("gpt-4o-mini" if provider == "openai" else "llama-3.3-70b-versatile")
                resp = client.post(
                    base_url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": mdl,
                        "temperature": 0.2,
                        "messages": [
                            {"role": "system", "content": system_msg},
                            {"role": "user", "content": user_msg},
                        ],
                    },
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]
    except Exception:
        return None
    return None


def answer_business_question(
    question: str,
    facts: Dict[str, Any],
) -> Dict[str, Any]:
    """Answer natural language analytics questions strictly from verified Python metrics (with optional LLM polish)."""
    if facts.get("empty"):
        return clean_json({"answer": "No matching records exist under the current filters.", "llm_used": False, "evidence": {}})

    # Optional LLM narrative first, always verified against fallback
    llm_answer = _call_optional_llm(question, facts)
    if llm_answer:
        return clean_json({"answer": llm_answer, "llm_used": True, "evidence": facts})

    q = question.lower()
    parts: List[str] = []

    if "channel" in q:
        ch = facts.get("channel_finding", {})
        if ch.get("available"):
            b, w = ch["best_channel"], ch["worst_channel"]
            parts.append(
                f"Across service channels, **{b['name']}** achieves the highest average {facts.get('target_column', 'CSAT')} "
                f"at **{b['avg_csat']}** (n={b['count']:,}), while **{w['name']}** is lowest at **{w['avg_csat']}** (n={w['count']:,}). "
                f"Kruskal-Wallis test p-value = {ch.get('kruskal_p_value')}."
            )
        else:
            parts.append("Channel performance requires both a mapped service channel column and a numerical CSAT target.")

    if any(k in q for k in ("category", "complaint", "issue", "lowest satisfaction")):
        cat = facts.get("category_finding", {})
        if cat.get("available"):
            lc = cat["lowest_csat_category"]
            hc = cat["highest_csat_category"]
            vc = cat["highest_volume_category"]
            parts.append(
                f"**{lc['name']}** records the lowest average satisfaction (**{lc['avg_csat']}**, n={lc['count']:,}), "
                f"whereas **{hc['name']}** scores highest (**{hc['avg_csat']}**, n={hc['count']:,}). "
                f"By ticket volume, **{vc['name']}** leads with **{vc['count']:,}** interactions (avg {vc['avg_csat']})."
            )
        else:
            parts.append("Category breakdown is unavailable because no issue category column is mapped alongside CSAT.")

    if any(k in q for k in ("handling", "time", "duration", "aht")):
        ht = facts.get("handling_time_finding", {})
        if ht.get("available"):
            parts.append(
                f"Handling time shows a Spearman correlation of **{ht['spearman_rho']}** with CSAT (n={ht['sample_size']:,}, p={ht['p_value']}). "
                + (
                    f"Low-satisfaction interactions average **{ht['avg_ht_low_csat']}** handling time versus **{ht['avg_ht_high_csat']}** for high-satisfaction interactions. "
                    if ht.get("avg_ht_low_csat") is not None else ""
                )
                + "Note: this reflects correlation, not necessarily direct causation (complex issues naturally take longer)."
            )
        else:
            parts.append("Handling time analysis requires a mapped handling time column and numerical CSAT target.")

    if any(k in q for k in ("agent", "shift", "tenure", "team", "supervisor")):
        ag = facts.get("agent_finding", {})
        st = facts.get("shift_tenure", {})
        if ag.get("available"):
            att = ag.get("attention_agents") or []
            if att:
                summary_str = "; ".join(f"{a['name']} (avg {a['avg_csat']}, n={a['interaction_count']})" for a in att[:4])
                parts.append(
                    f"Filtering to agents with at least **{ag['min_sample_threshold']}** interactions ({ag['reliable_agents_count']} of {ag['total_agents']} agents), "
                    f"those below overall mean requiring coaching attention include: {summary_str}."
                )
            else:
                parts.append(f"No agents with >= {ag['min_sample_threshold']} interactions fell below the overall CSAT mean.")
        if st.get("agent_shift"):
            s_txt = ", ".join(f"{g['group']}: {g['avg_csat']} (n={g['count']:,})" for g in st["agent_shift"])
            parts.append(f"Shift breakdown: {s_txt}.")
        if st.get("tenure_bucket"):
            t_txt = ", ".join(f"{g['group']}: {g['avg_csat']} (n={g['count']:,})" for g in st["tenure_bucket"])
            parts.append(f"Tenure bucket breakdown: {t_txt}.")

    if any(k in q for k in ("factor", "driver", "low csat", "why", "associated", "predict")):
        drv = facts.get("associated_drivers") or []
        if drv:
            d_txt = "; ".join(f"{d['feature']} ({d['statistic']}={d['value']}, p={d.get('p_value')})" for d in drv[:5])
            parts.append(f"Strongest statistical associations with CSAT (non-causal): {d_txt}.")
        ml = facts.get("ml_summary", {})
        if ml.get("available"):
            tf = ", ".join(f"{f['feature']} ({f.get('importance_mean', f.get('importance'))})" for f in (ml.get("top_predictive_features") or [])[:4])
            parts.append(f"Latest selected ML model (**{ml['model_name']}**, Macro F1={ml['f1_macro']}) ranks top predictive features: {tf}.")

    if any(k in q for k in ("feedback", "remark", "comment", "complaint", "sentiment", "keyword")):
        nlp = facts.get("feedback_nlp", {})
        if nlp.get("available"):
            dist = ", ".join(f"{d['sentiment']}: {d['pct']}%" for d in nlp.get("sentiment_distribution", []))
            kw = ", ".join(f"{k['term']} ({k['count']})" for k in (nlp.get("negative_keywords") or nlp.get("top_keywords") or [])[:6])
            parts.append(f"Customer remarks sentiment ({nlp['method']}, n={nlp['evaluated_sample_size']:,}): {dist}. Frequent complaint keywords: {kw}.")
        else:
            parts.append("No text remarks column is available for feedback sentiment analysis.")

    if not parts:
        # Comprehensive executive summary fallback
        rule = generate_rule_based_insights(facts)
        parts = [f"**{c['title']} ({c['metric']})**: {c['detail']}" for c in rule.get("summary_cards", [])]

    return clean_json({
        "answer": "\n\n".join(parts),
        "llm_used": False,
        "evidence": facts,
    })
