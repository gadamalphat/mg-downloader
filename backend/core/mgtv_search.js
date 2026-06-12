/**
 * MGTV Search Engine — Puppeteer-based search for Mango TV
 *
 * Called as a subprocess from Python (downloader.py).
 * Usage: node mgtv_search.js <keyword>
 * Output: JSON object with { items, total, error }
 */
const puppeteer = require('puppeteer');
const path = require('path');

const CHROME_PATH = process.env.CHROME_PATH ||
  'C:\\Users\\Administrator\\.cache\\puppeteer\\chrome\\win64-149.0.7827.22\\chrome-win64\\chrome.exe';

const CACHE = { lastResults: null, lastKeyword: '' };

async function searchMGTV(keyword, resultCount = 25) {
  const results = { items: [], total: 0, error: null };

  // Normalize keyword
  keyword = (keyword || '').trim();
  if (!keyword) {
    results.error = 'Search keyword is empty';
    return results;
  }

  // Return cached results if same keyword (within 5 minutes)
  if (CACHE.lastKeyword === keyword && CACHE.lastResults) {
    return CACHE.lastResults;
  }

  let browser;
  try {
    const searchUrl = `https://so.mgtv.com/so?k=${encodeURIComponent(keyword)}`;

    browser = await puppeteer.launch({
      headless: true,
      executablePath: CHROME_PATH,
      args: [
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--disable-blink-features=AutomationControlled',
        '--disable-dev-shm-usage',
        '--disable-gpu',
      ],
    });

    const page = await browser.newPage();
    await page.setUserAgent(
      'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
    );

    // Navigate and wait for search results to load
    await page.goto(searchUrl, { waitUntil: 'networkidle2', timeout: 30000 });
    await new Promise(r => setTimeout(r, 4000));

    // Scroll to trigger lazy loading
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await new Promise(r => setTimeout(r, 1500));

    // Extract all album and episode links
    const links = await page.evaluate(() => {
      const all = [];
      document.querySelectorAll('a[href*="/h/"], a[href*="/b/"]').forEach(a => {
        const href = a.href || '';
        const title = a.getAttribute('title') || a.title || a.textContent?.trim() || '';
        if (title && href && href.match(/mgtv\.com\/(h|b)\/\d+/)) {
          all.push({ href: href.split('?')[0], title: title.slice(0, 200) });
        }
      });
      return all;
    });

    // Deduplicate by normalized URL
    const unique = new Map();
    for (const link of links) {
      if (!unique.has(link.href)) {
        unique.set(link.href, link.title);
      }
    }

    // Build result items
    const allItems = [];
    for (const [url, title] of unique) {
      const vidMatch = url.match(/(?:h|b)\/(\d+)(?:\/(\d+))?/);
      const isAlbum = url.includes('/h/');
      allItems.push({
        id: vidMatch ? (vidMatch[2] || vidMatch[1]) : '',
        title: title,
        url: url,
        source_type: isAlbum ? 'album' : 'video',
        from: 'search',
      });
    }

    // Sort: albums first, then by title relevance
    allItems.sort((a, b) => {
      if (a.source_type !== b.source_type) return a.source_type === 'album' ? -1 : 1;
      return a.title.localeCompare(b.title);
    });

    results.items = allItems.slice(0, resultCount);
    results.total = allItems.length;

    // Cache results
    CACHE.lastKeyword = keyword;
    CACHE.lastResults = results;

  } catch (e) {
    results.error = e.message;
  } finally {
    if (browser) await browser.close();
  }

  return results;
}

// Main — called as subprocess
const keyword = process.argv[2] || '';
searchMGTV(keyword).then(r => {
  process.stdout.write(JSON.stringify(r));
}).catch(e => {
  process.stdout.write(JSON.stringify({ items: [], total: 0, error: e.message }));
});
