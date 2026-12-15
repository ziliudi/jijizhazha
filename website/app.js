let allNews = [];

const VALID_CATEGORIES = ["中国", "国际"];

fetch("articles.json")
    .then(response => {
        if (!response.ok) throw new Error("新闻数据加载失败");
        return response.json();
    })
    .then(data => {
        allNews = Array.isArray(data) ? data : [];

        // 从体育/热搜页面跳转时，按 URL 中的分类参数首次渲染，
        // 不再先显示首页的国内外混排资讯。
        const requestedCategory = new URLSearchParams(window.location.search)
            .get("category");

        if (VALID_CATEGORIES.includes(requestedCategory)) {
            renderCategory(requestedCategory);
        } else {
            showNews(balanceNews(allNews, 30));
        }
    })
    .catch(error => {
        console.error(error);
        const container = document.getElementById("news");
        if (container) container.innerHTML = "新闻加载失败";
    });

// 首页国内外混排
function balanceNews(list, limit) {
    const china = list.filter(item => item.category === "中国")
        .sort(() => Math.random() - 0.5);
    const international = list.filter(item => item.category === "国际")
        .sort(() => Math.random() - 0.5);

    const result = [];
    let chinaCount = 11;
    let internationalCount = 19;

    while (result.length < limit) {
        const pool = [];
        if (internationalCount > 0 && international.length) pool.push("国际");
        if (chinaCount > 0 && china.length) pool.push("中国");
        if (pool.length === 0) break;

        const type = pool[Math.floor(Math.random() * pool.length)];
        if (type === "国际") {
            result.push(international.shift());
            internationalCount--;
        } else {
            result.push(china.shift());
            chinaCount--;
        }
    }

    return result;
}

// 渲染新闻列表
function showNews(list) {
    const container = document.getElementById("news");
    if (!container) return;

    container.innerHTML = list.map(item => `
        <article>
            <h2>
                <a href="${item.link}" target="_blank" rel="noopener noreferrer">
                    ${item.title}
                </a>
            </h2>
            <div class="info">
                ${item.category} | ${item.source} | ${item.time}
            </div>
            ${item.image ? `<img src="${item.image}" loading="lazy" alt="">` : ""}
            <p>${item.summary || ""}</p>
        </article>
    `).join("");
}

function renderCategory(category) {
    const result = allNews
        .filter(item => item.category === category)
        .sort(() => Math.random() - 0.5)
        .slice(0, 20);

    showNews(result);
}

// 分类导航
function filterNews(category) {
    if (category === "全部") {
        // 清除分类参数，恢复首页国内外混排
        const url = new URL(window.location.href);
        url.searchParams.delete("category");
        history.replaceState({}, "", url);
        showNews(balanceNews(allNews, 30));
        return;
    }

    if (!VALID_CATEGORIES.includes(category)) return;

    // 保持地址栏与当前显示分类一致
    const url = new URL(window.location.href);
    url.searchParams.set("category", category);
    history.replaceState({}, "", url);
    renderCategory(category);
}
