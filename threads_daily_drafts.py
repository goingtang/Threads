#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Threads 每日發文草稿系統
=========================
從 FinLab API 取得台股盤後數據，自動產生 6-8 則 Threads 短文草稿。

用法：
    python threads_daily_drafts.py              # 產生今日草稿
    python threads_daily_drafts.py --date 20260113  # 指定日期
    python threads_daily_drafts.py --llm            # 啟用 Ollama 潤稿

輸出：
    drafts/threads_drafts_YYYYMMDD.json  # 結構化草稿
    drafts/threads_drafts_YYYYMMDD.md    # 人類審閱用 Markdown
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# Windows 終端機編碼修正（支援 emoji）
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import numpy as np
import pandas as pd
from dotenv import load_dotenv

# ── 設定 ──────────────────────────────────────────────
load_dotenv()

ROOT = Path(__file__).resolve().parent
DRAFTS_DIR = Path(os.getenv("DRAFTS_DIR", ROOT / "drafts"))
DRAFTS_DIR.mkdir(parents=True, exist_ok=True)

# 禁用詞（與 Chatgpt 文章專案保持一致）
BANNED_WORDS = [
    "必漲", "必跌", "穩賺", "無腦買", "買進建議", "賣出建議",
    "目標價", "保證獲利", "可以進場", "可以出場", "明牌",
    "主力吃貨", "內線", "噴出", "保證上漲", "抄底", "追高",
]


def remove_banned_words(text: str) -> str:
    for word in BANNED_WORDS:
        text = text.replace(word, "不適用表述")
    return text


# ── FinLab 檢查 ────────────────────────────────────────
if not os.getenv("FINLAB_API_TOKEN"):
    print("❌ 請先設定 FINLAB_API_TOKEN 環境變數")
    print("   取得 Token：https://ai.finlab.tw/api_token/")
    print("   設定方式：在 .env 檔中寫入 FINLAB_API_TOKEN=your_token")
    sys.exit(1)

try:
    from finlab import data as finlab_data

    print("✅ FinLab 模組載入成功")
except ImportError:
    print("❌ 請先安裝 finlab：pip install finlab")
    sys.exit(1)


# ══════════════════════════════════════════════════════════
# 1. 數據獲取層
# ══════════════════════════════════════════════════════════

def resolve_trade_date(requested_date: str | None) -> pd.Timestamp:
    """找出實際有交易的日期（往前找直到有資料）"""
    close = finlab_data.get("price:收盤價")
    dates = close.index

    if requested_date:
        target = pd.Timestamp(requested_date)
        # 往前找最近交易日
        for d in reversed(dates):
            if d <= target:
                return d
        return dates[-1]
    return dates[-1]


def get_market_snapshot(trade_date: pd.Timestamp) -> dict[str, Any]:
    """取得大盤快照：用全市場收盤價均值作為指數代理"""
    try:
        close = finlab_data.get("price:收盤價")
        # 找出交易日
        available = close.index[close.index <= trade_date]
        if len(available) == 0:
            available = close.index
        latest_d = available[-1]
        prev_d = available[-2] if len(available) >= 2 else latest_d

        # 用全市場均值模擬指數走勢（標準化到 10000 點）
        latest_avg = close.loc[latest_d].mean()
        prev_avg = close.loc[prev_d].mean()
        if pd.isna(latest_avg) or pd.isna(prev_avg) or prev_avg == 0:
            return {"error": "價格資料不足"}

        base = close.iloc[0].mean()
        if base == 0 or pd.isna(base):
            base = latest_avg
        current_index = (latest_avg / base) * 10000
        prev_index = (prev_avg / base) * 10000
        change = current_index - prev_index
        change_pct = (change / prev_index) * 100 if prev_index != 0 else 0

        # 成交量
        vol_data = finlab_data.get("price:成交金額")
        vol_avail = vol_data.index[vol_data.index <= trade_date]
        total_vol = vol_data.loc[vol_avail[-1]].sum() / 1e8

        return {
            "date": str(latest_d.date()),
            "index": round(float(current_index), 2),
            "change": round(float(change), 2),
            "change_pct": round(float(change_pct), 2),
            "volume_billion": round(float(total_vol), 2),
            "direction": "上漲" if change >= 0 else "下跌",
            "arrow": "📈" if change >= 0 else "📉",
        }
    except Exception as e:
        print(f"⚠️ 大盤數據取得失敗：{e}")
        return {"error": str(e)}


