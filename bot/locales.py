# locales.py — Localization strings for Russian, Ukrainian, and Slovak.

LOCALES = {
    "ru": {
        "welcome": (
            "🏠 <b>Добро пожаловать в NitraRentalBot!</b>\n\n"
            "Этот бот присылает тебе новые объявления об аренде в Нитре мгновенно, как только они появляются на рынке.\n\n"
            "📋 <b>Используй меню внизу или команды:</b>\n"
            "• /filters — Настроить фильтры\n"
            "• /subscribe — Активировать/продлить подписку\n"
            "• /status — Проверить статус подписки\n"
            "• /language — Изменить язык / Zmeniť jazyk\n\n"
            "📢 Бесплатный канал с задержкой 30-60 минут: @NitraPrenajom"
        ),
        "status_active": (
            "✅ <b>Твоя подписка АКТИВНА!</b>\n\n"
            "📅 Действует до: <b>{date}</b> UTC\n"
            "Новые объявления приходят мгновенно."
        ),
        "status_inactive": (
            "❌ <b>У тебя нет активной подписки.</b>\n\n"
            "Для мгновенных уведомлений активируй подписку с помощью меню или команды /subscribe."
        ),
        "subscribe_active": (
            "ℹ️ <b>У тебя уже есть активная подписка!</b>\n"
            "Статус и срок действия можно проверить по кнопке «Статус». "
            "Если хочешь продлить её еще на 30 дней, ты можешь оплатить счет ниже."
        ),
        "invoice_title": "Подписка на 30 дней",
        "invoice_desc": "Мгновенные уведомления о новых объявлениях в Нитре",
        "pay_success": (
            "🎉 <b>Спасибо! Подписка успешно активирована.</b>\n\n"
            "✅ Доступ получен на 30 дней.\n"
            "⚡ Отныне мы будем мгновенно отправлять тебе все новые объявления из Нитры, "
            "подходящие под твои фильтры."
        ),
        "filters_menu": (
            "🛠️ <b>Настройка твоих фильтров:</b>\n\n"
            "💰 <b>Диапазон цен:</b> {price_min} - {price_max} €\n"
            "🏠 <b>Тип жилья:</b> {housing_type}\n"
            "👥 <b>Подходит для пола:</b> {gender_filter}\n"
            "🚫 <b>Минус-слова:</b> <i>{minus_words}</i>\n\n"
            "Нажми на кнопки ниже, чтобы изменить настройки."
        ),
        "btn_price": "💰 Настроить цену",
        "btn_housing": "🏠 Тип жилья",
        "btn_gender": "👥 Пол",
        "btn_minus": "🚫 Минус-слова",
        "btn_language": "🌐 Выбор языка",
        "btn_close": "✅ Готово / Закрыть",
        "price_prompt": (
            "✍️ <b>Введи ценовой лимит.</b>\n\n"
            "Можно ввести либо одно число (максимальную цену, например, <code>350</code>), "
            "либо диапазон через дефис (например, <code>150-400</code>).\n"
            "Вводи только числовое значение в EUR."
        ),
        "price_invalid": "❌ <b>Неверный формат.</b> Попробуй еще раз. Примеры: <code>300</code> или <code>150-400</code>.",
        "price_updated": "✅ Ценовой фильтр успешно обновлен.",
        "housing_prompt": "🏠 <b>Выбери интересующий тип жилья:</b>",
        "housing_room": "Комната",
        "housing_studio": "Garsónka (однокомнатная)",
        "housing_apartment": "Квартира",
        "housing_shared": "Совместная аренда",
        "housing_all": "Показать всё (без ограничений)",
        "gender_prompt": (
            "👥 <b>Фильтровать объявления по полу:</b>\n\n"
            "Если ты парень, выбери первый вариант, чтобы скрыть предложения только для девушек."
        ),
        "gender_male": "Парень (скрыть 'только для девушек')",
        "gender_female": "Девушка",
        "gender_any": "Показывать все объявления",
        "minus_prompt": (
            "🚫 <b>Введи минус-слова.</b>\n\n"
            "Если объявление содержит любое из этих слов, бот его пропустит.\n"
            "Вводи слова через запятую (например: <code>kancelar, office, spolubyvajuci</code>).\n"
            "Чтобы очистить фильтр, введи <code>нет</code>."
        ),
        "minus_updated": "✅ Минус-слова успешно обновлены.",
        "lang_prompt": "🌐 <b>Vyberte si jazyk / Выберите язык / Оберіть мову:</b>",
        "lang_changed": "✅ Язык бота изменен на русский.",
        "alert_new": "⚡ <b>Новое объявление по твоим фильтрам!</b>",
        "field_price": "Цена",
        "field_location": "Локация",
        "field_region": "Район",
        "field_type": "Тип жилья",
        "field_gender": "Подходит для",
        "field_source": "Источник",
        "field_desc": "Описание",
        "field_link": "Открыть объявление",
        "gender_female_label": "Только девушки 🚺",
        "gender_male_label": "Только парни 🚹",
        "gender_any_label": "Для всех 🚻",
        
        # Reply Keyboard buttons
        "menu_filters": "🛠️ Фильтры",
        "menu_subscribe": "⭐ Подписка",
        "menu_status": "📅 Статус",
        "menu_lang": "🌐 Язык / Language",
        "menu_last_listings": "🔍 Последние 10 объявлений"
    },
    "uk": {
        "welcome": (
            "🏠 <b>Ласкаво просимо до NitraRentalBot!</b>\n\n"
            "Цей бот надсилає тобі нові оголошення про оренду в Нітрі миттєво, щойно вони з'являються на ринку.\n\n"
            "📋 <b>Використовуй меню внизу або команди:</b>\n"
            "• /filters — Налаштувати фільтри\n"
            "• /subscribe — Активувати/продовжити підписку\n"
            "• /status — Перевірити статус підписки\n"
            "• /language — Змінити мову / Zmeniť jazyk\n\n"
            "📢 Безкоштовний канал із затримкою 30-60 хвилин: @NitraPrenajom"
        ),
        "status_active": (
            "✅ <b>Твоя підписка АКТИВНА!</b>\n\n"
            "📅 Діє до: <b>{date}</b> UTC\n"
            "Нові оголошення надходять миттєво."
        ),
        "status_inactive": (
            "❌ <b>У тебе немає активної підписки.</b>\n\n"
            "Для миттєвих сповіщень активуй підписку за допомогою меню або команди /subscribe."
        ),
        "subscribe_active": (
            "ℹ️ <b>У тебе вже є активна підписка!</b>\n"
            "Статус та термін дії можна перевірити кнопкою «Статус». "
            "Якщо хочеш продовжити її ще на 30 днів, ти можеш оплатити рахунок нижче."
        ),
        "invoice_title": "Підписка на 30 днів",
        "invoice_desc": "Миттєві сповіщення про нові оголошення в Нітрі",
        "pay_success": (
            "🎉 <b>Дякуємо! Підписку успішно активовано.</b>\n\n"
            "✅ Доступ отримано на 30 днів.\n"
            "⚡ Відтепер ми будемо миттєво надсилати тобі всі нові оголошення з Нітри, "
            "що відповідають твоїм фільтрам."
        ),
        "filters_menu": (
            "🛠️ <b>Налаштування твоїх фільтрів:</b>\n\n"
            "💰 <b>Діапазон цін:</b> {price_min} - {price_max} €\n"
            "🏠 <b>Тип житла:</b> {housing_type}\n"
            "👥 <b>Підходить для статі:</b> {gender_filter}\n"
            "🚫 <b>Мінус-слова:</b> <i>{minus_words}</i>\n\n"
            "Натисни на кнопки нижче, щоб змінити налаштування."
        ),
        "btn_price": "💰 Налаштувати ціну",
        "btn_housing": "🏠 Typ bývania",
        "btn_gender": "👥 Стать",
        "btn_minus": "🚫 Мінус-слова",
        "btn_language": "🌐 Вибір мови",
        "btn_close": "✅ Готово / Закрити",
        "price_prompt": (
            "✍️ <b>Введи ціновий ліміт.</b>\n\n"
            "Можна ввести або одне число (максимальну ціну, наприклад, <code>350</code>), "
            "або діапазон через дефіс (наприклад, <code>150-400</code>).\n"
            "Вводь лише числове значення в EUR."
        ),
        "price_invalid": "❌ <b>Невірний формат.</b> Спробуй ще раз. Приклади: <code>300</code> або <code>150-400</code>.",
        "price_updated": "✅ Ціновий фільтр успішно оновлено.",
        "housing_prompt": "🏠 <b>Обери тип житла, який тебе цікавить:</b>",
        "housing_room": "Кімната",
        "housing_studio": "Гарсонка",
        "housing_apartment": "Квартира",
        "housing_shared": "Спільна оренда",
        "housing_all": "Показати все (без обмежень)",
        "gender_prompt": (
            "👥 <b>Фільтрувати оголошення за статтю:</b>\n\n"
            "Якщо ти хлопець, обери перший варіант, щоб приховати пропозиції тільки для дівчат."
        ),
        "gender_male": "Хлопець (приховати 'тільки для дівчат')",
        "gender_female": "Дівчина",
        "gender_any": "Показувати всі оголошення",
        "minus_prompt": (
            "🚫 <b>Введи мінус-слова.</b>\n\n"
            "Якщо оголошення містить будь-яке з цих слів, бот його пропустить.\n"
            "Вводь слова через кому (наприклад: <code>kancelar, office, spolubyvajuci</code>).\n"
            "Щоб очистити фільтр, введи <code>ні</code>."
        ),
        "minus_updated": "✅ Мінус-слова успішно оновлено.",
        "lang_prompt": "🌐 <b>Vyberte si jazyk / Выберите язык / Оберіть мову:</b>",
        "lang_changed": "✅ Мову бота змінено на українську.",
        "alert_new": "⚡ <b>Нове оголошення за твоїми фільтрами!</b>",
        "field_price": "Ціна",
        "field_location": "Локація",
        "field_region": "Район",
        "field_type": "Тип житла",
        "field_gender": "Підходить для",
        "field_source": "Джерело",
        "field_desc": "Опис",
        "field_link": "Відкрити оголошення",
        "gender_female_label": "Тільки дівчата 🚺",
        "gender_male_label": "Тільки хлопці 🚹",
        "gender_any_label": "Для всіх 🚻",
        
        # Reply Keyboard buttons
        "menu_filters": "🛠️ Фільтри",
        "menu_subscribe": "⭐ Підписка",
        "menu_status": "📅 Статус",
        "menu_lang": "🌐 Мова / Language",
        "menu_last_listings": "🔍 Останні 10 оголошень"
    },
    "sk": {
        "welcome": (
            "🏠 <b>Vitaj v NitraRentalBot!</b>\n\n"
            "Tento bot ti posiela nové inzeráty na prenájom v Nitre okamžite, ako sa objavia na trhu.\n\n"
            "📋 <b>Použi menu nižšie alebo príkazy:</b>\n"
            "• /filters — Nastaviť filtre\n"
            "• /subscribe — Aktivovať predplatné\n"
            "• /status — Skontrolovať stav predplatného\n"
            "• /language — Zmeniť jazyk / Изменить язык\n\n"
            "📢 Bezplatný kanál s oneskorením 30-60 minút: @NitraPrenajom"
        ),
        "status_active": (
            "✅ <b>Tvoje predplatné je AKTÍVNE!</b>\n\n"
            "📅 Platnosť do: <b>{date}</b> UTC\n"
            "Nové inzeráty ti chodia okamžite."
        ),
        "status_inactive": (
            "❌ <b>Nemáš aktívne predplatné.</b>\n\n"
            "Pre okamžité upozornenia si aktivuj predplatné pomocou menu alebo príkazu /subscribe."
        ),
        "subscribe_active": (
            "ℹ️ <b>Už máš aktívne predplatné!</b>\n"
            "Stav a platnosť si môžeš overiť stlačením tlačidla „Stav“. "
            "Ak ho chceš predĺžiť o ďalších 30 dní, môžeš zaplatiť faktúru nižšie."
        ),
        "invoice_title": "Predplatné na 30 dní",
        "invoice_desc": "Okamžité upozornenia na nové inzeráty v Nitre",
        "pay_success": (
            "🎉 <b>Ďakujeme! Predplatné bolo úspešne aktivované.</b>\n\n"
            "✅ Získal si prístup na 30 dní.\n"
            "⚡ Odteraz ti budeme okamžite posielať všetky inzeráty z Nitry, "
            "ktoré vyhovujú tvojim filtrom."
        ),
        "filters_menu": (
            "🛠️ <b>Nastavenie tvojich filtrov:</b>\n\n"
            "💰 <b>Cenové rozpätie:</b> {price_min} - {price_max} €\n"
            "🏠 <b>Typ bývania:</b> {housing_type}\n"
            "👥 <b>Vhodné pre pohlavie:</b> {gender_filter}\n"
            "🚫 <b>Zakázané slová (mínus-slová):</b> <i>{minus_words}</i>\n\n"
            "Klikni na tlačidlá nižšie pre úpravu filtrov."
        ),
        "btn_price": "💰 Nastaviť cenu",
        "btn_housing": "🏠 Typ bývania",
        "btn_gender": "👥 Pohlavie",
        "btn_minus": "🚫 Mínus-slová",
        "btn_language": "🌐 Zmeniť jazyk",
        "btn_close": "✅ Hotovo / Zavrieť",
        "price_prompt": (
            "✍️ <b>Zadaj cenový limit.</b>\n\n"
            "Môžeš zadať buď jedno číslo (maximálnu cenu, napr. <code>350</code>), "
            "alebo cenové rozpätie oddelené pomlčkou (napr. <code>150-400</code>).\n"
            "Zadaj iba hodnotu v EUR."
        ),
        "price_invalid": "❌ <b>Neplatný formát.</b> Skús to znova. Príklady: <code>300</code> alebo <code>150-400</code>.",
        "price_updated": "✅ Cenový filter bol úspešne aktualizovaný.",
        "housing_prompt": "🏠 <b>Vyber si typ bývania, ktorý ťa zaujíma:</b>",
        "housing_room": "Izba",
        "housing_studio": "Garsónka",
        "housing_apartment": "Byt",
        "housing_shared": "Spolubývanie",
        "housing_all": "Zobraziť všetko (bez obmedzení)",
        "gender_prompt": (
            "👥 <b>Filtrovať ponuky podľa pohlavia:</b>\n\n"
            "Ak si muž, výberom prvej možnosti skryješ ponuky určené len pre ženy."
        ),
        "gender_male": "Muž (skryť 'len ženy')",
        "gender_female": "Žena",
        "gender_any": "Zobraziť všetky inzeráty",
        "minus_prompt": (
            "🚫 <b>Zadaj zakázané slová (mínus-slová).</b>\n\n"
            "Ak inzerát obsahuje niektoré z týchto slov, bot ti ho nepošle.\n"
            "Slová zadávaj oddelené čiarkou (napr. <code>kancelar, office, spolubyvajuci</code>).\n"
            "Ak chceš filtre vymazať, zadaj <code>ziadne</code>."
        ),
        "minus_updated": "✅ Mínus-slová boli úspešne aktualizované.",
        "lang_prompt": "🌐 <b>Vyberte si jazyk / Vyberte jazyk / Оберіть мову:</b>",
        "lang_changed": "✅ Jazyk bota bol zmenený na slovenčinu.",
        "alert_new": "⚡ <b>Nový inzerát vyhovujúci tvojim filtrom!</b>",
        "field_price": "Cena",
        "field_location": "Lokalita",
        "field_region": "Mestská časť",
        "field_type": "Typ bývania",
        "field_gender": "Vhodné pre",
        "field_source": "Zdroj",
        "field_desc": "Popis",
        "field_link": "Otvoriť inzerát",
        "gender_female_label": "Len dievčatá 🚺",
        "gender_male_label": "Len chlapci 🚹",
        "gender_any_label": "Pre všetkých 🚻",
        
        # Reply Keyboard buttons
        "menu_filters": "🛠️ Filtre",
        "menu_subscribe": "⭐ Predplatné",
        "menu_status": "📅 Stav",
        "menu_lang": "🌐 Jazyk / Language",
        "menu_last_listings": "🔍 Posledných 10 inzerátov"
    }
}
