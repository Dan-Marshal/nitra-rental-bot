import asyncio
import os
import sys

# Ensure project root is in python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Set test environment key
os.environ["DEEPSEEK_API_KEY"] = "sk-119fe246ded24318b609a0ce7a88cbb3"

from bot.utils.ai import analyze_listing_with_ai

async def test():
    test_title = "Spolubývanie v 3-izbovom byte na Chrenovej"
    test_description = (
        "Ahojte, hľadáme spolubývajúcu do samostatnej nepriechodnej izby v 3-izbovom byte v Nitre na Chrenovej. "
        "Byt je plne zariadený, na byte bývajú ďalšie 2 dievčatá (študentky). Cena za izbu je 220€ mesačne vrátane energií a internetu. "
        "Len pre dievča. Domáce zvieratá nie sú povolené."
    )
    
    print("Отправка тестового запроса в DeepSeek...")
    result = await analyze_listing_with_ai(test_title, test_description)
    
    if result:
        print("\nУСПЕХ! Ответ от ИИ:")
        print("-" * 50)
        import pprint
        pprint.pprint(result)
        print("-" * 50)
    else:
        print("\nОШИБКА: Запрос к API не удался. Проверьте логи.")

if __name__ == "__main__":
    asyncio.run(test())
