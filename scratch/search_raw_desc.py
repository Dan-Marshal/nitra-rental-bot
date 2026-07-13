with open("scratch/detail.html", "r", encoding="utf-8") as f:
    html_content = f.read()
    
# Find all occurrences of the word "description" (case insensitive)
pos = 0
count = 0
while True:
    pos = html_content.lower().find("description", pos)
    if pos == -1:
        break
    count += 1
    print(f"Occurrence {count} at index {pos}:")
    # Print 100 characters before and 300 characters after
    start = max(0, pos - 80)
    end = min(len(html_content), pos + 300)
    snippet = html_content[start:end]
    print("-" * 60)
    print(repr(snippet))
    print("-" * 60)
    pos += 11 # Length of "description"
