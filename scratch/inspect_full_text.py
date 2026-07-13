from bs4 import BeautifulSoup
import re

def inspect():
    with open("scratch/detail.html", "r", encoding="utf-8") as f:
        html_content = f.read()
        
    soup = BeautifulSoup(html_content, "html.parser")
    
    print("1. Searching for large text content (>500 chars) inside HTML tags...")
    for tag in soup.find_all(True):
        # We only want elements with direct text
        if tag.name not in ["script", "style", "html", "head", "body"]:
            # If the tag contains a long text block and has no children with similar text (meaning it's the leaf node)
            direct_text = "".join(tag.find_all(text=True, recursive=False)).strip()
            if len(direct_text) > 200:
                print(f"\nFound Leaf Tag: <{tag.name}> class={tag.get('class')} id={tag.get('id')}")
                print(f"Text ({len(direct_text)} chars): {direct_text[:200]}...")
                
    print("\n2. Checking if description is stored inside a JSON script tag...")
    for script in soup.find_all("script"):
        txt = script.text
        if "description" in txt.lower() or "popis" in txt.lower():
            if len(txt) > 5000:
                print(f"\nFound big script tag (Length: {len(txt)}) containing keywords!")
                # Let's print a sample of the script
                print(f"Sample: {txt[:300]}...")

if __name__ == "__main__":
    inspect()
