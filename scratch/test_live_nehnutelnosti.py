import asyncio
import os
import sys

# Ensure project root is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.parsers.nehnutelnosti import fetch_nehnutelnosti
from bot.db import queries

# Mock listing_exists to always return False during local testing
# so we force it to fetch detailed pages
async def mock_listing_exists(db_path, url):
    return False

queries.listing_exists = mock_listing_exists

async def main():
    print("Запуск парсера Nehnutelnosti для сбора детального описания...")
    try:
        # Pass dummy db path since it's mocked anyway
        listings = await fetch_nehnutelnosti("dummy_path")
        print(f"\nУСПЕХ! Собрано объявлений: {len(listings)}")
        
        # Look for the first listing with a non-empty description
        sample = None
        for l in listings:
            if l.get("description"):
                sample = l
                break
                
        if sample:
            print("\nПример извлеченного объявления:")
            print("-" * 60)
            print(f"Заголовок: {sample['title']}")
            print(f"Ссылка: {sample['url']}")
            print(f"Цена: {sample['price']} €")
            print(f"Длина описания: {len(sample['description'])} символов")
            print("\nТекст описания (первые 400 символов):")
            print(sample['description'][:400])
            print("-" * 60)
        else:
            print("\nПредупреждение: Ни одно объявление не содержит описания.")
            
    except Exception as e:
        print(f"Ошибка во время теста: {e}")

if __name__ == "__main__":
    asyncio.run(main())
