import json
import os
import re
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

URL = "https://top.open2hub.com/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": URL,
}
TARGET_PLATFORMS = ["抖音", "微博", "网易新闻", "知乎", "必应"]


def normalize_platform_name(text):
    """清理标题链接附带的辅助文案，例如“（在新窗口打开）”。"""
    text = re.sub(r"\s+", "", text or "")
    text = re.sub(r"[（(].*?[）)]", "", text)
    return text.strip()


def match_platform(raw_name):
    normalized = normalize_platform_name(raw_name)
    for platform in TARGET_PLATFORMS:
        if normalized == platform or normalized.startswith(platform):
            return platform
    return None


def find_platform_container(title_node):
    """从标题向上找最近的、确实包含多条榜单链接的容器。"""
    parent = title_node
    for _ in range(10):
        parent = parent.parent
        if parent is None:
            break

        links = parent.select("a.list-item-link")
        if len(links) >= 2:
            return parent

        # 兼容榜单链接 class 被改名的情况，但要求容器内至少有 3 个链接，
        # 避免误把标题链接或导航链接当成榜单。
        links = parent.select("a[href]")
        if len(links) >= 3:
            return parent
    return None


def extract_items(container, page_url, limit=20):
    links = container.select("a.list-item-link")
    if not links:
        links = container.select("a[href]")

    items = []
    seen = set()
    for link in links:
        href = urljoin(page_url, (link.get("href") or "").strip())
        if not href or href in seen or href.startswith("javascript:"):
            continue

        number_node = link.select_one(".list-number")
        text_node = link.select_one(".list-text")
        title = (
            text_node.get_text(" ", strip=True)
            if text_node
            else link.get_text(" ", strip=True)
        )
        rank = number_node.get_text(" ", strip=True) if number_node else ""

        # 普通链接备用解析：从链接文本开头提取榜单序号。
        match = re.match(r"^\s*(\d+)\s*[.、．]?\s*(.*)$", title)
        if match:
            if not rank:
                rank = match.group(1)
            title = match.group(2).strip()

        title = re.sub(r"^\s*\d+\s*[.、．]?\s*", "", title).strip()
        if not title or len(title) < 2:
            continue

        seen.add(href)
        items.append({
            "rank": rank or str(len(items) + 1),
            "title": title,
            "url": href,
        })
        if len(items) >= limit:
            break

    return items


def main():
    response = requests.get(URL, headers=HEADERS, timeout=25)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or "utf-8"
    soup = BeautifulSoup(response.text, "html.parser")

    hot_data = []
    found_platforms = set()
    title_nodes = soup.select(".platform-title")

    # 主要按平台标题定位；同时兼容标题 class 改名后的 h2/h3/h4 结构。
    if not title_nodes:
        title_nodes = soup.select("h2, h3, h4")

    print(f"[INFO] 页面标题节点数：{len(title_nodes)}")
    for title_node in title_nodes:
        raw_name = title_node.get_text(" ", strip=True)
        platform = match_platform(raw_name)
        if not platform or platform in found_platforms:
            continue

        container = find_platform_container(title_node)
        if container is None:
            print(f"[WARN] {platform}: 标题匹配成功，但未找到榜单容器；原始标题={raw_name!r}")
            continue

        items = extract_items(container, URL)
        if items:
            hot_data.append({"platform": platform, "items": items})
            found_platforms.add(platform)
            print(f"[OK] {platform}: {len(items)} 条（标题={raw_name!r}）")
        else:
            print(f"[WARN] {platform}: 找到容器但没有榜单项；标题={raw_name!r}")

    for platform in TARGET_PLATFORMS:
        if platform not in found_platforms:
            print(f"[WARN] 未抓取到平台：{platform}")

    total = sum(len(entry["items"]) for entry in hot_data)
    if total == 0:
        print(
            f"[ERROR] 热榜解析结果为空。HTTP={response.status_code}, "
            f"HTML长度={len(response.text)}, platform-title数量={len(soup.select('.platform-title'))}"
        )
        sys.exit(1)

    os.makedirs("data", exist_ok=True)
    output_path = "data/hot.json"
    temp_path = output_path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(hot_data, file, ensure_ascii=False, indent=2)
    os.replace(temp_path, output_path)

    print(f"[SUCCESS] hot.json 更新完成：{len(hot_data)} 个平台，共 {total} 条")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] 热榜抓取失败：{type(exc).__name__}: {exc}")
        print("[INFO] 未覆盖已有 data/hot.json")
        sys.exit(1)
