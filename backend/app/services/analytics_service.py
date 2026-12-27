"""Overview KPIs, Customer Satisfaction Intelligence, and Customer Remarks NLP service."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer

from app.config import settings
from app.services.filtering import get_parsed_dt
from app.utils.stats_helpers import clean_json


# Self-contained documented customer-support sentiment lexicon (used when NLTK VADER lexicon isn't downloaded)
_POS_WORDS: Dict[str, float] = {
    "good": 1.9, "great": 2.8, "excellent": 3.2, "awesome": 3.1, "amazing": 3.0,
    "best": 3.0, "helpful": 2.4, "polite": 2.3, "courteous": 2.3, "fast": 1.8,
    "quick": 1.9, "resolved": 2.2, "resolve": 1.5, "satisfied": 2.5, "happy": 2.6,
    "thanks": 1.8, "thank": 1.8, "thankyou": 2.0, "nice": 1.8, "smooth": 1.9,
    "professional": 2.2, "appreciate": 2.2, "super": 2.4, "love": 2.8, "wonderful": 2.9,
    "prompt": 2.0, "cooperative": 2.1, "kind": 2.0, "perfect": 3.0, "satisfied!": 2.6,
    "timely": 1.8, "fantastic": 3.0, "brilliant": 2.9, "satisfied.": 2.4, "supportive": 2.2,
    "impressive": 2.5, "responsive": 2.0, "effective": 1.9, "friendly": 2.2, "pleased": 2.4,
}
_NEG_WORDS: Dict[str, float] = {
    "bad": -2.4, "worst": -3.3, "terrible": -3.2, "horrible": -3.2, "pathetic": -3.3,
    "useless": -2.9, "rude": -2.8, "poor": -2.3, "slow": -1.9, "delay": -2.1,
    "delayed": -2.2, "late": -1.9, "unresolved": -2.7, "issue": -1.0, "problem": -1.2,
    "waste": -2.7, "frustrated": -2.6, "frustrating": -2.6, "disappointed": -2.6,
    "disappointing": -2.6, "angry": -2.5, "fraud": -3.4, "scam": -3.5, "fake": -3.0,
    "broken": -2.5, "damaged": -2.5, "defective": -2.5, "missing": -1.9, "wrong": -2.2,
    "cancel": -1.4, "cancelled": -1.6, "refund": -0.7, "pending": -1.3, "ignored": -2.5,
    "unhelpful": -2.7, "arrogant": -2.8, "careless": -2.4, "pathetic!": -3.3, "hate": -3.0,
    "never": -1.1, "nothing": -1.2, "worst!": -3.3, "disconnect": -1.9, "disconnected": -2.0,
    "waiting": -1.3, "horrific": -3.2, "awful": -3.1, "cheated": -3.2, "complaint": -1.6,
    "pathetic.": -3.2, "fail": -2.3, "failed": -2.4, "unable": -1.5, "horrendous": -3.2,
}
_NEGATIONS = {"not", "no", "never", "neither", "nor", "hardly", "barely", "dont", "don't", "didn't", "didnt", "isn't", "isnt", "wasn't", "wasnt", "cannot", "can't", "cant", "won't", "wont"}
_BOOSTERS = {"very": 1.35, "extremely": 1.5, "really": 1.25, "super": 1.3, "too": 1.2, "so": 1.2, "absolutely": 1.4, "totally": 1.3, "completely": 1.3}
_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with",
    "is", "was", "are", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "i", "me", "my", "we", "our", "you", "your", "he", "she", "it", "its", "they",
    "them", "their", "this", "that", "these", "those", "from", "by", "as", "if", "so",
    "about", "into", "through", "during", "before", "after", "above", "below", "up", "down",
    "out", "off", "over", "under", "again", "then", "once", "here", "there", "when", "where",
    "why", "how", "all", "any", "both", "each", "few", "more", "most", "other", "some",
    "such", "only", "own", "same", "than", "very", "just", "will", "can", "should", "now",
}


def _try_nltk_vader():
    try:
        from nltk.sentiment import SentimentIntensityAnalyzer
        return SentimentIntensityAnalyzer()
    except Exception:
        return None


_VADER_INSTANCE = _try_nltk_vader()


def score_sentiment_text(text: str) -> Tuple[str, float, str]:
    """Classify sentiment using NLTK VADER if lexicon is installed, else documented lexicon+negation rules."""
    clean = str(text).strip()
    if not clean:
        return "Neutral", 0.0, "empty"

    if _VADER_INSTANCE is not None:
        scores = _VADER_INSTANCE.polarity_scores(clean)
        comp = float(scores["compound"])
        label = "Positive" if comp >= 0.05 else ("Negative" if comp <= -0.05 else "Neutral")
        return label, round(comp, 4), "nltk_vader"

    tokens = re.findall(r"[a-zA-Z']+", clean.lower())
    if not tokens:
        return "Neutral", 0.0, "rule_lexicon"

    total = 0.0
    for idx, tok in enumerate(tokens):
        base = _POS_WORDS.get(tok, _NEG_WORDS.get(tok, 0.0))
        if base == 0.0:
            continue
        # Check preceding 2 tokens for boosters or negation
        window = tokens[max(0, idx - 2) : idx]
        mult = 1.0
        for w in window:
            if w in _BOOSTERS:
                mult *= _BOOSTERS[w]
            if w in _NEGATIONS:
                mult *= -0.75
        total += base * mult

    if "!" in clean and total != 0:
        total *= 1.1
    compound = total / math.sqrt(total * total + 15.0)
    label = "Positive" if compound >= 0.05 else ("Negative" if compound <= -0.05 else "Neutral")
    return label, round(float(compound), 4), "support_lexicon_v1"


def infer_satisfaction_thresholds(series: pd.Series) -> Dict[str, Any]:
    """Infer high/low satisfaction boundaries strictly from observed numeric target distribution (never hardcoded)."""
    num = pd.to_numeric(series, errors="coerce").dropna()
    if len(num) == 0:
        return {"available": False}
    vmin = float(num.min())
    vmax = float(num.max())
    span = vmax - vmin
    if span <= 0:
        return {
            "available": True,
            "min": vmin,
            "max": vmax,
            "high_threshold": vmax,
            "low_threshold": vmin,
            "explanation": f"Observed constant value {vmin:g}",
        }
    # Adaptive scale rule derived purely from observed [min, max]
    high_thr = vmin + 0.75 * span
    low_thr = vmin + 0.35 * span
    # Snap cleanly if integer-like small ordinal scale (e.g. 1..5 -> >=4 high, <=2 low; 0..10 -> >=8 high, <=4 low)
    if np.allclose(num, np.round(num)) and span <= 10:
        high_thr = math.ceil(vmin + 0.7 * span)
        low_thr = math.floor(vmin + 0.35 * span)
    return {
        "available": True,
        "min": vmin,
        "max": vmax,
        "high_threshold": float(high_thr),
        "low_threshold": float(low_thr),
        "explanation": f"Derived from observed range [{vmin:g}, {vmax:g}]: High >= {high_thr:g}, Low <= {low_thr:g}",
    }


def analyze_customer_remarks(df: pd.DataFrame, remarks_col: str, target_col: Optional[str]) -> Dict[str, Any]:
    """Perform text cleaning, sentiment analysis, keyword/phrase extraction, and NMF topic discovery."""
    if not remarks_col or remarks_col not in df.columns:
        return {"available": False, "reason": "No customer remarks column mapped."}

    sub = df[[remarks_col] + ([target_col] if target_col and target_col in df.columns else [])].copy()
    sub["_text"] = sub[remarks_col].dropna().astype(str).str.strip()
    sub = sub[sub["_text"].notna() & (sub["_text"].str.len() > 1) & (~sub["_text"].str.lower().isin({"nan", "none", "n/a", "na", "-"}))]

    if len(sub) < 3:
        return {"available": False, "reason": "Insufficient non-empty customer remarks for NLP analysis."}

    # Sample cap for fast interactive sentiment scoring if dataset is huge while preserving accurate distribution
    eval_sub = sub.sample(min(len(sub), 15000), random_state=42) if len(sub) > 15000 else sub
    sentiments = [score_sentiment_text(t) for t in eval_sub["_text"].tolist()]
    eval_sub = eval_sub.copy()
    eval_sub["_sentiment"] = [s[0] for s in sentiments]
    eval_sub["_score"] = [s[1] for s in sentiments]
    method_used = sentiments[0][2] if sentiments else "support_lexicon_v1"

    vc = eval_sub["_sentiment"].value_counts()
    total_eval = len(eval_sub)
    sentiment_dist = [
        {
            "sentiment": label,
            "count": int(vc.get(label, 0)),
            "pct": round((int(vc.get(label, 0)) / total_eval) * 100.0, 2),
        }
        for label in ("Positive", "Neutral", "Negative")
    ]

    # Sentiment vs CSAT cross-summary if numeric target exists
    sentiment_vs_csat = []
    if target_col and target_col in eval_sub.columns:
        eval_sub["_csat"] = pd.to_numeric(eval_sub[target_col], errors="coerce")
        valid_csat = eval_sub.dropna(subset=["_csat"])
        if len(valid_csat) > 0:
            grp = valid_csat.groupby("_sentiment", observed=True)["_csat"].agg(["count", "mean", "median"])
            for label in ("Positive", "Neutral", "Negative"):
                if label in grp.index:
                    sentiment_vs_csat.append({
                        "sentiment": label,
                        "count": int(grp.loc[label, "count"]),
                        "avg_csat": round(float(grp.loc[label, "mean"]), 3),
                        "median_csat": round(float(grp.loc[label, "median"]), 3),
                    })

    # Clean text for n-gram & topic extraction
    cleaned_docs = [
        " ".join(w for w in re.findall(r"[a-zA-Z]{3,}", doc.lower()) if w not in _STOPWORDS)
        for doc in eval_sub["_text"].tolist()
    ]
    cleaned_docs = [d for d in cleaned_docs if d.strip()]

    top_keywords: List[Dict[str, Any]] = []
    top_phrases: List[Dict[str, Any]] = []
    topics: List[Dict[str, Any]] = []

    if len(cleaned_docs) >= 3:
        try:
            cv1 = CountVectorizer(max_features=30, min_df=2)
            x1 = cv1.fit_transform(cleaned_docs)
            freqs1 = np.asarray(x1.sum(axis=0)).ravel()
            terms1 = cv1.get_feature_names_out()
            order1 = np.argsort(-freqs1)
            top_keywords = [{"term": str(terms1[i]), "count": int(freqs1[i])} for i in order1[:20]]
        except ValueError:
            pass

        try:
            cv2 = CountVectorizer(ngram_range=(2, 3), max_features=20, min_df=2)
            x2 = cv2.fit_transform(cleaned_docs)
            freqs2 = np.asarray(x2.sum(axis=0)).ravel()
            terms2 = cv2.get_feature_names_out()
            order2 = np.argsort(-freqs2)
            top_phrases = [{"phrase": str(terms2[i]), "count": int(freqs2[i])} for i in order2[:15]]
        except ValueError:
            pass

        # Negative / complaint keywords specifically
        neg_docs = [
            " ".join(w for w in re.findall(r"[a-zA-Z]{3,}", doc.lower()) if w not in _STOPWORDS)
            for doc, sent in zip(eval_sub["_text"].tolist(), eval_sub["_sentiment"].tolist())
            if sent == "Negative"
        ]
        neg_docs = [d for d in neg_docs if d.strip()]
        neg_keywords: List[Dict[str, Any]] = []
        if len(neg_docs) >= 3:
            try:
                cv_neg = CountVectorizer(max_features=15, min_df=1)
                xn = cv_neg.fit_transform(neg_docs)
                freqsn = np.asarray(xn.sum(axis=0)).ravel()
                termsn = cv_neg.get_feature_names_out()
                ordern = np.argsort(-freqsn)
                neg_keywords = [{"term": str(termsn[i]), "count": int(freqsn[i])} for i in ordern[:12]]
            except ValueError:
                pass
        else:
            neg_keywords = []

        # Topic discovery via NMF on TF-IDF
        if len(cleaned_docs) >= 12:
            try:
                n_topics = min(4, max(2, len(cleaned_docs) // 15))
                tfidf = TfidfVectorizer(max_features=300, min_df=2, ngram_range=(1, 2))
                mat = tfidf.fit_transform(cleaned_docs)
                if mat.shape[1] >= n_topics:
                    nmf = NMF(n_components=n_topics, random_state=42, max_iter=300)
                    w_mat = nmf.fit_transform(mat)
                    feature_names = tfidf.get_feature_names_out()
                    dominant_topic = np.argmax(w_mat, axis=1)
                    topic_counts = Counter(dominant_topic.tolist())
                    for t_idx, comp in enumerate(nmf.components_):
                        top_idx = comp.argsort()[-6:][::-1]
                        topics.append({
                            "topic_id": t_idx + 1,
                            "keywords": [str(feature_names[i]) for i in top_idx],
                            "document_count": int(topic_counts.get(t_idx, 0)),
                        })
            except Exception:
                pass
    else:
        neg_keywords = []

    return clean_json({
        "available": True,
        "column": remarks_col,
        "total_non_empty_remarks": int(len(sub)),
        "evaluated_sample_size": int(total_eval),
        "method": method_used,
        "causation_note": "Sentiment scores and keyword frequencies reflect observed text patterns and associations, not causal proof.",
        "sentiment_distribution": sentiment_dist,
        "sentiment_vs_csat": sentiment_vs_csat,
        "top_keywords": top_keywords,
        "negative_keywords": neg_keywords,
        "top_phrases": top_phrases,
        "topics": topics,
    })


def compute_overview_dashboard(
    df: pd.DataFrame,
    role_map: Dict[str, str],
    col_profiles: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute all dynamically calculated Executive Overview KPIs and charts."""
    total_rows = int(len(df))
    if total_rows == 0:
        return clean_json({"empty": True, "kpis": {}, "charts": {}})

    target_col = role_map.get("target_csat")
    channel_col = role_map.get("channel")
    category_col = role_map.get("category")
    prod_col = role_map.get("product_category")
    ht_col = role_map.get("handling_time")
    rep_col = role_map.get("issue_reported_at")
    resp_dt_col = role_map.get("issue_responded_at")
    resp_status_col = role_map.get("response_status")
    res_status_col = role_map.get("resolution_status")
    remarks_col = role_map.get("customer_remarks")

    # Unique customers & unique orders if identifiable
    cust_col = role_map.get("customer_id") or role_map.get("interaction_id") or role_map.get("order_id")
    unique_customers = None
    unique_customer_source = None
    if cust_col and cust_col in df.columns:
        unique_customers = int(df[cust_col].dropna().nunique())
        unique_customer_source = cust_col

    order_col = role_map.get("order_id")
    unique_orders = int(df[order_col].dropna().nunique()) if (order_col and order_col in df.columns) else None

    # CSAT KPIs
    csat_kpis: Dict[str, Any] = {"available": False}
    scale_info: Dict[str, Any] = {"available": False}
    csat_dist_chart: List[Dict[str, Any]] = []
    if target_col and target_col in df.columns:
        t_num = pd.to_numeric(df[target_col], errors="coerce")
        valid_t = t_num.dropna()
        if len(valid_t) > 0:
            scale_info = infer_satisfaction_thresholds(valid_t)
            high_thr = scale_info["high_threshold"]
            low_thr = scale_info["low_threshold"]
            high_cnt = int((valid_t >= high_thr).sum())
            low_cnt = int((valid_t <= low_thr).sum())
            sat_rate = round((high_cnt / len(valid_t)) * 100.0, 2)
            low_rate = round((low_cnt / len(valid_t)) * 100.0, 2)
            csat_kpis = {
                "available": True,
                "column": target_col,
                "avg_csat": round(float(valid_t.mean()), 3),
                "median_csat": round(float(valid_t.median()), 3),
                "satisfaction_rate_pct": sat_rate,
                "low_satisfaction_count": low_cnt,
                "low_satisfaction_pct": low_rate,
                "high_satisfaction_count": high_cnt,
                "high_satisfaction_pct": sat_rate,
                "valid_count": int(len(valid_t)),
                "scale_info": scale_info,
            }
            vc = valid_t.value_counts().sort_index()
            csat_dist_chart = [
                {
                    "score": f"{k:g}",
                    "count": int(v),
                    "pct": round((int(v) / len(valid_t)) * 100.0, 2),
                }
                for k, v in vc.items()
            ]
        else:
            # Categorical target fallback
            vc = df[target_col].dropna().astype(str).value_counts()
            if len(vc) > 0:
                csat_kpis = {
                    "available": True,
                    "column": target_col,
                    "is_categorical": True,
                    "top_class": str(vc.index[0]),
                    "valid_count": int(vc.sum()),
                }
                csat_dist_chart = [
                    {"score": str(k), "count": int(v), "pct": round((int(v) / vc.sum()) * 100.0, 2)}
                    for k, v in vc.head(12).items()
                ]

    # Handling time KPI & distribution
    ht_kpi: Dict[str, Any] = {"available": False}
    ht_chart: List[Dict[str, Any]] = []
    if ht_col and ht_col in df.columns:
        ht_num = pd.to_numeric(df[ht_col], errors="coerce").dropna()
        if len(ht_num) > 0:
            ht_kpi = {
                "available": True,
                "column": ht_col,
                "valid_count": int(len(ht_num)),
                "missing_pct": round((1.0 - (len(ht_num) / total_rows)) * 100.0, 2),
                "avg": round(float(ht_num.mean()), 2),
                "median": round(float(ht_num.median()), 2),
                "p90": round(float(ht_num.quantile(0.90)), 2),
            }
            counts, edges = np.histogram(ht_num.values, bins=min(16, max(5, int(np.sqrt(len(ht_num))))))
            ht_chart = [
                {"bin": f"{edges[i]:.0f}-{edges[i+1]:.0f}", "count": int(counts[i])}
                for i in range(len(counts))
            ]

    # Issue response time (only if both timestamps exist)
    response_kpi: Dict[str, Any] = {"available": False}
    response_perf_chart: List[Dict[str, Any]] = []
    if rep_col and resp_dt_col and rep_col in df.columns and resp_dt_col in df.columns:
        t1 = get_parsed_dt(df, rep_col)
        t2 = get_parsed_dt(df, resp_dt_col)
        diff_min = (t2 - t1).dt.total_seconds() / 60.0
        valid_diff = diff_min[(diff_min.notna()) & (diff_min >= 0) & (diff_min <= 60 * 24 * 60)]
        if len(valid_diff) > 0:
            response_kpi = {
                "available": True,
                "avg_minutes": round(float(valid_diff.mean()), 2),
                "median_minutes": round(float(valid_diff.median()), 2),
                "valid_count": int(len(valid_diff)),
            }
            bins = pd.cut(
                valid_diff,
                bins=[-0.01, 5, 15, 60, 240, 1440, float("inf")],
                labels=["<= 5m", "5-15m", "15-60m", "1-4h", "4-24h", "> 24h"],
            )
            b_vc = bins.value_counts()
            for lbl in ["<= 5m", "5-15m", "15-60m", "1-4h", "4-24h", "> 24h"]:
                response_perf_chart.append({"bucket": lbl, "count": int(b_vc.get(lbl, 0))})
    elif resp_status_col and resp_status_col in df.columns:
        vc = df[resp_status_col].fillna("Missing").astype(str).value_counts().head(10)
        response_perf_chart = [{"bucket": str(k), "count": int(v)} for k, v in vc.items()]

    # Resolution rate ONLY if resolution status column exists
    resolution_kpi: Dict[str, Any] = {"available": False}
    status_col = res_status_col or resp_status_col
    if status_col and status_col in df.columns:
        s_str = df[status_col].dropna().astype(str).str.strip().str.lower()
        if len(s_str) > 0:
            resolved_tokens = {"resolved", "closed", "completed", "yes", "true", "1", "responded", "solved"}
            resolved_cnt = int(s_str.isin(resolved_tokens).sum())
            if resolved_cnt > 0 or s_str.nunique() <= 10:
                resolution_kpi = {
                    "available": True,
                    "column": status_col,
                    "rate_pct": round((resolved_cnt / len(s_str)) * 100.0, 2),
                    "resolved_count": resolved_cnt,
                    "total_evaluated": int(len(s_str)),
                }

    # Missing records KPI
    missing_rows = int(df.isna().any(axis=1).sum())
    missing_cells = int(df.isna().sum().sum())

    # Channel chart (include share % for donut chart)
    channel_chart: List[Dict[str, Any]] = []
    if channel_col and channel_col in df.columns:
        tmp = pd.DataFrame({"channel": df[channel_col].fillna("Missing").astype(str)})
        if target_col and target_col in df.columns:
            tmp["csat"] = pd.to_numeric(df[target_col], errors="coerce")
            grp = tmp.groupby("channel", observed=True).agg(
                count=("channel", "count"),
                avg_csat=("csat", "mean"),
            ).reset_index().sort_values("count", ascending=False)
            ch_tot = max(1, int(grp["count"].sum()))
            channel_chart = [
                {
                    "channel": str(r["channel"]),
                    "count": int(r["count"]),
                    "pct": round((int(r["count"]) / ch_tot) * 100.0, 2),
                    "avg_csat": round(float(r["avg_csat"]), 3) if pd.notna(r["avg_csat"]) else None,
                }
                for _, r in grp.iterrows()
            ]
        else:
            vc = tmp["channel"].value_counts()
            ch_tot = max(1, int(vc.sum()))
            channel_chart = [
                {"channel": str(k), "count": int(v), "pct": round((int(v) / ch_tot) * 100.0, 2), "avg_csat": None}
                for k, v in vc.items()
            ]

    # Category satisfaction chart
    category_chart: List[Dict[str, Any]] = []
    if category_col and category_col in df.columns:
        tmp = pd.DataFrame({"category": df[category_col].fillna("Missing").astype(str)})
        if target_col and target_col in df.columns:
            tmp["csat"] = pd.to_numeric(df[target_col], errors="coerce")
            grp = tmp.groupby("category", observed=True).agg(
                count=("category", "count"),
                avg_csat=("csat", "mean"),
            ).reset_index().sort_values("count", ascending=False).head(15)
            category_chart = [
                {
                    "category": str(r["category"]),
                    "count": int(r["count"]),
                    "avg_csat": round(float(r["avg_csat"]), 3) if pd.notna(r["avg_csat"]) else None,
                }
                for _, r in grp.iterrows()
            ]
        else:
            vc = tmp["category"].value_counts().head(15)
            category_chart = [{"category": str(k), "count": int(v), "avg_csat": None} for k, v in vc.items()]

    # Interaction trends chart (daily / adaptive line chart)
    trend_chart: List[Dict[str, Any]] = []
    trend_col = rep_col or role_map.get("order_timestamp") or role_map.get("survey_response_date")
    if not trend_col:
        for c, p in col_profiles.items():
            if c in df.columns and p.get("inferred_dtype") == "datetime":
                trend_col = c
                break
    if trend_col and trend_col in df.columns:
        dt = get_parsed_dt(df, trend_col)
        valid_mask = dt.notna()
        valid_dt = df.loc[valid_mask].copy()
        if len(valid_dt) > 0:
            valid_dt["_dt"] = dt.loc[valid_mask]
            span_days = max(1, (valid_dt["_dt"].max() - valid_dt["_dt"].min()).days)
            freq = "D" if span_days <= 90 else ("W" if span_days <= 540 else "M")
            valid_dt["_period"] = valid_dt["_dt"].dt.to_period(freq).astype(str)
            if target_col and target_col in df.columns:
                valid_dt["_csat"] = pd.to_numeric(valid_dt[target_col], errors="coerce")
                grp = valid_dt.groupby("_period", observed=True).agg(
                    interactions=("_period", "count"),
                    avg_csat=("_csat", "mean"),
                )
                trend_chart = [
                    {
                        "period": str(idx),
                        "interactions": int(r["interactions"]),
                        "avg_csat": round(float(r["avg_csat"]), 3) if pd.notna(r["avg_csat"]) else None,
                    }
                    for idx, r in grp.sort_index().iterrows()
                ]
            else:
                cnts = valid_dt.groupby("_period", observed=True).size()
                trend_chart = [
                    {"period": str(idx), "interactions": int(cnts[idx]), "avg_csat": None}
                    for idx in sorted(cnts.index)
                ]

    # Monthly interaction trends Area chart (pick timestamp with >= 3 months if primary only spans 1-2 months)
    monthly_chart: List[Dict[str, Any]] = []
    monthly_source: Optional[str] = None
    dt_candidates = [
        c for c in [rep_col, role_map.get("order_timestamp"), role_map.get("survey_response_date")]
        if c and c in df.columns
    ]
    for c, p in col_profiles.items():
        if c in df.columns and p.get("inferred_dtype") == "datetime" and c not in dt_candidates:
            dt_candidates.append(c)

    best_dt_col = None
    best_months = -1
    for dc in dt_candidates:
        d_ser = get_parsed_dt(df, dc).dropna()
        if len(d_ser) == 0:
            continue
        m_cnt = int(d_ser.dt.to_period("M").nunique())
        if m_cnt >= 3:
            best_dt_col = dc
            best_months = m_cnt
            break
        if m_cnt > best_months:
            best_months = m_cnt
            best_dt_col = dc

    if best_dt_col:
        monthly_source = best_dt_col
        dt_m = get_parsed_dt(df, best_dt_col)
        valid_m = dt_m.notna()
        sub_m = pd.DataFrame({"period": dt_m.loc[valid_m].dt.to_period("M").astype(str)})
        if target_col and target_col in df.columns:
            sub_m["csat"] = pd.to_numeric(df.loc[valid_m, target_col], errors="coerce").values
            grp_m = sub_m.groupby("period", observed=True).agg(
                interactions=("period", "count"),
                avg_csat=("csat", "mean"),
            ).sort_index()
            monthly_chart = [
                {
                    "period": str(idx),
                    "interactions": int(r["interactions"]),
                    "avg_csat": round(float(r["avg_csat"]), 3) if pd.notna(r["avg_csat"]) else None,
                }
                for idx, r in grp_m.iterrows()
            ]
        else:
            cnts_m = sub_m.groupby("period", observed=True).size().sort_index()
            monthly_chart = [{"period": str(idx), "interactions": int(cnts_m[idx]), "avg_csat": None} for idx in cnts_m.index]

    # Product category distribution (exclude missing values from bars while exposing missing stats)
    product_chart: List[Dict[str, Any]] = []
    product_missing_count = 0
    product_missing_pct = 0.0
    if prod_col and prod_col in df.columns:
        product_missing_count = int(df[prod_col].isna().sum())
        product_missing_pct = round((product_missing_count / total_rows) * 100.0, 2)
        non_null_prod = df.loc[df[prod_col].notna()].copy()
        if len(non_null_prod) > 0:
            tmp = pd.DataFrame({"product_category": non_null_prod[prod_col].astype(str)})
            if target_col and target_col in non_null_prod.columns:
                tmp["csat"] = pd.to_numeric(non_null_prod[target_col], errors="coerce").values
                grp = tmp.groupby("product_category", observed=True).agg(
                    count=("product_category", "count"),
                    avg_csat=("csat", "mean"),
                ).reset_index().sort_values("count", ascending=False).head(12)
                product_chart = [
                    {
                        "product_category": str(r["product_category"]),
                        "count": int(r["count"]),
                        "avg_csat": round(float(r["avg_csat"]), 3) if pd.notna(r["avg_csat"]) else None,
                    }
                    for _, r in grp.iterrows()
                ]
            else:
                vc = tmp["product_category"].value_counts().head(12)
                product_chart = [{"product_category": str(k), "count": int(v), "avg_csat": None} for k, v in vc.items()]

    # Sentiment distribution (quick summary)
    nlp_summary = analyze_customer_remarks(df, remarks_col, target_col) if remarks_col else {"available": False}

    # Agent performance ranked chart (sample-size guarded)
    agent_perf_chart: List[Dict[str, Any]] = []
    agent_col = role_map.get("agent_name")
    if agent_col and agent_col in df.columns and target_col and target_col in df.columns:
        ag_df = pd.DataFrame({
            "agent": df[agent_col].dropna().astype(str),
            "csat": pd.to_numeric(df[target_col], errors="coerce"),
        }).dropna()
        if len(ag_df) > 0:
            grp_ag = ag_df.groupby("agent", observed=True)["csat"].agg(["count", "mean"]).reset_index()
            min_n = settings.MIN_AGENT_SAMPLE_SIZE
            rel = grp_ag[grp_ag["count"] >= min_n]
            if len(rel) == 0:
                rel = grp_ag[grp_ag["count"] >= 5] if (grp_ag["count"] >= 5).any() else grp_ag
            rel = rel.sort_values("mean", ascending=False)
            if len(rel) > 12:
                picked = pd.concat([rel.head(6), rel.tail(6)], ignore_index=True)
            else:
                picked = rel
            agent_perf_chart = [
                {
                    "agent": str(r["agent"]),
                    "label": f"{r['agent']} (n={int(r['count'])})",
                    "count": int(r["count"]),
                    "avg_csat": round(float(r["mean"]), 3),
                }
                for _, r in picked.iterrows()
            ]

    return clean_json({
        "empty": False,
        "kpis": {
            "total_interactions": total_rows,
            "unique_customers": unique_customers,
            "unique_customer_source": unique_customer_source,
            "unique_orders": unique_orders,
            "order_source_column": order_col if unique_orders is not None else None,
            "csat": csat_kpis,
            "handling_time": ht_kpi,
            "issue_response_time": response_kpi,
            "resolution_rate": resolution_kpi,
            "missing_rows": missing_rows,
            "missing_cells": missing_cells,
            "missing_rows_pct": round((missing_rows / total_rows) * 100.0, 2),
            "product_missing_count": product_missing_count,
            "product_missing_pct": product_missing_pct,
        },
        "charts": {
            "csat_distribution": csat_dist_chart,
            "interactions_by_channel": channel_chart,
            "satisfaction_by_category": category_chart,
            "interaction_trends": trend_chart,
            "trend_source_column": trend_col,
            "monthly_trends": monthly_chart,
            "monthly_source_column": monthly_source,
            "product_category_distribution": product_chart,
            "sentiment_distribution": nlp_summary.get("sentiment_distribution", []) if nlp_summary.get("available") else [],
            "handling_time_distribution": ht_chart,
            "agent_performance": agent_perf_chart,
            "issue_response_performance": response_perf_chart,
        },
        "nlp_available": bool(nlp_summary.get("available")),
    })


