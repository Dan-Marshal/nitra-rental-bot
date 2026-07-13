import os
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import asyncio
import httpx
from bs4 import BeautifulSoup
from bot.config import HEADERS

async def inspect():
    url = "https://www.nehnutelnosti.sk/nitra/1-izbove-byty/prenajom/?cena_do=600"
    print(f"1. Fetching search page: {url}")
    
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.get(url, headers=HEADERS, follow_redirects=True)
        print(f"Status Code: {r.status_code}, Content Length: {len(r.text)}")
        if r.status_code != 200:
            print("Failed to fetch search page.")
            return
            
        soup = BeautifulSoup(r.text, "html.parser")
        
        # Print a small sample of links to see what they look like
        all_links = [a["href"] for a in soup.find_all("a", href=True)]
        print(f"Total links found on page: {len(all_links)}")
        print("Sample links:", all_links[:10])
        
        # Get first detail link
        detail_link = None
        for a in soup.find_all("a", href=lambda h: h and "/detail/" in h):
            href = a["href"]
            if href.startswith("/"):
                detail_link = f"https://www.nehnutelnosti.sk{href}"
            else:
                detail_link = href
            break
            
        if not detail_link:
            print("No detail link found on search page.")
            return
            
        print(f"2. Found detail link: {detail_link}")
        print("3. Fetching detail page...")
        await asyncio.sleep(1.0)
        
        detail_r = await client.get(detail_link, headers=HEADERS)
        detail_soup = BeautifulSoup(detail_r.text, "html.parser")
        
        # Save HTML for reference
        with open("scratch/detail.html", "w", encoding="utf-8") as f:
            f.write(detail_r.text)
        print("4. Saved detail page HTML to scratch/detail.html")
        
        # Let's search for tags that might contain the description
        # We look for large text blocks (> 300 chars)
        candidates = []
        for tag in detail_soup.find_all(["div", "section", "p"]):
            # Get clean text
            text = tag.get_text().strip()
            if len(text) > 300:
                # Get class
                cls = tag.get("class")
                tag_id = tag.get("id")
                candidates.append((tag.name, cls, tag_id, len(text), text[:80] + "..."))
                
        print("\nFound candidate elements with long text:")
        print("-" * 80)
        for idx, (name, cls, tag_id, text_len, preview) in enumerate(candidates[:15]):
            print(f"[{idx+1}] <{name}> class={cls} id={tag_id} (Length: {text_len})")
            print(f"    Preview: {preview}")
        print("-" * 80)

if __name__ == "__main__":
    asyncio.run(inspect())
