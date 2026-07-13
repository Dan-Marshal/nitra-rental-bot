from bs4 import BeautifulSoup
import json

def parse():
    with open("scratch/detail.html", "r", encoding="utf-8") as f:
        html_content = f.read()
        
    soup = BeautifulSoup(html_content, "html.parser")
    
    # Find all application/ld+json script tags
    ld_json_tags = soup.find_all("script", type="application/ld+json")
    print(f"Found {len(ld_json_tags)} JSON-LD script tags.")
    
    for idx, tag in enumerate(ld_json_tags):
        try:
            # Clean and parse JSON
            txt = tag.text.strip()
            # Next.js might wrap it inside comments or escape it
            data = json.loads(txt)
            print(f"\n[{idx+1}] JSON-LD Type: {data.get('@type') or data.get('@graph', [{}])[0].get('@type')}")
            
            # If it's a graph, iterate through nodes
            nodes = data.get("@graph", []) if isinstance(data, dict) and "@graph" in data else [data]
            
            for node in nodes:
                if isinstance(node, dict):
                    # Check for description or similar fields
                    desc = node.get("description")
                    if desc:
                        print("-" * 60)
                        print(f"SUCCESS! Found description (Length: {len(desc)} chars):")
                        print(desc)
                        print("-" * 60)
                        return
        except Exception as e:
            print(f"Error parsing tag {idx+1}: {e}")

if __name__ == "__main__":
    parse()
