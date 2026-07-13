import asyncio
import os
import sys

# Ensure project root is in python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Set test environment key
os.environ["DEEPSEEK_API_KEY"] = "sk-119fe246ded24318b609a0ce7a88cbb3"

from bot.utils.ai import analyze_listing_with_ai

async def test():
    test_title = "Prenájom: Útulná 1-izbová garzónka na Chrenovej"
    test_description = (
        "Dám do prenájmu peknú, čiastočne zrekonštruovanú garzónku v Nitre na Chrenovej. "
        "Rozloha je 28m2, nachádza sa na 3. poschodí s balkónom. Byt je kompletne zariadený "
        "vrátane spotrebičov (práčka, chladnička, sporák). Cena je 400€ mesačne vrátane energií. "
        "Hľadáme seriózneho nájomcu, nefajčiara. Domáce zvieratá (pes/mačka) nie sú povolené (bez zvierat)."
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