def _aggregate_dimension(
    df: pd.DataFrame,
    dim_col: str,
    target_col: Optional[str],
    ht_col: Optional[str],
    high_thr: Optional[float],
    low_thr: Optional[float],
    limit: int = 50,
) -> List[Dict[str, Any]]:
    if not dim_col or dim_col not in df.columns:
        return []
    work = pd.DataFrame({"dim": df[dim_col].fillna("Missing").astype(str)})
    if target_col and target_col in df.columns:
        work["csat"] = pd.to_numeric(df[target_col], errors="coerce")
    if ht_col and ht_col in df.columns:
        work["ht"] = pd.to_numeric(df[ht_col], errors="coerce")

    total = max(1, len(work))
    rows = []
    for name, grp in work.groupby("dim", observed=True):
        cnt = int(len(grp))
        entry: Dict[str, Any] = {
            "name": str(name),
            "interaction_count": cnt,
            "volume_share_pct": round((cnt / total) * 100.0, 2),
        }
        if "csat" in grp.columns:
            c_vals = grp["csat"].dropna()
            if len(c_vals) > 0:
                mean_c = float(c_vals.mean())
                std_c = float(c_vals.std(ddof=1)) if len(c_vals) > 1 else 0.0
                se = std_c / math.sqrt(len(c_vals)) if len(c_vals) > 1 else 0.0
                entry["avg_csat"] = round(mean_c, 3)
                entry["median_csat"] = round(float(c_vals.median()), 3)
                entry["std_csat"] = round(std_c, 3)
                entry["ci95_margin"] = round(1.96 * se, 3)
                if high_thr is not None and low_thr is not None:
                    entry["high_csat_pct"] = round(float((c_vals >= high_thr).mean() * 100.0), 2)
                    entry["low_csat_pct"] = round(float((c_vals <= low_thr).mean() * 100.0), 2)
        if "ht" in grp.columns:
            h_vals = grp["ht"].dropna()
            if len(h_vals) > 0:
                entry["avg_handling_time"] = round(float(h_vals.mean()), 2)
                entry["median_handling_time"] = round(float(h_vals.median()), 2)
        rows.append(entry)

    rows.sort(key=lambda x: x["interaction_count"], reverse=True)
    return rows[:limit]