def get_institutional_flow(trade_date: pd.Timestamp) -> dict[str, Any]:
    """取得三大法人買賣超"""
    try:
        foreign = finlab_data.get(
            "institutional_investors_trading_summary:外陸資買賣超股數(不含外資自營商)"
        )
        trust = finlab_data.get(
            "institutional_investors_trading_summary:投信買賣超股數"
        )
        dealer = finlab_data.get(
            "institutional_investors_trading_summary:自營商買賣超股數(自行買賣)"
        )

        available = foreign.index[foreign.index <= trade_date]
        if len(available) == 0:
            return {"error": "無當日法人數據"}

        latest = available[-1]
        recent = available[-3:] if len(available) >= 3 else available

        f_today = foreign.loc[latest].sum() / 1000
        t_today = trust.loc[latest].sum() / 1000
        d_today = dealer.loc[latest].sum() / 1000
        total_today = f_today + t_today + d_today

        f_3d = foreign.loc[recent].sum().sum() / 1000
        t_3d = trust.loc[recent].sum().sum() / 1000
        d_3d = dealer.loc[recent].sum().sum() / 1000

        # 找出法人買賣超最多的個股
        company = finlab_data.get("company_basic_info")
        name_map = dict(zip(company["stock_id"], company["公司簡稱"]))

        foreign_latest = foreign.loc[latest]
        top_buy = foreign_latest.nlargest(5) / 1000
        top_sell = foreign_latest.nsmallest(5) / 1000

        top_buy_names = []
        for sid, val in top_buy.items():
            name = name_map.get(sid, str(sid))
            top_buy_names.append(f"{name}({sid}) {val:+.0f}張")

        top_sell_names = []
        for sid, val in top_sell.items():
            name = name_map.get(sid, str(sid))
            top_sell_names.append(f"{name}({sid}) {val:+.0f}張")

        return {
            "foreign_today": round(float(f_today), 0),
            "trust_today": round(float(t_today), 0),
            "dealer_today": round(float(d_today), 0),
            "total_today": round(float(total_today), 0),
            "foreign_3d": round(float(f_3d), 0),
            "trust_3d": round(float(t_3d), 0),
            "dealer_3d": round(float(d_3d), 0),
            "top_foreign_buy": top_buy_names,
            "top_foreign_sell": top_sell_names,
            "main_flow": (
                "外資買超"
                if f_today > max(t_today, d_today, 0)
                else "投信買超"
                if t_today > max(f_today, d_today, 0)
                else "外資賣超"
                if abs(f_today) > max(abs(t_today), abs(d_today))
                and f_today < 0
                else "買賣互見"
            ),
        }
    except Exception as e:
        print(f"⚠️ 法人數據取得失敗：{e}")
        return {"error": str(e)}


def get_sector_movers(trade_date: pd.Timestamp) -> dict[str, Any]:
    """取得類股輪動：用公司產業分類計算各產業平均漲跌幅"""
    try:
        close = finlab_data.get("price:收盤價")
        company = finlab_data.get("company_basic_info")

        available = close.index[close.index <= trade_date]
        if len(available) < 2:
            return {"error": "股價資料不足"}

        latest_d = available[-1]
        prev_d = available[-2]

        # 建立 stock_id -> industry 對應
        industry_map = {}
        if "stock_id" in company.columns and "產業類別" in company.columns:
            for _, row in company.iterrows():
                sid = row["stock_id"]
                ind = row.get("產業類別", "其他")
                if pd.notna(ind) and str(ind).strip():
                    industry_map[sid] = str(ind).strip()

        # 計算各股漲跌幅
        chg_pct = ((close.loc[latest_d] - close.loc[prev_d]) / close.loc[prev_d] * 100).fillna(0)

        # 按產業分組平均
        sectors = {}
        for sid in chg_pct.index:
            if sid in industry_map:
                ind = industry_map[sid]
                if ind not in sectors:
                    sectors[ind] = []
                sectors[ind].append(float(chg_pct[sid]))

        sector_avg = {}
        for ind, vals in sectors.items():
            if vals:
                sector_avg[ind] = round(float(np.mean([v for v in vals if not np.isnan(v)])), 2)

        sorted_sec = sorted(sector_avg.items(), key=lambda x: x[1], reverse=True)

        return {
            "top_3": [{"name": s[0], "chg": s[1]} for s in sorted_sec[:3]],
            "bottom_3": [{"name": s[0], "chg": s[1]} for s in sorted_sec[-3:]],
        }
    except Exception as e:
        print(f"⚠️ 類股數據取得失敗：{e}")
        return {"error": str(e)}


