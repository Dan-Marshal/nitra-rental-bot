from bs4 import BeautifulSoup

def find_siblings():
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
        
    print(f"Header: {header}")
    
    # Let's inspect the parent and sibling elements
    parent = header.parent
    print(f"\nParent element: <{parent.name}> class={parent.get('class')}")
    
    print("\nParent's immediate children:")
    for idx, child in enumerate(parent.children):
        # Only print tags
        if child.name:
            print(f"Child {idx+1}: <{child.name}> class={child.get('class')}")
            # Print a bit of text
            txt = child.text.strip()
            print(f"    Text preview ({len(txt)} chars): {txt[:150]}...")

if __name__ == "__main__":
    find_siblings()
