#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Threads API 客戶端
==================
透過 Meta Graph API 發布文字貼文到 Threads。

前置設定（一次性）：
1. 到 https://developers.facebook.com/ 建立應用程式
2. 在應用程式設定中新增「Threads」產品
3. 取得 Instagram 專業帳號的 Threads User ID
4. 產生長期存取權杖（Long-lived access token）

API 文件：https://developers.facebook.com/docs/threads

Threads API 流程：
  POST /{user-id}/threads       → 建立媒體容器（creation_id）
  POST /{user-id}/threads_publish → 發布媒體容器
  GET  /{user-id}/threads       → 查詢已發布貼文

使用方式：
  python threads_api_client.py drafts/threads_drafts_20260114.json
  python threads_api_client.py --dry-run drafts/threads_drafts_20260114.json
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests

# ── 環境變數 ──────────────────────────────────────────
THREADS_USER_ID = os.getenv("THREADS_USER_ID", "")
THREADS_ACCESS_TOKEN = os.getenv("THREADS_ACCESS_TOKEN", "")
THREADS_API_BASE = "https://graph.threads.net/v1.0"

# ── 驗證 ──────────────────────────────────────────────


def check_credentials() -> None:
    """檢查必要環境變數是否設定"""
    missing = []
    if not THREADS_USER_ID:
        missing.append("THREADS_USER_ID")
    if not THREADS_ACCESS_TOKEN:
        missing.append("THREADS_ACCESS_TOKEN")
    if missing:
        print(f"❌ 缺少環境變數：{', '.join(missing)}")
        print()
        print("請先完成以下設定：")
        print("1. 到 https://developers.facebook.com/ 建立應用程式")
        print("2. 取得 Threads User ID 和 Access Token")
        print("3. 設定為環境變數或 GitHub Secret")
        print()
        print("詳見 README.md 的「Threads API 設定」章節")
        sys.exit(1)


def verify_token() -> dict[str, Any]:
    """驗證 access token 是否有效"""
    url = f"{THREADS_API_BASE}/me"
    resp = requests.get(
        url,
        params={
            "fields": "id,username,threads_profile_picture_url",
            "access_token": THREADS_ACCESS_TOKEN,
        },
        timeout=15,
    )
    if resp.status_code != 200:
        print(f"❌ Token 驗證失敗：{resp.status_code} {resp.text}")
        print()
        print("可能原因：")
        print("- Token 已過期（長期 token 有效期 60 天，需手動刷新）")
        print("- 應用程式尚未取得 threads_basic 權限")
        print("- Instagram 帳號不是專業帳號")
        sys.exit(1)

    data = resp.json()
    print(f"✅ 驗證成功：@{data.get('username', 'unknown')}")
    return data


# ── 核心 API ──────────────────────────────────────────


def create_thread(text: str) -> str | None:
    """建立 Threads 媒體容器（尚未發布）

    Args:
        text: 貼文文字（上限 500 字元）

    Returns:
        creation_id: 媒體容器 ID，失敗回傳 None
    """
    # Threads API 文字上限 500 字元
    if len(text) > 500:
        text = text[:497] + "..."

    url = f"{THREADS_API_BASE}/{THREADS_USER_ID}/threads"
    resp = requests.post(
        url,
        data={
            "media_type": "TEXT",
            "text": text,
            "access_token": THREADS_ACCESS_TOKEN,
        },
        timeout=15,
    )

    if resp.status_code != 200:
        print(f"  ❌ 建立失敗：{resp.status_code} {resp.text}")
        return None

    creation_id = resp.json().get("id")
    print(f"  ✅ 建立容器：{creation_id}")
    return creation_id


def publish_thread(creation_id: str) -> str | None:
    """發布已建立的 Threads 媒體容器

    Args:
        creation_id: create_thread() 回傳的容器 ID

    Returns:
        thread_id: 已發布貼文的 ID，失敗回傳 None
    """
    url = f"{THREADS_API_BASE}/{THREADS_USER_ID}/threads_publish"
    resp = requests.post(
        url,
        data={
            "creation_id": creation_id,
            "access_token": THREADS_ACCESS_TOKEN,
        },
        timeout=15,
    )

    if resp.status_code != 200:
        print(f"  ❌ 發布失敗：{resp.status_code} {resp.text}")
        return None

    thread_id = resp.json().get("id")
    print(f"  ✅ 已發布：{thread_id}")
    return thread_id


def post_thread(text: str) -> bool:
    """一鍵發布 Threads 貼文（建立 + 發布）

    Returns:
        True 成功，False 失敗
    """
    creation_id = create_thread(text)
    if not creation_id:
        return False

    # Threads API 建議在建立和發布之間等待幾秒
    time.sleep(2)

    return publish_thread(creation_id) is not None


def post_threads_sequence(posts: list[dict[str, Any]], dry_run: bool = False) -> dict[str, int]:
    """發布一整串 Threads 貼文

    每則貼文之間等待間隔以符合 API 速率限制。

    Args:
        posts: 貼文列表（來自 drafts JSON 的 posts 欄位）
        dry_run: True 時只預覽不實際發布

    Returns:
        {"success": N, "failed": N}
    """
    results = {"success": 0, "failed": 0}

    print(f"\n{'🔍 預覽模式' if dry_run else '🚀 發布模式'}")
    print(f"總共 {len(posts)} 則貼文\n")

    for i, post in enumerate(posts, 1):
        title = post.get("title", f"貼文 {i}")
        text = post.get("content", "")

        print(f"── {i}. {title} ({post.get('char_count', len(text))}字) ──")

        if dry_run:
            print(f"  📝 預覽：{text[:80]}...")
            results["success"] += 1
        else:
            if post_thread(text):
                results["success"] += 1
            else:
                results["failed"] += 1
                print(f"  ⚠️ 第 {i} 則發布失敗，繼續嘗試下一則")

        # 間隔避免 rate limiting
        if i < len(posts):
            time.sleep(3)

    return results


# ── CLI ───────────────────────────────────────────────


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Threads API 貼文發布工具")
    parser.add_argument(
        "draft_file",
        nargs="?",
        help="草稿 JSON 檔案路徑（如 drafts/threads_drafts_20260114.json）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="預覽模式，不實際發布",
    )
    parser.add_argument(
        "--text",
        help="直接發布單一文字貼文（測試用）",
    )
    args = parser.parse_args()

    # 檢查
    check_credentials()
    verify_token()

    # 測試模式：單一貼文
    if args.text:
        print(f"\n發布測試貼文：{args.text[:50]}...")
        success = post_thread(args.text)
        print(f"\n結果：{'✅ 成功' if success else '❌ 失敗'}")
        return

    # 草稿模式：從 JSON 讀取
    if not args.draft_file:
        print("❌ 請指定草稿 JSON 檔案，或使用 --text 發布測試貼文")
        sys.exit(1)

    draft_path = Path(args.draft_file)
    if not draft_path.exists():
        print(f"❌ 找不到檔案：{draft_path}")
        sys.exit(1)

    with open(draft_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    posts = data.get("posts", [])
    if not posts:
        print("❌ JSON 中沒有貼文")
        sys.exit(1)

    results = post_threads_sequence(posts, dry_run=args.dry_run)

    # 摘要
    print(f"\n{'='*40}")
    print(f"發布完成：✅ {results['success']} 成功  ❌ {results['failed']} 失敗")


if __name__ == "__main__":
    main()