def get_top_movers(trade_date: pd.Timestamp) -> dict[str, Any]:
    """取得今日漲跌幅最大個股"""
    try:
        close = finlab_data.get("price:收盤價")
        available = close.index[close.index <= trade_date]
        if len(available) < 2:
            return {"error": "股價資料不足"}

        latest = available[-1]
        prev = available[-2]

        chg_pct = (close.loc[latest] - close.loc[prev]) / close.loc[prev] * 100

        company = finlab_data.get("company_basic_info")
        name_map = dict(zip(company["stock_id"], company["公司簡稱"]))

        top_gainers = chg_pct.nlargest(5)
        top_losers = chg_pct.nsmallest(5)

        gainers_list = []
        for sid, val in top_gainers.items():
            if pd.notna(val) and val > 0:
                gainers_list.append({
                    "id": str(sid),
                    "name": name_map.get(sid, str(sid)),
                    "chg": round(float(val), 2),
                })

        losers_list = []
        for sid, val in top_losers.items():
            if pd.notna(val) and val < 0:
                losers_list.append({
                    "id": str(sid),
                    "name": name_map.get(sid, str(sid)),
                    "chg": round(float(val), 2),
                })

        return {"top_gainers": gainers_list, "top_losers": losers_list}
    except Exception as e:
        print(f"⚠️ 個股漲跌幅取得失敗：{e}")
        return {"error": str(e)}


def get_margin_changes(trade_date: pd.Timestamp) -> dict[str, Any]:
    """取得借券賣出變化（替代融資券，因 margin_transactions 在此版 FinLab 不可用）"""
    try:
        sl = finlab_data.get("security_lending_sell:借券賣出餘額")

        available = sl.index[sl.index <= trade_date]
        if len(available) < 2:
            return {"error": "借券資料不足"}

        latest = available[-1]
        prev = available[-2]

        today_total = sl.loc[latest].sum() / 1e7  # 萬張
        prev_total = sl.loc[prev].sum() / 1e7

        chg_pct = (today_total - prev_total) / prev_total * 100 if prev_total > 0 else 0

        # 借券賣出餘額前 3 名
        top_short = sl.loc[latest].nlargest(3) / 1000  # 張
        company = finlab_data.get("company_basic_info")
        name_map = dict(zip(company["stock_id"], company["公司簡稱"]))

        top_names = []
        for sid, val in top_short.items():
            name = name_map.get(sid, str(sid))
            if pd.notna(val) and val > 0:
                top_names.append(f"{name}({sid}) {val:,.0f}張")

        return {
            "short_balance_wan": round(float(today_total), 2),
            "short_chg_pct": round(float(chg_pct), 2),
            "short_direction": "增加" if chg_pct >= 0 else "減少",
            "top_short": top_names[:3],
        }
    except Exception as e:
        print(f"⚠️ 借券數據取得失敗：{e}")
        return {"error": str(e)}
    except Exception as e:
        print(f"⚠️ 融資券數據取得失敗：{e}")
        return {"error": str(e)}


