import json
import os
import sys
import time

import requests
from bs4 import BeautifulSoup

# 仅保留项目原先配置的热搜来源，不新增平台。
SOURCE_URL = "https://top.open2hub.com/channel/general"
TARGET_PLATFORMS = ["抖音", "微博", "网易新闻", "知乎", "必应"]
MAX_ITEMS_PER_PLATFORM = 20
OUTPUT_FILE = "data/hot.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://top.open2hub.com/",
}


def get_platform_name(card):
    """优先使用页面提供的平台标识，兼容当前及旧版 HTML。"""
    name = (card.get("data-hit-title") or "").strip()
    if name:
        return name

    title = card.select_one(".platform-title")
    if not title:
        return ""

    # 避免把“在新窗口打开”等无障碍提示读入平台名称。
    visible = title.select_one("a span:not(.sr-only)")
    if visible:
        return visible.get_text(" ", strip=True)
    return title.get_text(" ", strip=True).replace("（在新窗口打开）", "").strip()


def parse_card(card):
    items = []
    links = card.select("a.list-item-link")

    for link in links:
        title_node = link.select_one(".list-text")
        if title_node:
            title = title_node.get_text(" ", strip=True)
        else:
            # 兼容旧版列表结构。
            title = link.get_text(" ", strip=True)

        href = (link.get("href") or "").strip()
        if not title or not href:
            continue

        rank_node = link.select_one(".list-number")
        rank = rank_node.get_text(strip=True) if rank_node else str(len(items) + 1)

        items.append({
            "rank": rank,
            "title": title,
            "url": href,
        })

        if len(items) >= MAX_ITEMS_PER_PLATFORM:
            break

    return items


def parse_hot_data(html):
    soup = BeautifulSoup(html, "html.parser")
    hot_data = []

    # 当前页面使用 .card-rebang + data-hit-title；
    # 同时保留旧版卡片选择器，避免上游小幅调整时再次整体失效。
    cards = soup.select(".card-rebang")
    if not cards:
        cards = soup.select(".col-12.col-md-6.col-xl-4")

    if not cards:
        raise RuntimeError("页面中未找到热榜卡片，可能是上游 HTML 结构变化")

    # 按原项目配置顺序输出，每个平台只保留一组有效榜单。
    platform_items = {}
    for card in cards:
        platform = get_platform_name(card)
        if platform not in TARGET_PLATFORMS or platform in platform_items:
            continue

        items = parse_card(card)
        if items:
            platform_items[platform] = items

    for platform in TARGET_PLATFORMS:
        if platform in platform_items:
            hot_data.append({
                "platform": platform,
                "items": platform_items[platform],
            })

    if not hot_data:
        found = sorted({
            get_platform_name(card)
            for card in cards
            if get_platform_name(card)
        })
        raise RuntimeError(
            "未匹配到原配置的热搜来源。页面识别到的平台：" + ", ".join(found)
        )

    return hot_data


def main():
    session = requests.Session()
    last_error = None

    for attempt in range(1, 4):
        try:
            response = session.get(
                SOURCE_URL,
                headers=HEADERS,
                timeout=(10, 30),
            )
            response.raise_for_status()
            response.encoding = response.apparent_encoding or "utf-8"

            hot_data = parse_hot_data(response.text)

            # 先完成解析和校验，再写入临时文件并原子替换。
            os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
            temp_file = OUTPUT_FILE + ".tmp"
            with open(temp_file, "w", encoding="utf-8") as file:
                json.dump(hot_data, file, ensure_ascii=False, indent=2)
                file.write("\n")
            os.replace(temp_file, OUTPUT_FILE)

            total = sum(len(item["items"]) for item in hot_data)
            print(
                f"热搜更新成功：{len(hot_data)} 个来源，"
                f"共 {total} 条数据"
            )
            for item in hot_data:
                print(f"  {item['platform']}: {len(item['items'])} 条")
            return

        except Exception as exc:
            last_error = exc
            print(f"[WARN] 第 {attempt}/3 次热搜抓取失败：{exc}", file=sys.stderr)
            if attempt < 3:
                time.sleep(attempt * 2)

    # 抓取失败时保留上一次有效 hot.json，绝不写入空数组。
    raise RuntimeError(
        f"热搜抓取连续失败，已保留旧数据文件：{last_error}"
    )


if __name__ == "__main__":
    main()
