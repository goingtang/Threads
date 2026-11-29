#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gmail 草稿通知
==============
將 Threads 草稿透過 Gmail SMTP 發送到指定信箱，附帶 GitHub Issue 審閱連結。

環境變數：
  GMAIL_USER         - 發件 Gmail（如 kimtalk888@gmail.com）
  GMAIL_APP_PASSWORD - Gmail 應用程式密碼（非登入密碼）
  NOTIFY_EMAIL       - 收件信箱（預設同 GMAIL_USER）
  ISSUE_URL          - GitHub Issue 連結（由 workflow 傳入）
"""

from __future__ import annotations

import json
import os
import smtplib
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path


def send_draft_email(draft_json_path: str, issue_url: str = "") -> bool:
    """發送草稿通知郵件"""
    gmail_user = os.getenv("GMAIL_USER", "")
    gmail_password = os.getenv("GMAIL_APP_PASSWORD", "")
    notify_email = os.getenv("NOTIFY_EMAIL", gmail_user)

    if not gmail_user or not gmail_password:
        print("⚠️ 未設定 GMAIL_USER / GMAIL_APP_PASSWORD，跳過郵件通知")
        return False

    # 讀取草稿
    with open(draft_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    posts = data.get("posts", [])
    trade_date = data.get("display_date", "")
    display_roc = data.get("display_roc", "")
    market = data.get("data_snapshot", {}).get("market", {})
    inst = data.get("data_snapshot", {}).get("institutional", {})

    # 組合 HTML 郵件
    html_parts = [
        '<div style="font-family:sans-serif;max-width:600px;margin:0 auto;">',
        f'<h2 style="color:#1a1a1a;">📝 Threads 草稿審閱</h2>',
        f'<p style="color:#666;">交易日：{trade_date}（{display_roc}）</p>',
    ]

    # 數據摘要
    if market and "error" not in market:
        direction = market.get("direction", "")
        arrow = "📈" if direction == "上漲" else "📉"
        html_parts.append(
            f'<div style="background:#f5f5f5;padding:12px;border-radius:8px;margin:12px 0;">'
            f'<strong>{arrow} 大盤</strong>：{market.get("index", 0):,.0f} 點 '
            f'{market.get("change_pct", 0):+.2f}%｜成交 {market.get("volume_billion", 0):,.0f} 億'
            f'</div>'
        )

    if inst and "error" not in inst:
        html_parts.append(
            f'<div style="background:#f5f5f5;padding:12px;border-radius:8px;margin:12px 0;">'
            f'<strong>🏦 法人</strong>：外資 {inst.get("foreign_today", 0):+,.0f} 張｜'
            f'投信 {inst.get("trust_today", 0):+,.0f} 張'
            f'</div>'
        )

    # 貼文草稿
    html_parts.append('<h3 style="margin-top:20px;">📋 貼文草稿（共 {} 則）</h3>'.format(len(posts)))
    for p in posts:
        content_escaped = p.get("content", "").replace("\n", "<br>")
        html_parts.append(
            f'<div style="border:1px solid #e0e0e0;border-radius:8px;padding:12px;margin:8px 0;">'
            f'<strong>{p.get("order", "")}. {p.get("title", "")}</strong>'
            f'<span style="color:#999;font-size:12px;margin-left:8px;">{p.get("char_count", 0)} 字</span>'
            f'<pre style="white-space:pre-wrap;font-family:sans-serif;margin:8px 0 0 0;font-size:14px;">{content_escaped}</pre>'
            f'</div>'
        )

    # 審閱按鈕
    if issue_url:
        html_parts.append(
            f'<div style="text-align:center;margin:24px 0;">'
            f'<a href="{issue_url}" style="display:inline-block;background:#0095f6;color:white;'
            f'padding:12px 32px;border-radius:8px;text-decoration:none;font-weight:bold;">'
            f'✅ 審閱並發布（留言 /publish）</a>'
            f'</div>'
            f'<p style="color:#999;font-size:12px;text-align:center;">'
            f'點擊上方按鈕前往 GitHub Issue，確認內容後留言 <code>/publish</code> 即自動發布到 Threads。</p>'
        )
    else:
        html_parts.append(
            '<p style="color:#999;font-size:12px;">請到 GitHub Repo 的 Issues 分頁審閱並留言 /publish 發布。</p>'
        )

    html_parts.append(
        '<hr style="border:none;border-top:1px solid #eee;margin:20px 0;">'
        '<p style="color:#999;font-size:11px;">⚠️ 以上僅為盤後數據整理，不構成投資建議。'
        '此郵件由 Threads 每日發文系統自動發送。</p>'
        '</div>'
    )

    html_body = "\n".join(html_parts)

    # 純文字備援
    text_lines = [f"Threads 草稿審閱 - {trade_date}", ""]
    for p in posts:
        text_lines.append(f"{p.get('order', '')}. {p.get('title', '')}")
        text_lines.append(p.get("content", ""))
        text_lines.append("")
    if issue_url:
        text_lines.append(f"審閱連結：{issue_url}")
        text_lines.append("確認後留言 /publish 即自動發布。")
    text_body = "\n".join(text_lines)

    # 建立郵件
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"📝 Threads 草稿審閱 - {trade_date}"
    msg["From"] = gmail_user
    msg["To"] = notify_email
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    # 發送
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
            server.login(gmail_user, gmail_password)
            server.sendmail(gmail_user, notify_email, msg.as_string())
        print(f"✅ 郵件已發送至 {notify_email}")
        return True
    except Exception as e:
        print(f"❌ 郵件發送失敗：{e}")
        return False


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="發送 Threads 草稿通知郵件")
    parser.add_argument("draft_json", help="草稿 JSON 檔案路徑")
    parser.add_argument("--issue-url", default="", help="GitHub Issue 連結")
    args = parser.parse_args()

    success = send_draft_email(args.draft_json, args.issue_url)
    sys.exit(0 if success else 1)