def get_monthly_revenue_summary(trade_date: pd.Timestamp) -> dict[str, Any] | None:
    """取得最新月營收亮點（如果近期有公布）"""
    try:
        revenue = finlab_data.get("monthly_revenue:當月營收")
        rev_yoy = finlab_data.get("monthly_revenue:去年同月增減(%)")

        available = revenue.index[revenue.index <= trade_date]
        if len(available) == 0:
            return None

        latest_rev_date = available[-1]
        latest_month = latest_rev_date.month
        latest_year = latest_rev_date.year

        # 檢查是否為營收公布期（每月 1-12 日）
        # 如果 trade_date 的日期在 1-12 之間，代表正在營收公布期
        if trade_date.day < 1 or trade_date.day > 14:
            # 非營收公布期，仍嘗試提供最近一期摘要
            pass

        # 營收年增率前 5
        latest_yoy = rev_yoy.loc[latest_rev_date].dropna()
        top_rev = latest_yoy.nlargest(5)

        company = finlab_data.get("company_basic_info")
        name_map = dict(zip(company["stock_id"], company["公司簡稱"]))

        highlights = []
        for sid, yoy_val in top_rev.items():
            if pd.notna(yoy_val) and 20 < yoy_val < 1000:
                # 過濾極端值（年增超過 1000% 通常是基期效應）
                highlights.append({
                    "id": str(sid),
                    "name": name_map.get(sid, str(sid)),
                    "yoy_pct": round(float(yoy_val), 1),
                })

        # 只回傳有意義的結果
        if not highlights:
            return None

        roc_year = latest_rev_date.year - 1911
        return {
            "month_label": f"民國{roc_year}年{latest_month}月",
            "highlights": highlights,
        }
    except Exception as e:
        print(f"⚠️ 月營收數據取得失敗：{e}")
        return None


# ══════════════════════════════════════════════════════════
# 2. 草稿生成層
# ══════════════════════════════════════════════════════════

def fmt_num(n: float, unit: str = "") -> str:
    """格式化數字，正值加上 + 號"""
    if n >= 0:
        return f"+{n:,.0f}{unit}"
    return f"{n:,.0f}{unit}"


def fmt_pct(n: float) -> str:
    """格式化百分比"""
    if n >= 0:
        return f"+{n:.2f}%"
    return f"{n:.2f}%"


