from bs4 import BeautifulSoup

def print_html():
    with open("scratch/detail.html", "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f.read(), "html.parser")
        
    # Find h3 header with "Popis nehnuteľnosti"
    header = None
    for h3 in soup.find_all("h3"):
        if "popis nehnuteľnosti" in h3.text.strip().lower():
            header = h3
            break
            
    if not header:
        print("Header not found.")
        return
        
    # Print the parent's parent (grandparent) HTML
    grandparent = header.parent.parent
    print(f"Grandparent tag: <{grandparent.name}> class={grandparent.get('class')}")
    
    print("\nGrandparent's direct children:")
    for idx, child in enumerate(grandparent.children):
        if child.name:
            print(f"Child {idx+1}: <{child.name}> class={child.get('class')}")
            # Print text
            txt = child.text.strip()
            print(f"    Text preview ({len(txt)} chars): {txt[:100]}...")

if __name__ == "__main__":
    print_html()
