import json
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from pathlib import Path
import os
import re

# ======================= 配置区 =======================
CLOUDFLARE_ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
CLOUDFLARE_MODEL = "@cf/zai-org/glm-4.7-flash"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Connection": "keep-alive",
    "Referer": "https://bbs.hupu.com/",
}

ESPORTS_WORDS = [
    "电竞", "英雄联盟", "lpl", "lol", "tes", "blg", "ig", "edg", "lgd", "rng", "fpx", "jdg", "wbg", "nip",
    "王者荣耀", "tarzan", "mvp", "dota", "csgo", "瓦洛兰特", "lck", "kanavi", "cuzz", "bdd", "tsw", "cfo",
    "s16", "一图流", "jr热议", "皇子", "gank", "一血", "反蹲", "单杀", "游走", "蓝buff",
    "击杀", "团战", "韩援"
]

REMOVE_SUFFIX = [
    "-NBA新闻-虎扑社区", "-CBA专区-虎扑社区", "-篮球资讯-虎扑社区",
    "-足球话题区-虎扑社区", "-国际足球资讯-虎扑社区",
    "-英雄联盟-虎扑社区", "-虎扑社区"
]

def clean_title(title):
    title = title.strip()
    title = re.sub(r'^\d+\.?\s*', '', title)
    if len(title) < 4 or "来源：虎扑" in title:
        return ""
    for s in REMOVE_SUFFIX:
        title = title.replace(s, "")
    return title.strip()

def fetch_news(url):
    r = requests.get(url, headers=HEADERS, timeout=15)
    r.encoding = r.apparent_encoding
    return r.text

def parse_latest(html):
    soup = BeautifulSoup(html, "html.parser")
    result = []
    seen = set()
    for a in soup.find_all("a"):
        href = a.get("href", "")
        title = a.get_text(" ", strip=True)
        if not href or not title: continue
        if "bbs.hupu.com/" not in href: continue
        if not href.endswith(".html"): continue
        url = urljoin("https://www.hupu.com/", href)
        if url in seen: continue
        t = title.lower()
        if any(w in t for w in ESPORTS_WORDS): continue
        seen.add(url)
        clean_t = clean_title(title)
        if not clean_t: continue
        result.append({"title": clean_t, "url": url})
    return result

def fetch_weibo_sports():
    """
    从 REBANG 体育频道抓取微博体育榜。
    优先按微博卡片结构提取；页面 DOM 改版时，回退到 s.weibo.com 链接提取。
    """
    url = "https://top.open2hub.com/channel/sports"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://top.open2hub.com/"
    }

    try:
        response = requests.get(url, headers=headers, timeout=25)
        response.raise_for_status()
        response.encoding = response.apparent_encoding or "utf-8"
        soup = BeautifulSoup(response.text, "html.parser")

        # 第一优先级：通过页面中的“微博”平台标题定位卡片。
        candidate_links = []
        for platform_title in soup.select(".platform-title"):
            if platform_title.get_text(" ", strip=True) != "微博":
                continue

            parent = platform_title
            for _ in range(6):
                if parent is None:
                    break
                links = parent.select("a.list-item-link")
                if links:
                    candidate_links = links
                    break
                parent = parent.parent
            if candidate_links:
                break

        # 兼容页面 DOM / class / data-filter 改版：
        # 体育频道页面中微博榜单项链接指向 s.weibo.com。
        if not candidate_links:
            candidate_links = [
                link for link in soup.select("a[href]")
                if urlparse(urljoin(url, link.get("href", ""))).netloc.lower() in {
                    "s.weibo.com", "weibo.com", "www.weibo.com"
                }
            ]
            print(f"ℹ️ 使用微博链接备用解析方式，匹配到 {len(candidate_links)} 个链接")

        items = []
        seen_urls = set()

        for link in candidate_links:
            href = urljoin(url, link.get("href", "").strip())
            parsed = urlparse(href)
            if parsed.netloc.lower() not in {"s.weibo.com", "weibo.com", "www.weibo.com"}:
                continue
            if href in seen_urls:
                continue

            number_node = link.select_one(".list-number")
            text_node = link.select_one(".list-text")
            title = text_node.get_text(" ", strip=True) if text_node else link.get_text(" ", strip=True)

            rank = number_node.get_text(" ", strip=True) if number_node else ""
            if not rank:
                match = re.match(r"^\s*(\d+)\s*[.、．]?\s*(.*)$", title)
                if match:
                    rank = match.group(1)
                    title = match.group(2).strip()

            title = re.sub(r"^\s*\d+\s*[.、．]?\s*", "", title).strip()
            if not title:
                continue

            seen_urls.add(href)
            items.append({
                "title": title,
                "url": href,
                "rank": rank or str(len(items) + 1),
                "heat": str(max(500, 2000 - len(items) * 75))
            })

            if len(items) >= 20:
                break

        if items:
            print(f"✅ 成功抓取微博体育榜：{len(items)} 条")
            return items

        platform_count = len(soup.select(".platform-title"))
        weibo_link_count = sum(
            1 for link in soup.select("a[href]")
            if "weibo.com" in urlparse(urljoin(url, link.get("href", ""))).netloc.lower()
        )
        print(
            "⚠️ 体育页面未解析到微博榜单项；"
            f"HTTP {response.status_code}，页面标题={soup.title.get_text(' ', strip=True) if soup.title else '无'}，"
            f"platform-title 数量={platform_count}，微博域名链接数量={weibo_link_count}，"
            f"HTML 长度={len(response.text)}"
        )
        return []

    except Exception as e:
        print(f"❌ 抓取微博体育榜失败: {type(e).__name__}: {e}")
        return []