def generate_drafts(data: dict[str, Any]) -> list[dict[str, Any]]:
    """根據數據產生 6-8 則 Threads 貼文草稿"""
    drafts = []

    # ── 1. 大盤快報 ──
    market = data.get("market")
    if market and "error" not in market:
        draft_1 = (
            f"{market['arrow']} 台股{market['direction']}\n\n"
            f"{market['index']:,.0f} 點  {fmt_pct(market['change_pct'])}\n"
            f"成交 {market['volume_billion']:.0f} 億"
        )
        drafts.append({
            "order": 1,
            "title": "📊 大盤快報",
            "content": draft_1,
            "char_count": len(draft_1),
            "category": "market",
        })

    # ── 2. 法人動向 ──
    inst = data.get("institutional")
    if inst and "error" not in inst:
        f, t, d = inst["foreign_today"], inst["trust_today"], inst["dealer_today"]
        lines = ["🏦 三大法人買賣超"]
        lines.append(f"外資 {fmt_num(f, '張')}  投信 {fmt_num(t, '張')}")
        lines.append(f"自營商 {fmt_num(d, '張')}")
        lines.append(f"合計 {fmt_num(inst['total_today'], '張')}")

        # 加上解讀
        f_3d = inst["foreign_3d"]
        if f > 0 and f_3d > 0:
            lines.append("外資連續買超，態度偏多")
        elif f < 0 and f_3d < 0:
            lines.append("外資持續調節，短線觀望")
        elif f > 0 and f_3d < 0:
            lines.append("外資今日轉買，留意是否只是短線回補")

        draft_2 = "\n".join(lines)
        drafts.append({
            "order": 2,
            "title": "🏦 法人動向",
            "content": draft_2,
            "char_count": len(draft_2),
            "category": "institutional",
        })

    # ── 3. 外資重點進出 ──
    if inst and inst.get("top_foreign_buy"):
        lines = ["🔍 外資買超重點"]
        for item in inst["top_foreign_buy"][:3]:
            lines.append(f"• {item}")
        draft_3 = "\n".join(lines)
        if len(draft_3) <= 200:
            drafts.append({
                "order": 3,
                "title": "🔍 外資買超重點",
                "content": draft_3,
                "char_count": len(draft_3),
                "category": "institutional",
            })

    # ── 4. 類股輪動 ──
    sectors = data.get("sectors")
    if sectors and "error" not in sectors:
        lines = ["🔥 類股輪動"]
        if sectors.get("top_3"):
            lines.append("強勢：")
            for s in sectors["top_3"]:
                lines.append(f"  {s['name']} {fmt_pct(s['chg'])}")
        if sectors.get("bottom_3"):
            lines.append("弱勢：")
            for s in sectors["bottom_3"]:
                lines.append(f"  {s['name']} {fmt_pct(s['chg'])}")
        draft_4 = "\n".join(lines)
        drafts.append({
            "order": 4,
            "title": "🔥 類股輪動",
            "content": draft_4,
            "char_count": len(draft_4),
            "category": "sectors",
        })

    # ── 5. 焦點個股 ──
    movers = data.get("movers")
    if movers and "error" not in movers:
        lines = ["📌 今日焦點"]
        for g in movers.get("top_gainers", [])[:3]:
            lines.append(f"  {g['name']}({g['id']}) {fmt_pct(g['chg'])}")
        draft_5 = "\n".join(lines)
        drafts.append({
            "order": 5,
            "title": "📌 今日焦點個股",
            "content": draft_5,
            "char_count": len(draft_5),
            "category": "movers",
        })

    # ── 6. 籌碼面（借券） ──
    margin = data.get("margin")
    if margin and "error" not in margin:
        lines = ["💳 借券賣出觀察"]
        lines.append(
            f"借券賣出餘額 {margin['short_balance_wan']:.0f} 萬張"
            f"（{margin['short_direction']} {abs(margin['short_chg_pct']):.1f}%）"
        )
        for item in margin.get("top_short", []):
            lines.append(f"  {item}")
        draft_6 = "\n".join(lines)
        drafts.append({
            "order": 6,
            "title": "💳 借券賣出觀察",
            "content": draft_6,
            "char_count": len(draft_6),
            "category": "margin",
        })

    # ── 7. 營收亮點（如果有） ──
    rev = data.get("revenue")
    if rev and rev.get("highlights"):
        lines = [f"💰 營收亮點（{rev['month_label']}）"]
        for h in rev["highlights"][:3]:
            lines.append(f"  {h['name']}({h['id']}) 年增 {h['yoy_pct']:+.1f}%")
        draft_7 = "\n".join(lines)
        drafts.append({
            "order": 7,
            "title": "💰 營收亮點",
            "content": draft_7,
            "char_count": len(draft_7),
            "category": "revenue",
        })

    # ── 8. 明日關注 ──
    draft_8 = (
        "👀 明天可以留意\n\n"
        "．美股指數期貨走勢\n"
        "．外資買賣超是否延續\n"
        "．強勢類股持續性\n"
        "．櫃買指數表現（中小型股動能）\n\n"
        "⚠️ 以上僅為盤後數據整理，不構成投資建議，投資決策請自行評估風險。"
    )
    drafts.append({
        "order": 8,
        "title": "👀 明日關注",
        "content": draft_8,
        "char_count": len(draft_8),
        "category": "outlook",
    })

    # ── 風險提醒（獨立貼文） ──
    final_drafts = []
    risk_added = False
    for d in drafts:
        if not risk_added and d["category"] == "outlook":
            # 已經有風險提醒，跳過
            risk_added = True
        final_drafts.append(d)

    # 如果 outlook 貼文不存在，獨立加一條
    if not risk_added and final_drafts:
        d_risk = {
            "order": final_drafts[-1]["order"] + 1,
            "title": "⚠️ 風險提醒",
            "content": "⚠️ 以上僅為盤後數據整理與觀察，不構成投資建議。市場有風險，投資決策請自行判斷。",
            "char_count": 55,
            "category": "disclaimer",
        }
        final_drafts.append(d_risk)

    return final_drafts


