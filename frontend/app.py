"""Gestor AI Analytics — Bilingual (PT/EN) Streamlit + Plotly Frontend."""

from __future__ import annotations

import os
import uuid
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
STANDALONE_MODE = os.getenv("STANDALONE_MODE", "auto").strip().lower()
REQUEST_TIMEOUT_SECONDS = float(os.getenv("FRONTEND_TIMEOUT_SECONDS", "30.0"))
HEALTH_TIMEOUT_SECONDS = 3.0


@st.cache_resource
def _get_embedded_handler() -> Any:
    """Lazily initialize an in-process BackendAPIHandler for standalone / Streamlit Cloud runs."""
    import sys
    from pathlib import Path

    root_dir = str(Path(__file__).resolve().parent.parent)
    if root_dir not in sys.path:
        sys.path.insert(0, root_dir)

    from backend.app import BackendAPIHandler

    return BackendAPIHandler()

DEFAULT_REGIONS = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]
DEFAULT_CATEGORIES = ["SaaS", "Enterprise", "Consulting", "Hardware", "Cloud"]
DEFAULT_PERIODS = [30, 90, 180, 365]

TRANSLATIONS: dict[str, dict[str, Any]] = {
    "pt": {
        "page_title": "Gestor AI Analytics",
        "title": "Gestor AI Analytics",
        "subtitle": (
            "Copiloto executivo bilíngue para consultas SQL seguras, "
            "análise de receita e simulações de cenários."
        ),
        "language_label": "Idioma / Language",
        "api_status_header": "Status da API",
        "refresh_status": "Atualizar Status",
        "status_api": "API",
        "status_db": "Banco de Dados",
        "status_cache": "Cache",
        "status_llm": "LLM",
        "status_ok": "Online",
        "status_degraded": "Degradado",
        "status_down": "Offline",
        "status_unknown": "Desconhecido",
        "filters_header": "Filtros Rápidos",
        "region_label": "Região",
        "category_label": "Categoria",
        "period_label": "Período (dias)",
        "all_option": "Todas",
        "all_period_option": "Todo o período",
        "cost_header": "Custo da Sessão",
        "total_requests": "Requisições",
        "total_tokens": "Tokens",
        "session_cost": "Custo (USD)",
        "remaining_budget": "Orçamento Restante",
        "budget_usage": "Uso do orçamento",
        "new_session": "Limpar Chat / Nova Sessão",
        "session_id_label": "ID da Sessão",
        "quick_prompts_header": "Perguntas Rápidas",
        "quick_prompts": [
            "Receita por região",
            "Top produtos por margem",
            "Simular +10% preço e -5% volume",
            "Tendência mensal de receita e churn",
        ],
        "chat_placeholder": "Faça uma pergunta sobre vendas, margem, churn ou simule um cenário...",
        "thinking": "Analisando dados e gerando resposta...",
        "intent_labels": {
            "sql_query": "Consulta SQL",
            "scenario_simulation": "Simulação de Cenário",
            "general_analytics": "Análise Geral",
        },
        "cache_hit": "Cache",
        "cache_miss": "Tempo Real",
        "fallback_badge": "Fallback LLM",
        "sql_expander": "SQL Executado",
        "data_expander": "Tabela de Dados",
        "download_csv": "Baixar CSV",
        "simulation_summary_header": "Resumo da Simulação",
        "no_chart_data": "Sem dados suficientes para renderizar o gráfico.",
        "welcome_message": (
            "Olá! Escolha uma pergunta rápida acima ou digite sua dúvida em português ou inglês."
        ),
        "err_rate_limit": "Limite de requisições atingido. Aguarde alguns segundos e tente novamente.",
        "err_budget": "Orçamento da sessão excedido. Inicie uma nova sessão na barra lateral.",
        "err_bad_request": "Requisição inválida ou bloqueada por segurança",
        "err_server": "Erro interno no servidor de análise",
        "err_timeout": "Tempo limite excedido ao aguardar resposta da API.",
        "err_connection": "Não foi possível conectar à API em",
        "err_unexpected": "Erro inesperado ao processar sua solicitação",
    },
    "en": {
        "page_title": "Gestor AI Analytics",
        "title": "Gestor AI Analytics",
        "subtitle": (
            "Bilingual executive copilot for safe SQL analytics, "
            "revenue insights, and what-if scenario simulations."
        ),
        "language_label": "Language / Idioma",
        "api_status_header": "API Status",
        "refresh_status": "Refresh Status",
        "status_api": "API",
        "status_db": "Database",
        "status_cache": "Cache",
        "status_llm": "LLM",
        "status_ok": "Healthy",
        "status_degraded": "Degraded",
        "status_down": "Offline",
        "status_unknown": "Unknown",
        "filters_header": "Quick Filters",
        "region_label": "Region",
        "category_label": "Category",
        "period_label": "Period (days)",
        "all_option": "All",
        "all_period_option": "Full history",
        "cost_header": "Session Cost",
        "total_requests": "Requests",
        "total_tokens": "Tokens",
        "session_cost": "Cost (USD)",
        "remaining_budget": "Remaining Budget",
        "budget_usage": "Budget usage",
        "new_session": "Clear Chat / New Session",
        "session_id_label": "Session ID",
        "quick_prompts_header": "Quick Prompts",
        "quick_prompts": [
            "Revenue by region",
            "Top products by margin",
            "Simulate +10% price and -5% volume",
            "Monthly revenue & churn trend",
        ],
        "chat_placeholder": "Ask a question about revenue, margin, churn, or simulate a scenario...",
        "thinking": "Analyzing data and generating insights...",
        "intent_labels": {
            "sql_query": "SQL Query",
            "scenario_simulation": "Scenario Simulation",
            "general_analytics": "General Analytics",
        },
        "cache_hit": "Cached",
        "cache_miss": "Live",
        "fallback_badge": "Fallback LLM",
        "sql_expander": "Executed SQL",
        "data_expander": "Data Table",
        "download_csv": "Download CSV",
        "simulation_summary_header": "Simulation Summary",
        "no_chart_data": "Not enough data to render this chart.",
        "welcome_message": (
            "Hello! Pick a quick prompt above or type your analytics question in English or Portuguese."
        ),
        "err_rate_limit": "Rate limit reached. Please wait a few seconds and try again.",
        "err_budget": "Session budget exceeded. Start a new session in the sidebar.",
        "err_bad_request": "Invalid or security-blocked request",
        "err_server": "Internal analytics server error",
        "err_timeout": "Request timed out while waiting for the API.",
        "err_connection": "Could not connect to the API at",
        "err_unexpected": "Unexpected error while processing your request",
    },
}


