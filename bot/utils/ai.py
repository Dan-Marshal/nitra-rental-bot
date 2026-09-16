import asyncio
import httpx
import json
import logging
from bot import config

logger = logging.getLogger(__name__)

async def analyze_listing_with_ai(title: str, description: str) -> dict | None:
    """Uses DeepSeek V3 API to classify, translate, and extract features from a Slovak listing.
    
    Returns a dict with structured data, or None if the request fails.
    """
    api_key = config.DEEPSEEK_API_KEY
    if not api_key:
        logger.warning("DEEPSEEK_API_KEY is not set. Skipping AI analysis.")
        return None
        
    url = "https://api.deepseek.com/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    
    system_prompt = (
        "You are an expert real estate data parser for rental listings in Nitra, Slovakia. "
        "Analyze the provided Slovak title and description.\n\n"
        "Return STRICTLY a JSON object with the following keys:\n"
        "- classification: 'offer' (if renting out a real property), 'demand' (if a person is looking for room/flat to rent), or 'spam' (if it is a test ad, troll/fake ad, joke, advertising a Telegram channel/group/bot/service, crypto scheme, escort, drugs, placeholder text, or nonsensical emojis)\n"
        "- housing_type: 'room' (if renting a single room/bed), 'studio' (if renting a studio, garzonka, or 1-room apartment), 'apartment' (if renting a 2-room, 3-room, or larger whole apartment/house), 'shared' (if searching for a roommate/co-living share), 'commercial' (if renting office, commercial space, warehouse, salon, shop, or any business premises), or 'garage' (if renting a garage or parking space)\n"
        "- gender_requirement: 'female' (if the listing explicitly specifies only for females/girls/women, e.g. 'len pre zenu/dievca', 'studentku', 'spolubyvajucu', 'pre zenu', 'pre zena', 'iba dievcata', 'urcena pre zenu', 'iba zeny'), 'male' (if only for males/guys/men, e.g. 'len pre muza/chlapca', 'studenta', 'spolubyvajuceho', 'pre muza', 'pre muz', 'iba chlapci', 'urcena pre muza', 'iba muzi'), or 'any' (if no specific gender requirement is mentioned)\n"
        "- pets_allowed: boolean, true if pets are allowed or welcome, false if strictly forbidden (e.g. 'bez zvierat')\n"
        "- has_balcony: boolean, true if there is a balcony, loggia, or terrace, false otherwise\n"
        "- title_ru: Clean, natural translated title in Russian (e.g. '1-комнатная квартира на Chrenovej')\n"
        "- title_uk: Clean, natural translated title in Ukrainian (e.g. '1-кімнатна квартира на Chrenovej')\n"
        "- description_ru: Standardized structured parameters in Russian. You MUST follow these EXACT formats and use these standardized tags (omit a line only if no information exists in text, do NOT use bullet points or dots like •):\n"
        "  ⚡ Коммуналка: [Включена в стоимость | Дополнительно (+X €) | Не указано]\n"
        "  🔒 Залог (депозит): [1 месяц (X €) | X € | Без залога | Не указан]\n"
        "  📅 Заселение: [Свободна сразу | с DD.MM.YYYY | По договоренности]\n"
        "  🛋️ Мебель: [Полностью меблирована | Частично | Без мебели | Не указано]\n"
        "  ✨ Удобства: [Comma-separated standardized tags only from this list: Балкон, Лоджия, Терраса, Парковка, Кондиционер, Стиральная машина, Посудомоечная машина, Wi-Fi, Лифт, Подвал/Кладовка (only list what is explicitly mentioned)]\n"
        "  👥 Подходит для: [Comma-separated tags: Студенты, Для одного, Для пары, Для семьи, Некурящие, Без животных (only list what is mentioned)]\n"
        "  💡 Локация: [1 brief concise sentence naming the neighborhood/street and closest landmark/store, max 90 chars]\n"
        "- description_uk: The exact same standardized parameters naturally translated into Ukrainian (using ⚡ Комуналка: [Включена у вартість | Додатково (+X €) | Не вказано], 🔒 Застава: [1 місяць (X €) | X € | Без застави | Не вказано], 📅 Заселення: [Вільна одразу | з DD.MM.YYYY | За домовленістю], 🛋️ Меблі: [Повністю мебльована | Частково | Без меблів | Не вказано], ✨ Зручності: [теги через кому], 👥 Підходить для: [теги через кому], 💡 Локація: [короткий опис], do NOT use bullet points or dots like •)\n"
    )
    
    clean_desc = (description or "").strip()[:2200]
    user_content = f"Title: {title}\nDescription: {clean_desc}"
    
    payload = {
        "model": "deepseek-chat",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2
    }
    
    max_retries = 2
    for attempt in range(1, max_retries + 1):
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, headers=headers, json=payload, timeout=25.0)
                if response.status_code != 200:
                    logger.error(f"DeepSeek API error (attempt {attempt}/{max_retries}): {response.status_code} - {response.text}")
                    if attempt < max_retries:
                        await asyncio.sleep(1.0)
                        continue
                    return None
                    
                res_json = response.json()
                content = res_json["choices"][0]["message"]["content"]
                data = json.loads(content)
                
                # Simple validation of JSON keys
                required_keys = ["classification", "housing_type", "gender_requirement", "title_ru", "description_ru", "title_uk", "description_uk", "pets_allowed", "has_balcony"]
                for key in required_keys:
                    if key not in data:
                        logger.warning(f"AI response missing key '{key}': {data}")
                        
                return data
        except Exception as e:
            logger.error(f"Exception during DeepSeek API call (attempt {attempt}/{max_retries}): {e}")
            if attempt < max_retries:
                await asyncio.sleep(1.0)
            else:
                return None
    return None