def generate_single_draft(data: dict[str, Any]) -> list[dict[str, Any]]:
    """將所有數據濃縮成 1 則 Threads 貼文（< 500 字）"""
    lines = []

    # 大盤
    market = data.get("market")
    if market and "error" not in market:
        lines.append(
            f"{market['arrow']} 台股 {market['index']:,.0f}（{fmt_pct(market['change_pct'])}）"
            f"｜成交 {market['volume_billion']:,.0f} 億"
        )

    # 法人（用萬張簡化）
    inst = data.get("institutional")
    if inst and "error" not in inst:
        f_wan = inst["foreign_today"] / 10000
        t_wan = inst["trust_today"] / 10000
        lines.append(f"\n🏦 外資 {f_wan:+.1f} 萬張｜投信 {t_wan:+.1f} 萬張")
        # 外資買超重點（只取名稱，去掉代號和張數）
        if inst.get("top_foreign_buy"):
            names = []
            for item in inst["top_foreign_buy"][:3]:
                # 格式："國泰金(2882) +19902張" → 取括號前的名稱
                name = item.split("(")[0].strip()
                if name and not name[0].isdigit():
                    names.append(name)
            if names:
                lines.append(f"買超：{'、'.join(names)}")

    # 類股（各取前 2）
    sectors = data.get("sectors")
    if sectors and "error" not in sectors:
        top = sectors.get("top_3", [])[:2]
        bot = sectors.get("bottom_3", [])[-2:]
        if top:
            top_str = "、".join(f"{s['name']} {fmt_pct(s['chg'])}" for s in top)
            lines.append(f"\n🔥 {top_str}")
        if bot:
            bot_str = "、".join(f"{s['name']} {fmt_pct(s['chg'])}" for s in bot)
            lines.append(f"💚 {bot_str}")

    # 焦點個股（只取名稱）
    movers = data.get("movers")
    if movers and "error" not in movers:
        gainers = movers.get("top_gainers", [])[:3]
        if gainers:
            names = [g["name"] for g in gainers]
            lines.append(f"\n📌 {'、'.join(names)} 領漲")

    # 風險提醒
    lines.append("\n⚠️ 盤後數據整理，非投資建議")

    content = "\n".join(lines)

    # 確保不超過 500 字
    if len(content) > 500:
        content = content[:497] + "..."

    return [{
        "order": 1,
        "title": "📊 台股盤後快報",
        "content": content,
        "char_count": len(content),
        "category": "daily_summary",
    }]


# ══════════════════════════════════════════════════════════
# 3. LLM 潤稿層（選用）
# ══════════════════════════════════════════════════════════

