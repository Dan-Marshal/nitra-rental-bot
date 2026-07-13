from bs4 import BeautifulSoup

def find():
    with open("scratch/detail.html", "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f.read(), "html.parser")
        
    print("Searching for description sections...")
    
    # 1. Search for headers containing "Popis"
    for header in soup.find_all(["h1", "h2", "h3", "h4", "h5", "span"]):
        txt = header.text.strip().lower()
        if "popis" in txt:
            print(f"Found Popis Header: <{header.name}> text='{header.text}' class={header.get('class')}")
            
    # 2. Search for divs containing specific Slovak words
    keywords = ["rekonštrukc", "zariaden", "prenaj", "energie", "kompletne"]
    found_elements = []
    
    # Look under main-detail-content
    main_content = soup.find(id="main-detail-content")
    if main_content:
        print("\nSearching under #main-detail-content:")
        for tag in main_content.find_all(["div", "p", "section"]):
            # Get only direct text nodes or join text
            text = tag.text.strip()
            # If it contains keywords, has length > 200, and is not a huge container
            if any(k in text.lower() for k in keywords) and 200 < len(text) < 1500:
                cls = tag.get("class")
                tag_id = tag.get("id")
                # Avoid duplicates
                if (tag.name, cls, tag_id) not in found_elements:
                    found_elements.append((tag.name, cls, tag_id, text[:150] + "..."))
                    
        for idx, (name, cls, tag_id, preview) in enumerate(found_elements):
            print(f"[{idx+1}] <{name}> class={cls} id={tag_id}")
            print(f"    Text: {preview}\n")
            
if __name__ == "__main__":
    find()
