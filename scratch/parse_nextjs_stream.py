import re
import json

def parse_regex():
    with open("scratch/detail.html", "r", encoding="utf-8") as f:
        html_content = f.read()
        
    print("Searching for description patterns using regex...")
    
    # Pattern 1: search for description in Next.js serialized json stream
    matches = re.findall(r'\\"description\\": \\"(.*?)\\"', html_content)
    if not matches:
        # Try unescaped
        matches = re.findall(r'"description":\s*"(.*?)"', html_content)
    if not matches:
        # Try with single escape
        matches = re.findall(r'\\\"description\\\":\s*\\\"(.*?)\\\"', html_content)
        
    print(f"Found {len(matches)} regex matches.")
    
    for idx, match in enumerate(matches):
        print(f"\nMatch [{idx+1}] - Raw Length: {len(match)}")
        print(f"Raw preview: {match[:100]}...")
        # Unescape the string
        try:
            # We wrap it in quotes and parse via json.loads to resolve all escape sequences
            # Double check if we need to escape backslashes for JSON loader
            escaped_match = match.replace('"', '\\"')
            clean_text = json.loads(f'"{escaped_match}"')
            print(f"SUCCESS! Cleaned Length: {len(clean_text)}")
            print(clean_text[:400])
        except Exception as e:
            print(f"JSON Error: {e}")
            # Fallback manual clean
            clean_text = match.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')
            print(f"FALLBACK SUCCESS! Length: {len(clean_text)}")
            print(clean_text[:400])

if __name__ == "__main__":
    parse_regex()