def enhance_with_llm(drafts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """使用 Ollama 潤稿，讓文案更像真人語氣"""
    try:
        from backend.services.ollama_client import OllamaClient

        client = OllamaClient()
    except ImportError:
        try:
            import requests

            base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
            model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")

            # 測試連線
            resp = requests.get(f"{base_url}/api/tags", timeout=5)
            if resp.status_code != 200:
                print("⚠️ Ollama 未啟動，跳過 LLM 潤稿")
                return drafts

            def call_llm(prompt: str) -> str:
                resp = requests.post(
                    f"{base_url}/api/generate",
                    json={"model": model, "prompt": prompt, "stream": False},
                    timeout=30,
                )
                return resp.json().get("response", "")

        except Exception:
            print("⚠️ Ollama 連線失敗，跳過 LLM 潤稿")
            return drafts

    system_prompt = (
        "你是一位台灣財經 Threads 小編。請將下面的貼文草稿改寫成更自然的口語。"
        "規則：1) 保持原數據不變 2) 不要編造數字 "
        "3) 不要用「整體來看」「值得注意的是」等制式用語 "
        "4) 可以小幅度調整語氣讓它更像真人發文 "
        "5) 禁止使用以下詞語：必漲、必跌、穩賺、無腦買、目標價、保證獲利、明牌、抄底、追高 "
        "6) 字數不要超過原文太多 "
        "7) 輸出直接給改寫後的貼文，不要加任何說明"
    )

    enhanced = []
    for d in drafts:
        try:
            prompt = f"{system_prompt}\n\n原文：\n{d['content']}\n\n改寫："
            new_text = call_llm(prompt).strip()
            if new_text and len(new_text) > 10:
                d["content"] = new_text
                d["char_count"] = len(new_text)
                d["llm_enhanced"] = True
                print(f"  ✅ LLM 潤稿：{d['title']}")
            else:
                print(f"  ⏭️ 跳過（回傳過短）：{d['title']}")
        except Exception as e:
            print(f"  ⚠️ 潤稿失敗：{d['title']} — {e}")
        enhanced.append(d)

    return enhanced


# ══════════════════════════════════════════════════════════
# 4. 輸出版面
# ══════════════════════════════════════════════════════════

def save_outputs(
    drafts: list[dict[str, Any]],
    data_snapshot: dict[str, Any],
    trade_date: pd.Timestamp,
) -> tuple[Path, Path]:
    """儲存 JSON 和 Markdown 輸出"""
    date_str = trade_date.strftime("%Y%m%d")
    roc_year = trade_date.year - 1911
    display_date = f"{trade_date.year}/{trade_date.month:02d}/{trade_date.day:02d}"
    display_roc = f"民國{roc_year}年{trade_date.month}月{trade_date.day}日"

    # ── JSON 結構化輸出 ──
    json_path = DRAFTS_DIR / f"threads_drafts_{date_str}.json"
    output = {
        "generated_at": datetime.now().isoformat(),
        "trade_date": str(trade_date.date()),
        "display_date": display_date,
        "display_roc": display_roc,
        "total_posts": len(drafts),
        "data_snapshot": data_snapshot,
        "posts": drafts,
    }
    json_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n📄 JSON 已儲存：{json_path}")

    # ── Markdown 審閱用輸出 ──
    md_path = DRAFTS_DIR / f"threads_drafts_{date_str}.md"
    md_lines = [
        f"# Threads 每日發文草稿",
        f"",
        f"**交易日**：{display_date}（{display_roc}）",
        f"**產生時間**：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"**總貼文數**：{len(drafts)} 則",
        f"",
        f"---",
        f"",
        f"## 📊 今日數據摘要",
        f"",
    ]

    market = data_snapshot.get("market", {})
    if market and "error" not in market:
        md_lines.extend([
            f"- **加權指數**：{market.get('index', 'N/A'):,.0f} 點",
            f"- **漲跌**：{market.get('direction', 'N/A')} {abs(market.get('change', 0)):.0f} 點（{market.get('change_pct', 0):+.2f}%）",
            f"- **成交量**：{market.get('volume_billion', 0):.0f} 億元",
            f"",
        ])

    inst = data_snapshot.get("institutional", {})
    if inst and "error" not in inst:
        total = inst.get("total_today", 0)
        md_lines.extend([
            f"- **三大法人合計**：{total:+,.0f} 張",
            f"- **外資**：{inst.get('foreign_today', 0):+,.0f} 張 | **投信**：{inst.get('trust_today', 0):+,.0f} 張",
            f"",
        ])

    md_lines.extend(["---", "", "## 📝 貼文草稿", ""])

    for d in drafts:
        md_lines.extend([
            f"### {d['order']}. {d['title']}",
            f"",
            f"```",
            d["content"],
            f"```",
            f"",
            f"📏 字數：{d['char_count']} 字 | 🏷️ 分類：{d.get('category', 'general')}",
            f"",
        ])

    md_lines.extend([
        "---",
        "",
        "## ⚠️ 發布前檢查清單",
        "",
        "- [ ] 數字是否正確對照原始數據？",
        "- [ ] 有無禁用詞（必漲、目標價、保證獲利等）？",
        "- [ ] 語氣是否像真人而非 AI？",
        "- [ ] 風險提醒是否包含？",
        "- [ ] 是否需要微調語氣或補充當前市場背景？",
        "",
        "---",
        "",
        "*本草稿由 Threads 每日發文系統自動產生，僅供參考，不構成投資建議。*",
    ])

    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    print(f"📄 Markdown 已儲存：{md_path}")

    return json_path, md_path


def print_drafts(drafts: list[dict[str, Any]]):
    """終端機預覽"""
    print("\n" + "=" * 50)
    print("  Threads 發文草稿預覽")
    print("=" * 50)
    for d in drafts:
        print(f"\n── {d['order']}. {d['title']} ({d['char_count']}字) ──")
        print(d["content"])


# ══════════════════════════════════════════════════════════
# 5. 主流程
# ══════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="Threads 每日發文草稿系統")
    parser.add_argument("--date", help="指定日期（YYYYMMDD），預設為最新交易日")
    parser.add_argument("--llm", action="store_true", help="啟用 Ollama 潤稿")
    parser.add_argument("--print", action="store_true", dest="print_only",
                        help="僅列印不存檔")
    parser.add_argument("--multi", action="store_true",
                        help="產生多則串文（預設為單則濃縮貼文）")
    args = parser.parse_args()

    print("\n🚀 Threads 每日發文草稿系統")
    print("=" * 50)

    # 1. 解析交易日
    trade_date = resolve_trade_date(args.date)
    roc_year = trade_date.year - 1911
    print(f"\n📅 交易日：{trade_date.strftime('%Y/%m/%d')}（民國{roc_year}年{trade_date.month}月{trade_date.day}日）")

    # 2. 取得各項數據
    print("\n📊 正在取得數據...")
    data_snapshot = {}

    print("  ⏳ 大盤快照...")
    data_snapshot["market"] = get_market_snapshot(trade_date)

    print("  ⏳ 三大法人...")
    data_snapshot["institutional"] = get_institutional_flow(trade_date)

    print("  ⏳ 類股輪動...")
    data_snapshot["sectors"] = get_sector_movers(trade_date)

    print("  ⏳ 個股漲跌幅...")
    data_snapshot["movers"] = get_top_movers(trade_date)

    print("  ⏳ 融資券...")
    data_snapshot["margin"] = get_margin_changes(trade_date)

    print("  ⏳ 月營收亮點...")
    data_snapshot["revenue"] = get_monthly_revenue_summary(trade_date)

    # 3. 檢查哪些數據成功
    success_count = sum(1 for v in data_snapshot.values() if v and "error" not in v)
    error_fields = [k for k, v in data_snapshot.items() if v and "error" in v]
    if error_fields:
        print(f"\n⚠️ 部分數據取得失敗：{', '.join(error_fields)}，將跳過相關貼文")

    if success_count == 0:
        print("\n❌ 所有數據取得失敗，無法產生草稿。請檢查 FINLAB_API_TOKEN 和網路連線。")
        sys.exit(1)

    # 4. 產生草稿（預設單則，--multi 改用串文）
    print("\n✍️ 正在產生草稿...")
    if args.multi:
        drafts = generate_drafts(data_snapshot)
    else:
        drafts = generate_single_draft(data_snapshot)
    print(f"  產生了 {len(drafts)} 則貼文草稿")

    # 5. LLM 潤稿（選用）
    if args.llm:
        print("\n🤖 使用 LLM 潤稿中...")
        drafts = enhance_with_llm(drafts)

    # 6. 輸出
    if args.print_only:
        print_drafts(drafts)
    else:
        print_drafts(drafts)
        json_path, md_path = save_outputs(drafts, data_snapshot, trade_date)
        print(f"\n✅ 完成！請至 {md_path} 審閱草稿後發布。")

    # 7. 發布提示
    print("\n💡 發布方式：")
    print("   1. 打開 {}/{} 審閱草稿".format(
        DRAFTS_DIR.name, f"threads_drafts_{trade_date.strftime('%Y%m%d')}.md"
    ))
    print("   2. 逐則複製到 Threads App 發布")
    print("   3. 或使用 Meta Threads API 排程發布（需設定 Meta 開發者應用程式）")


if __name__ == "__main__":
    main()