def init_session_state() -> None:
    """Initialize required Streamlit session state keys."""
    if "session_id" not in st.session_state:
        st.session_state.session_id = str(uuid.uuid4())
    if "language" not in st.session_state:
        st.session_state.language = "pt"
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "session_cost" not in st.session_state:
        st.session_state.session_cost = {
            "session_id": st.session_state.session_id,
            "total_requests": 0,
            "total_tokens": 0,
            "total_cost_usd": 0.0,
            "budget_limit_usd": 0.50,
            "remaining_budget_usd": 0.50,
        }
    if "pending_prompt" not in st.session_state:
        st.session_state.pending_prompt = None
    if "filters_options" not in st.session_state:
        st.session_state.filters_options = None


def reset_session() -> None:
    """Clear conversation history and start a fresh analytics session."""
    st.session_state.session_id = str(uuid.uuid4())
    st.session_state.messages = []
    st.session_state.pending_prompt = None
    st.session_state.session_cost = {
        "session_id": st.session_state.session_id,
        "total_requests": 0,
        "total_tokens": 0,
        "total_cost_usd": 0.0,
        "budget_limit_usd": 0.50,
        "remaining_budget_usd": 0.50,
    }


def _normalize_status(value: Any) -> str:
    """Map heterogeneous component health values to ok | degraded | down | unknown."""
    if isinstance(value, dict):
        value = value.get("status", value.get("healthy", value.get("ok", "unknown")))
    if isinstance(value, bool):
        return "ok" if value else "down"
    text = str(value).strip().lower()
    if text in {"ok", "healthy", "up", "connected", "ready", "mock", "memory"}:
        return "ok"
    if text in {"degraded", "fallback", "warning", "partial", "in-memory"}:
        return "degraded"
    if text in {"down", "error", "unhealthy", "offline", "failed", "disconnected"}:
        return "down"
    return "unknown"