def generate_ai_hot(raw_posts):
    """
    使用 Cloudflare Workers AI 筛选微博体育热榜。
    调用失败或返回数据校验不通过时，直接回退原始榜单。
    热度值由本地根据原榜单排名计算。
    """
    if not raw_posts:
        print("❌ 未抓取到微博体育榜数据")
        return []

    if not CLOUDFLARE_ACCOUNT_ID or not CLOUDFLARE_API_TOKEN:
        print("⚠️ 未配置 Cloudflare 凭据，使用原始微博体育榜数据")
        return raw_posts[:20]

    clean_inputs = [
        {"rank": p.get("rank", ""), "title": p.get("title", ""), "url": p.get("url", "")}
        for p in raw_posts
    ]
    system_prompt = (
        "你是一名专业体育编辑。只从输入的微博体育榜中筛选体育事件，不得编造话题或链接。"
        "优先选择篮球、足球及其他综合体育内容，排除电竞和明显无关内容。"
        "只输出严格 JSON 数组，不要 Markdown 或解释。每个元素只包含 title、url、comment。"
        "comment 是简短自然的中文球迷短评，不超过18个汉字。"
    )
    user_prompt = (
        "请筛选最多20条、尽量15至20条值得关注的话题。title 可适度精简，"
        "url 必须逐字保留输入中的原始链接。以下是原始数据：\n"
        + json.dumps(clean_inputs, ensure_ascii=False)
    )

    api_url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        + CLOUDFLARE_ACCOUNT_ID
        + "/ai/run/"
        + CLOUDFLARE_MODEL
    )
    payload = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 2048
    }
    headers = {
        "Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}",
        "Content-Type": "application/json"
    }

    try:
        response = requests.post(api_url, headers=headers, json=payload, timeout=45)
        response.raise_for_status()
        data = response.json()
        if not data.get("success", False):
            raise ValueError(f"Cloudflare API 返回失败: {data.get('errors', [])}")

        result = data.get("result", {})
        content = result.get("response", "")
        if not content and result.get("choices"):
            content = result["choices"][0].get("message", {}).get("content", "")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Cloudflare API 未返回文本内容")

        content = content.strip()
        fence = chr(96) * 3
        if content.startswith(fence):
            content = re.sub(r"^" + re.escape(fence) + r"(?:json)?\s*", "", content, flags=re.IGNORECASE)
            content = re.sub(r"\s*" + re.escape(fence) + r"$", "", content)
        left, right = content.find("["), content.rfind("]")
        if left < 0 or right < left:
            raise ValueError("模型返回内容中没有有效 JSON 数组")

        items = json.loads(content[left:right + 1])
        if not isinstance(items, list):
            raise ValueError("模型返回的数据不是 JSON 数组")

        original_by_url = {
            post.get("url", ""): (index, post)
            for index, post in enumerate(raw_posts)
            if post.get("url")
        }
        validated, seen_urls = [], set()
        for item in items:
            if not isinstance(item, dict):
                continue
            url = item.get("url", "")
            title = str(item.get("title", "")).strip()
            if not url or url not in original_by_url or url in seen_urls or not title:
                continue

            index, original = original_by_url[url]
            comment = str(item.get("comment", "微博体育热榜")).strip() or "微博体育热榜"
            validated.append({
                "title": title,
                "url": url,
                "heat": str(max(500, 2000 - index * 75)),
                "comment": comment[:18]
            })
            seen_urls.add(url)
            if len(validated) >= 20:
                break

        if len(validated) >= 3:
            print(f"✅ Cloudflare Workers AI 筛选完成：{len(validated)} 条")
            return validated
        raise ValueError(f"模型有效结果不足3条：{len(validated)}条")

    except Exception as e:
        print(f"⚠️ Cloudflare Workers AI 调用或校验失败：{e}")
        print("↩️ 回退到原始微博体育榜数据")
        return raw_posts[:20]

if __name__ == "__main__":
    print("📰 开始抓取最新资讯（虎扑）...")
    latest = []
    try:
        html = fetch_news("https://www.hupu.com/")
        latest = parse_latest(html)[:30]
    except Exception as e:
        print("最新资讯抓取失败:", e)
    print(f"✅ 抓取到 {len(latest)} 条最新资讯")

    print("🔥 开始生成热榜（数据源：微博体育榜）...")
    
    # 先抓取原始数据
    raw_sports = fetch_weibo_sports()
    print(f"📊 抓取到 {len(raw_sports)} 条微博体育榜原始数据")
    
    # 生成热榜（优先 AI，失败则降级为原始数据）
    hot = generate_ai_hot(raw_sports)
    print(f"✅ 共生成 {len(hot)} 条热榜")
    
    if hot and "comment" not in hot[0]:
        # 如果是原始数据（无 comment 字段），补全格式
        hot = [
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "heat": item.get("heat", "500"),
                "comment": "微博体育热榜"
            }
            for item in hot
        ]

    data = {"latest_30": latest, "hot_20": hot}
    Path("data").mkdir(exist_ok=True)
    with open("data/sports.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("🎉 data/sports.json 生成完毕！")