def compute_satisfaction_intelligence(
    df: pd.DataFrame,
    role_map: Dict[str, str],
    min_agent_samples: int = 20,
) -> Dict[str, Any]:
    """Compute deep-dive Service Channel, Category, Agent, Product, and NLP Feedback Intelligence."""
    if len(df) == 0:
        return clean_json({"empty": True})

    target_col = role_map.get("target_csat")
    ht_col = role_map.get("handling_time")
    high_thr = low_thr = None
    scale_info: Dict[str, Any] = {"available": False}

    if target_col and target_col in df.columns:
        scale_info = infer_satisfaction_thresholds(df[target_col])
        if scale_info.get("available"):
            high_thr = scale_info.get("high_threshold")
            low_thr = scale_info.get("low_threshold")

    channels = _aggregate_dimension(df, role_map.get("channel", ""), target_col, ht_col, high_thr, low_thr, limit=30)
    categories = _aggregate_dimension(df, role_map.get("category", ""), target_col, ht_col, high_thr, low_thr, limit=30)
    subcategories = _aggregate_dimension(df, role_map.get("sub_category", ""), target_col, ht_col, high_thr, low_thr, limit=40)
    products = _aggregate_dimension(df, role_map.get("product_category", ""), target_col, ht_col, high_thr, low_thr, limit=30)
    shifts = _aggregate_dimension(df, role_map.get("agent_shift", ""), target_col, ht_col, high_thr, low_thr, limit=20)
    tenures = _aggregate_dimension(df, role_map.get("tenure_bucket", ""), target_col, ht_col, high_thr, low_thr, limit=20)
    supervisors = _aggregate_dimension(df, role_map.get("supervisor", ""), target_col, ht_col, high_thr, low_thr, limit=50)
    managers = _aggregate_dimension(df, role_map.get("manager", ""), target_col, ht_col, high_thr, low_thr, limit=50)

    # Agents with strict sample-size reliability guard
    agent_col = role_map.get("agent_name", "")
    all_agents = _aggregate_dimension(df, agent_col, target_col, ht_col, high_thr, low_thr, limit=250)
    reliable_agents = []
    low_sample_agents = []
    for ag in all_agents:
        is_reliable = ag["interaction_count"] >= min_agent_samples
        ag["statistically_reliable"] = is_reliable
        if is_reliable:
            reliable_agents.append(ag)
        else:
            low_sample_agents.append(ag)

    # Price vs CSAT analysis
    price_vs_csat: Dict[str, Any] = {"available": False}
    price_col = role_map.get("item_price")
    if price_col and price_col in df.columns and target_col and target_col in df.columns:
        p_df = pd.DataFrame({
            "price": pd.to_numeric(df[price_col], errors="coerce"),
            "csat": pd.to_numeric(df[target_col], errors="coerce"),
        }).dropna()
        if len(p_df) >= 10 and p_df["price"].nunique() >= 4:
            try:
                p_df["tier"] = pd.qcut(p_df["price"], q=4, duplicates="drop").astype(str)
                tiers = [
                    {
                        "price_tier": str(t),
                        "count": int(len(g)),
                        "avg_price": round(float(g["price"].mean()), 2),
                        "avg_csat": round(float(g["csat"].mean()), 3),
                    }
                    for t, g in p_df.groupby("tier", observed=True)
                ]
                corr = float(p_df["price"].corr(p_df["csat"], method="spearman"))
                price_vs_csat = {
                    "available": True,
                    "spearman_corr": round(corr, 4) if math.isfinite(corr) else 0.0,
                    "tiers": tiers,
                }
            except Exception:
                pass

    # Complaint trend for top categories
    complaint_trends: List[Dict[str, Any]] = []
    cat_col = role_map.get("category")
    dt_col = role_map.get("issue_reported_at") or role_map.get("order_timestamp")
    if cat_col and dt_col and cat_col in df.columns and dt_col in df.columns:
        dt = get_parsed_dt(df, dt_col)
        valid_m = dt.notna()
        sub = df.loc[valid_m, [cat_col]].copy()
        if len(sub) > 0:
            sub["_dt"] = dt.loc[valid_m]
            span = max(1, (sub["_dt"].max() - sub["_dt"].min()).days)
            freq = "D" if span <= 60 else ("W" if span <= 400 else "M")
            sub["_period"] = sub["_dt"].dt.to_period(freq).astype(str)
            top_cats = sub[cat_col].fillna("Missing").astype(str).value_counts().head(5).index.tolist()
            sub["_cat"] = sub[cat_col].fillna("Missing").astype(str)
            sub = sub[sub["_cat"].isin(top_cats)]
            piv = pd.crosstab(sub["_period"], sub["_cat"]).sort_index()
            for period, row in piv.iterrows():
                item: Dict[str, Any] = {"period": str(period)}
                for c in top_cats:
                    item[c] = int(row.get(c, 0))
                complaint_trends.append(item)

    # Handling Time vs Satisfaction breakdown (for Customer Satisfaction Intelligence)
    handling_time_vs_csat: Dict[str, Any] = {"available": False}
    if ht_col and ht_col in df.columns and target_col and target_col in df.columns:
        ht_df = pd.DataFrame({
            "ht": pd.to_numeric(df[ht_col], errors="coerce"),
            "csat": pd.to_numeric(df[target_col], errors="coerce"),
        }).dropna()
        if len(ht_df) >= 5:
            grp_ht = ht_df.groupby("csat", observed=True)["ht"].agg(["count", "mean", "median"]).reset_index().sort_values("csat")
            corr_ht = float(ht_df["ht"].corr(ht_df["csat"], method="spearman")) if ht_df["ht"].nunique() > 1 and ht_df["csat"].nunique() > 1 else 0.0
            samp_ht = ht_df.sample(min(len(ht_df), 400), random_state=42)
            handling_time_vs_csat = {
                "available": True,
                "valid_count": int(len(ht_df)),
                "spearman_corr": round(corr_ht, 4) if math.isfinite(corr_ht) else 0.0,
                "by_csat": [
                    {
                        "csat": f"{r['csat']:g}",
                        "interaction_count": int(r["count"]),
                        "avg_handling_time": round(float(r["mean"]), 2),
                        "median_handling_time": round(float(r["median"]), 2),
                    }
                    for _, r in grp_ht.iterrows()
                ],
                "scatter": [
                    {"handling_time": round(float(r["ht"]), 2), "csat": round(float(r["csat"]), 2)}
                    for _, r in samp_ht.iterrows()
                ],
            }

    nlp = analyze_customer_remarks(df, role_map.get("customer_remarks", ""), target_col)

    # Filter out literal 'Missing' from product chart rows while preserving counts
    clean_products = [p for p in products if p["name"] != "Missing"]

    return clean_json({
        "empty": False,
        "scale_info": scale_info,
        "min_agent_samples": min_agent_samples,
        "channels": channels,
        "categories": categories,
        "subcategories": subcategories,
        "complaint_trends": complaint_trends,
        "handling_time_vs_csat": handling_time_vs_csat,
        "agents": {
            "available": bool(agent_col and agent_col in df.columns),
            "reliable_count": len(reliable_agents),
            "low_sample_count": len(low_sample_agents),
            "reliable": reliable_agents,
            "low_sample": low_sample_agents[:50],
        },
        "supervisors": supervisors,
        "managers": managers,
        "shifts": shifts,
        "tenures": tenures,
        "products": clean_products,
        "price_vs_csat": price_vs_csat,
        "feedback_nlp": nlp,
    })