def _status_badge(state: str, t: dict[str, Any]) -> str:
    """Return an emoji + localized label for a component status."""
    mapping = {
        "ok": f"🟢 {t['status_ok']}",
        "degraded": f"🟡 {t['status_degraded']}",
        "down": f"🔴 {t['status_down']}",
        "unknown": f"⚪ {t['status_unknown']}",
    }
    return mapping.get(state, mapping["unknown"])


def _use_embedded_on_error() -> bool:
    return STANDALONE_MODE in {"auto", "true", "1", "yes"}


def fetch_health_status() -> dict[str, str]:
    """Query backend /health endpoint (or embedded handler in standalone mode)."""
    if STANDALONE_MODE in {"true", "1", "yes"}:
        payload = _get_embedded_handler().health().body
        components = payload.get("components", {})
        return {
            "api": _normalize_status(payload.get("status", "ok")),
            "db": _normalize_status(components.get("database", "ok")),
            "cache": _normalize_status(components.get("cache", "ok")),
            "llm": _normalize_status(components.get("llm", "ok")),
        }

    try:
        resp = requests.get(f"{API_URL}/health", timeout=HEALTH_TIMEOUT_SECONDS)
        if resp.status_code >= 500:
            return {"api": "down", "db": "unknown", "cache": "unknown", "llm": "unknown"}
        payload = resp.json() if resp.content else {}
        components = payload.get("components", payload.get("services", payload))

        api_state = _normalize_status(payload.get("status", "ok"))
        if resp.status_code >= 400:
            api_state = "degraded"

        db_raw = components.get("database", components.get("db", "unknown"))
        cache_raw = components.get("cache", components.get("redis", "unknown"))
        llm_raw = components.get("llm", components.get("ai", "unknown"))

        return {
            "api": api_state,
            "db": _normalize_status(db_raw),
            "cache": _normalize_status(cache_raw),
            "llm": _normalize_status(llm_raw),
        }
    except requests.RequestException:
        if _use_embedded_on_error():
            try:
                payload = _get_embedded_handler().health().body
                components = payload.get("components", {})
                return {
                    "api": _normalize_status(payload.get("status", "ok")),
                    "db": _normalize_status(components.get("database", "ok")),
                    "cache": _normalize_status(components.get("cache", "ok")),
                    "llm": _normalize_status(components.get("llm", "ok")),
                }
            except Exception:
                pass
        return {"api": "down", "db": "down", "cache": "down", "llm": "down"}


def fetch_filter_options() -> dict[str, list[Any]]:
    """Fetch available filter options from GET /api/v1/filters or embedded handler."""
    defaults = {
        "regions": DEFAULT_REGIONS,
        "categories": DEFAULT_CATEGORIES,
        "period_days": DEFAULT_PERIODS,
    }
    if STANDALONE_MODE in {"true", "1", "yes"}:
        data = _get_embedded_handler().filters().body
        return {
            "regions": [str(r) for r in data.get("regions", DEFAULT_REGIONS)],
            "categories": [str(c) for c in data.get("categories", DEFAULT_CATEGORIES)],
            "period_days": [int(p) for p in data.get("period_days", DEFAULT_PERIODS)],
        }
    try:
        resp = requests.get(f"{API_URL}/api/v1/filters", timeout=HEALTH_TIMEOUT_SECONDS)
        if resp.status_code != 200:
            return defaults
        data = resp.json()
        regions = data.get("regions") or data.get("region") or DEFAULT_REGIONS
        categories = data.get("categories") or data.get("category") or DEFAULT_CATEGORIES
        periods = (
            data.get("period_days")
            or data.get("periods")
            or data.get("period_options")
            or DEFAULT_PERIODS
        )
        return {
            "regions": [str(r) for r in regions] if regions else DEFAULT_REGIONS,
            "categories": [str(c) for c in categories] if categories else DEFAULT_CATEGORIES,
            "period_days": [int(p) for p in periods] if periods else DEFAULT_PERIODS,
        }
    except (requests.RequestException, ValueError, TypeError):
        if _use_embedded_on_error():
            try:
                data = _get_embedded_handler().filters().body
                return {
                    "regions": [str(r) for r in data.get("regions", DEFAULT_REGIONS)],
                    "categories": [str(c) for c in data.get("categories", DEFAULT_CATEGORIES)],
                    "period_days": [int(p) for p in data.get("period_days", DEFAULT_PERIODS)],
                }
            except Exception:
                pass
        return defaults


def fetch_session_cost(session_id: str) -> dict[str, Any] | None:
    """Fetch cumulative session cost from GET /api/v1/session/{session_id}/cost."""
    if STANDALONE_MODE in {"true", "1", "yes"}:
        res = _get_embedded_handler().session_cost(session_id)
        return res.body if res.status_code == 200 else None
    try:
        resp = requests.get(
            f"{API_URL}/api/v1/session/{session_id}/cost",
            timeout=HEALTH_TIMEOUT_SECONDS,
        )
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict) and "total_cost_usd" in data:
                return data
    except (requests.RequestException, ValueError):
        if _use_embedded_on_error():
            try:
                res = _get_embedded_handler().session_cost(session_id)
                if res.status_code == 200:
                    return res.body
            except Exception:
                pass
    return None


def _extract_error_detail(resp: requests.Response) -> str:
    """Extract readable error detail from a FastAPI error response."""
    try:
        body = resp.json()
        if isinstance(body, dict):
            detail = body.get("detail") or body.get("message") or body.get("error")
            if isinstance(detail, dict):
                return str(detail.get("message") or detail)
            if detail:
                return str(detail)
    except ValueError:
        pass
    return resp.text[:300] if resp.text else f"HTTP {resp.status_code}"


def _format_embedded_error(status_code: int, detail: str, t: dict[str, Any]) -> str:
    if status_code == 429:
        return f"{t['err_rate_limit']} ({detail})"
    if status_code == 402:
        return f"{t['err_budget']} ({detail})"
    if status_code in {400, 422}:
        return f"{t['err_bad_request']}: {detail}"
    if status_code >= 500:
        return f"{t['err_server']}: {detail}"
    return f"{t['err_unexpected']} (HTTP {status_code}): {detail}"


def send_chat_request(
    prompt: str,
    region_filter: str | None,
    category_filter: str | None,
    period_days: int | None,
    t: dict[str, Any],
) -> tuple[dict[str, Any] | None, str | None]:
    """Send a chat request to POST /api/v1/chat or embedded handler in standalone mode."""
    payload = {
        "session_id": st.session_state.session_id,
        "message": prompt,
        "language_hint": st.session_state.language,
        "region_filter": region_filter,
        "category_filter": category_filter,
        "period_days": period_days,
    }
    if STANDALONE_MODE in {"true", "1", "yes"}:
        res = _get_embedded_handler().chat(payload)
        if res.status_code == 200:
            return res.body, None
        return None, _format_embedded_error(
            res.status_code, str(res.body.get("detail", "")), t
        )

    try:
        resp = requests.post(
            f"{API_URL}/api/v1/chat",
            json=payload,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except requests.exceptions.Timeout:
        return None, t["err_timeout"]
    except requests.exceptions.ConnectionError:
        if _use_embedded_on_error():
            res = _get_embedded_handler().chat(payload)
            if res.status_code == 200:
                return res.body, None
            return None, _format_embedded_error(
                res.status_code, str(res.body.get("detail", "")), t
            )
        return None, f"{t['err_connection']} `{API_URL}`."
    except requests.RequestException as exc:
        return None, f"{t['err_unexpected']}: {exc}"

    if resp.status_code == 200:
        try:
            return resp.json(), None
        except ValueError:
            return None, f"{t['err_unexpected']}: Invalid JSON response."

    detail = _extract_error_detail(resp)
    if resp.status_code == 429:
        return None, f"{t['err_rate_limit']} ({detail})"
    if resp.status_code == 402:
        return None, f"{t['err_budget']} ({detail})"
    if resp.status_code in {400, 422}:
        return None, f"{t['err_bad_request']}: {detail}"
    if resp.status_code >= 500:
        return None, f"{t['err_server']}: {detail}"
    return None, f"{t['err_unexpected']} (HTTP {resp.status_code}): {detail}"


def _resolve_axes(
    df: pd.DataFrame, x_col: str, y_col: str, color_col: str
) -> tuple[str, str, str | None]:
    """Resolve valid x, y, and optional color columns against the DataFrame."""
    cols = list(df.columns)
    resolved_x = x_col if x_col in cols else cols[0]

    numeric_cols = list(df.select_dtypes(include="number").columns)
    if y_col in cols:
        resolved_y = y_col
    elif numeric_cols:
        non_x_numeric = [c for c in numeric_cols if c != resolved_x]
        resolved_y = non_x_numeric[0] if non_x_numeric else numeric_cols[0]
    else:
        resolved_y = cols[1] if len(cols) > 1 else cols[0]

    resolved_color = color_col if color_col and color_col in cols else None
    return resolved_x, resolved_y, resolved_color


def render_chart(
    chart_spec: dict[str, Any] | None,
    fallback_rows: list[dict[str, Any]],
    chart_key: str,
    t: dict[str, Any],
) -> None:
    """Render a dynamic Plotly chart from backend ChartSpec."""
    if not chart_spec:
        return
    chart_type = str(chart_spec.get("chart_type") or "none").lower()
    if chart_type == "none":
        return

    data = chart_spec.get("data") or fallback_rows
    if not data:
        st.info(t["no_chart_data"])
        return

    df = pd.DataFrame(data)
    if df.empty:
        st.info(t["no_chart_data"])
        return

    title = chart_spec.get("title") or ""
    x_raw = str(chart_spec.get("x") or "")
    y_raw = str(chart_spec.get("y") or "")
    color_raw = str(chart_spec.get("color") or "")

    if chart_type == "table":
        header_vals = list(df.columns)
        cell_vals = [df[col].astype(str).tolist() for col in header_vals]
        fig = go.Figure(
            data=[
                go.Table(
                    header={"values": header_vals, "align": "left"},
                    cells={"values": cell_vals, "align": "left"},
                )
            ]
        )
        fig.update_layout(title=title, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig, use_container_width=True, key=chart_key)
        return

    x_col, y_col, color_col = _resolve_axes(df, x_raw, y_raw, color_raw)

    if chart_type == "bar":
        fig = px.bar(
            df,
            x=x_col,
            y=y_col,
            color=color_col,
            title=title,
            template="plotly_white",
        )
    elif chart_type == "line":
        fig = px.line(
            df,
            x=x_col,
            y=y_col,
            color=color_col,
            markers=True,
            title=title,
            template="plotly_white",
        )
    elif chart_type == "pie":
        fig = px.pie(
            df,
            names=x_col,
            values=y_col,
            title=title,
            template="plotly_white",
        )
    elif chart_type == "scatter":
        fig = px.scatter(
            df,
            x=x_col,
            y=y_col,
            color=color_col,
            title=title,
            template="plotly_white",
        )
    else:
        return

    fig.update_layout(margin=dict(l=20, r=20, t=45, b=20))
    st.plotly_chart(fig, use_container_width=True, key=chart_key)


def render_sidebar(t: dict[str, Any]) -> tuple[str | None, str | None, int | None]:
    """Render sidebar controls and return active (region, category, period_days) filters."""
    with st.sidebar:
        st.title("📊 Gestor AI")

        lang_choice = st.radio(
            t["language_label"],
            options=["pt", "en"],
            format_func=lambda code: "🇧🇷 Português" if code == "pt" else "🇺🇸 English",
            index=0 if st.session_state.language == "pt" else 1,
            horizontal=True,
        )
        if lang_choice != st.session_state.language:
            st.session_state.language = lang_choice
            st.rerun()

        st.divider()

        # API Health Status
        st.subheader(t["api_status_header"])
        health = fetch_health_status()
        col1, col2 = st.columns(2)
        col1.markdown(f"**{t['status_api']}**\n\n{_status_badge(health['api'], t)}")
        col2.markdown(f"**{t['status_db']}**\n\n{_status_badge(health['db'], t)}")
        col3, col4 = st.columns(2)
        col3.markdown(f"**{t['status_cache']}**\n\n{_status_badge(health['cache'], t)}")
        col4.markdown(f"**{t['status_llm']}**\n\n{_status_badge(health['llm'], t)}")

        if st.button(t["refresh_status"], use_container_width=True):
            st.session_state.filters_options = None
            st.rerun()

        st.divider()

        # Quick Filters
        st.subheader(t["filters_header"])
        if st.session_state.filters_options is None:
            st.session_state.filters_options = fetch_filter_options()
        opts = st.session_state.filters_options

        all_label = t["all_option"]
        region_choice = st.selectbox(
            t["region_label"],
            options=[all_label] + opts["regions"],
            index=0,
        )
        category_choice = st.selectbox(
            t["category_label"],
            options=[all_label] + opts["categories"],
            index=0,
        )

        period_options: list[int | None] = [None] + opts["period_days"]
        period_choice = st.selectbox(
            t["period_label"],
            options=period_options,
            format_func=lambda val: (
                t["all_period_option"] if val is None else f"{val}"
            ),
            index=0,
        )

        st.divider()

        # Session Cost Panel
        st.subheader(t["cost_header"])
        live_cost = fetch_session_cost(st.session_state.session_id)
        if live_cost:
            st.session_state.session_cost = live_cost
        cost_data = st.session_state.session_cost

        c1, c2 = st.columns(2)
        c1.metric(t["total_requests"], int(cost_data.get("total_requests", 0)))
        c2.metric(t["total_tokens"], f"{int(cost_data.get('total_tokens', 0)):,}")

        total_cost = float(cost_data.get("total_cost_usd", 0.0))
        budget_limit = float(cost_data.get("budget_limit_usd", 0.50))
        remaining = float(
            cost_data.get("remaining_budget_usd", max(0.0, budget_limit - total_cost))
        )

        c3, c4 = st.columns(2)
        c3.metric(t["session_cost"], f"${total_cost:.4f}")
        c4.metric(t["remaining_budget"], f"${remaining:.4f}")

        ratio = min(max(total_cost / budget_limit, 0.0), 1.0) if budget_limit > 0 else 0.0
        st.progress(ratio, text=f"{t['budget_usage']}: {ratio * 100:.1f}%")

        st.caption(f"{t['session_id_label']}: `{st.session_state.session_id[:8]}...`")

        if st.button(t["new_session"], type="secondary", use_container_width=True):
            reset_session()
            st.rerun()

    active_region = None if region_choice == all_label else region_choice
    active_category = None if category_choice == all_label else category_choice
    return active_region, active_category, period_choice


def render_assistant_message(
    msg: dict[str, Any], index: int, t: dict[str, Any]
) -> None:
    """Render an assistant chat turn with badges, answer, chart, SQL, and table."""
    resp = msg.get("response")
    if not resp:
        st.markdown(msg.get("content", ""))
        return

    intent = resp.get("intent", "general_analytics")
    intent_label = t["intent_labels"].get(intent, intent)
    lang_code = str(resp.get("language", "pt")).upper()
    cached = bool(resp.get("cached", False))
    cache_label = t["cache_hit"] if cached else t["cache_miss"]

    cost_info = resp.get("cost") or {}
    model_used = cost_info.get("model_used", "")
    used_fallback = bool(cost_info.get("used_fallback", False))

    badge_parts = [
        f"`{intent_label}`",
        f"`{lang_code}`",
        f"`{cache_label}`",
    ]
    if model_used:
        badge_parts.append(f"`{model_used}`")
    if used_fallback:
        badge_parts.append(f"`⚠️ {t['fallback_badge']}`")

    st.caption(" · ".join(badge_parts))
    st.markdown(resp.get("answer") or msg.get("content", ""))

    for warn in resp.get("warnings") or []:
        st.warning(str(warn))

    sim_summary = resp.get("simulation_summary")
    if isinstance(sim_summary, dict) and sim_summary:
        with st.expander(t["simulation_summary_header"], expanded=True):
            numeric_items = [
                (k, v)
                for k, v in sim_summary.items()
                if isinstance(v, (int, float, str))
            ]
            if numeric_items:
                cols = st.columns(min(len(numeric_items), 4))
                for idx_item, (key, val) in enumerate(numeric_items[:4]):
                    label = str(key).replace("_", " ").title()
                    formatted = f"{val:,.2f}" if isinstance(val, float) else str(val)
                    cols[idx_item].metric(label, formatted)
            if len(numeric_items) > 4:
                st.json(sim_summary)

    rows = resp.get("rows") or []
    render_chart(
        resp.get("chart"),
        fallback_rows=rows,
        chart_key=f"chart_{index}",
        t=t,
    )

    sql_executed = resp.get("sql_executed")
    if sql_executed:
        with st.expander(t["sql_expander"], expanded=False):
            st.code(sql_executed, language="sql")

    if rows:
        with st.expander(f"{t['data_expander']} ({len(rows)})", expanded=False):
            df = pd.DataFrame(rows)
            st.dataframe(df, use_container_width=True)
            csv_bytes = df.to_csv(index=False).encode("utf-8")
            st.download_button(
                label=t["download_csv"],
                data=csv_bytes,
                file_name=f"gestor_analytics_{index}.csv",
                mime="text/csv",
                key=f"dl_{index}",
            )


def process_prompt(
    prompt: str,
    region_filter: str | None,
    category_filter: str | None,
    period_days: int | None,
    t: dict[str, Any],
) -> None:
    """Append user prompt, call backend chat API, and store assistant response."""
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner(t["thinking"]):
            resp_json, err_msg = send_chat_request(
                prompt=prompt,
                region_filter=region_filter,
                category_filter=category_filter,
                period_days=period_days,
                t=t,
            )

        if err_msg:
            st.error(err_msg)
            st.session_state.messages.append(
                {"role": "assistant", "content": err_msg, "error": True}
            )
            return

        if resp_json and resp_json.get("session_cost"):
            st.session_state.session_cost = resp_json["session_cost"]

        assistant_msg = {
            "role": "assistant",
            "content": resp_json.get("answer", "") if resp_json else "",
            "response": resp_json,
        }
        st.session_state.messages.append(assistant_msg)
        render_assistant_message(
            assistant_msg,
            index=len(st.session_state.messages) - 1,
            t=t,
        )


def main() -> None:
    """Main Streamlit application entrypoint."""
    st.set_page_config(
        page_title="Gestor AI Analytics",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    init_session_state()

    lang = st.session_state.language
    t = TRANSLATIONS[lang]

    region_filter, category_filter, period_days = render_sidebar(t)

    st.title(f"📊 {t['title']}")
    st.caption(t["subtitle"])

    # Quick Action Prompts
    st.markdown(f"**{t['quick_prompts_header']}**")
    prompts = t["quick_prompts"]
    prompt_cols = st.columns(len(prompts))
    for idx, q_prompt in enumerate(prompts):
        if prompt_cols[idx].button(
            q_prompt, key=f"quick_{lang}_{idx}", use_container_width=True
        ):
            st.session_state.pending_prompt = q_prompt

    st.divider()

    if not st.session_state.messages:
        st.info(t["welcome_message"])

    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            elif msg.get("error"):
                st.error(msg["content"])
            else:
                render_assistant_message(msg, index=idx, t=t)

    user_input = st.chat_input(t["chat_placeholder"])
    active_prompt = user_input or st.session_state.pending_prompt
    if active_prompt:
        st.session_state.pending_prompt = None
        process_prompt(
            prompt=active_prompt,
            region_filter=region_filter,
            category_filter=category_filter,
            period_days=period_days,
            t=t,
        )
        st.rerun()


if __name__ == "__main__":
    main()
