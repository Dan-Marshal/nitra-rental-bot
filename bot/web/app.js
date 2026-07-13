// Initialize Telegram Web App SDK
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

// DOM Elements
const priceMinNum = document.getElementById("price-min-num");
const priceMaxNum = document.getElementById("price-max-num");
const priceMinSlider = document.getElementById("price-min-slider");
const priceMaxSlider = document.getElementById("price-max-slider");
const housingCards = document.querySelectorAll(".housing-card");
const minusTagsContainer = document.getElementById("minus-tags");
const minusInput = document.getElementById("minus-input");
const btnSave = document.getElementById("btn-save");

// State
let selectedHousing = new Set();
let minusWords = [];
let userLanguage = "ru";

// Localized strings
const LOCALES = {
    ru: {
        title: "Настройка фильтров",
        subtitle: "Настройте параметры поиска, чтобы получать мгновенные пуши",
        price: "💸 Бюджет (€ / месяц)",
        min: "От",
        max: "До",
        housing: "🏢 Тип жилья",
        regions: "📍 Районы Нитры",
        gender: "👤 Пол (фильтр объявлений)",
        gender_any: "Любой",
        gender_female: "Женский",
        gender_male: "Мужской",
        minus: "🚫 Исключить слова (черный список)",
        minus_hint: "Объявления с этими словами не будут приходить (например: pes, macka, student)",
        minus_placeholder: "Добавить слово...",
        save: "Сохранить фильтры",
        saving: "Сохранение...",
        saved: "Сохранено!"
    },
    sk: {
        title: "Nastavenie filtrov",
        subtitle: "Nastavte parametre vyhľadávania pre okamžité upozornenia",
        price: "💸 Rozpočet (€ / mesiac)",
        min: "Od",
        max: "Do",
        housing: "🏢 Typ bývania",
        regions: "📍 Oblasti Nitry",
        gender: "👤 Pohlavie (filter inzerátov)",
        gender_any: "Akékoľvek",
        gender_female: "Ženy",
        gender_male: "Muži",
        minus: "🚫 Vylúčiť slová (čierna listina)",
        minus_hint: "Inzeráty s týmito slovami nebudú odoslané (napr. pes, macka, student)",
        minus_placeholder: "Pridať slovo...",
        save: "Uložiť filtre",
        saving: "Ukladanie...",
        saved: "Uložené!"
    },
    uk: {
        title: "Налаштування фільтрів",
        subtitle: "Налаштуйте параметри пошуку, щоб отримувати миттєві пуші",
        price: "💸 Бюджет (€ / місяць)",
        min: "Від",
        max: "До",
        housing: "🏢 Тип житла",
        regions: "📍 Райони Нітри",
        gender: "👤 Стать (фільтр оголошень)",
        gender_any: "Будь-яка",
        gender_female: "Жіноча",
        gender_male: "Чоловіча",
        minus: "🚫 Виключити слова (чорний список)",
        minus_hint: "Оголошення з цими словами не будуть приходити (наприклад: pes, macka, student)",
        minus_placeholder: "Додати слово...",
        save: "Зберегти фільтри",
        saving: "Збереження...",
        saved: "Збережено!"
    }
};

// ── Translation Logic ───────────────────────────────────────────────

function applyTranslations(lang) {
    userLanguage = lang || "ru";
    const loc = LOCALES[userLanguage] || LOCALES["ru"];

    document.getElementById("txt-title").innerText = loc.title;
    document.getElementById("txt-subtitle").innerText = loc.subtitle;
    document.getElementById("txt-section-price").innerText = loc.price;
    document.getElementById("txt-label-min").innerText = loc.min;
    document.getElementById("txt-label-max").innerText = loc.max;
    document.getElementById("txt-section-housing").innerText = loc.housing;
    document.getElementById("txt-section-regions").innerText = loc.regions;
    document.getElementById("txt-section-gender").innerText = loc.gender;
    document.getElementById("txt-gender-any").innerText = loc.gender_any;
    document.getElementById("txt-gender-female").innerText = loc.gender_female;
    document.getElementById("txt-gender-male").innerText = loc.gender_male;
    document.getElementById("txt-section-minus").innerText = loc.minus;
    document.getElementById("txt-minus-hint").innerText = loc.minus_hint;
    document.getElementById("minus-input").placeholder = loc.minus_placeholder;
    document.getElementById("btn-save").innerText = loc.save;

    // Translate housing cards
    const housingTranslations = {
        ru: { room: "Комната", studio: "Гарсонка", apartment: "Квартира", shared: "Сожительство" },
        sk: { room: "Izba", studio: "Garsónka", apartment: "Byt", shared: "Spolubývanie" },
        uk: { room: "Кімната", studio: "Гарсонка", apartment: "Квартира", shared: "Співмешкання" }
    };
    const htLoc = housingTranslations[userLanguage] || housingTranslations["ru"];
    document.querySelector("#card-room .card-title").innerText = htLoc.room;
    document.querySelector("#card-studio .card-title").innerText = htLoc.studio;
    document.querySelector("#card-apartment .card-title").innerText = htLoc.apartment;
    document.querySelector("#card-shared .card-title").innerText = htLoc.shared;
}

// ── Range Sliders logic ──────────────────────────────────────────────

function syncSlidersFromInputs() {
    let minVal = parseInt(priceMinNum.value) || 0;
    let maxVal = parseInt(priceMaxNum.value) || 0;

    if (minVal > maxVal) {
        minVal = maxVal;
        priceMinNum.value = minVal;
    }

    priceMinSlider.value = minVal;
    priceMaxSlider.value = maxVal;
}

function syncInputsFromSliders() {
    let minVal = parseInt(priceMinSlider.value);
    let maxVal = parseInt(priceMaxSlider.value);

    // Prevent sliders from crossing
    if (minVal > maxVal) {
        if (this === priceMinSlider) {
            priceMinSlider.value = maxVal;
            minVal = maxVal;
        } else {
            priceMaxSlider.value = minVal;
            maxVal = minVal;
        }
    }

    priceMinNum.value = minVal;
    priceMaxNum.value = maxVal;
}

priceMinNum.addEventListener("change", syncSlidersFromInputs);
priceMaxNum.addEventListener("change", syncSlidersFromInputs);
priceMinSlider.addEventListener("input", syncInputsFromSliders);
priceMaxSlider.addEventListener("input", syncInputsFromSliders);

// ── Housing Cards Multi-select ────────────────────────────────────────

housingCards.forEach(card => {
    card.addEventListener("click", () => {
        const val = card.getAttribute("data-value");
        if (selectedHousing.has(val)) {
            selectedHousing.delete(val);
            card.classList.remove("active");
        } else {
            selectedHousing.add(val);
            card.classList.add("active");
        }
    });
});

// ── Tags logic (Minus words) ─────────────────────────────────────────

function renderTags() {
    minusTagsContainer.innerHTML = "";
    minusWords.forEach((word, index) => {
        const tag = document.createElement("div");
        tag.className = "tag-item";
        tag.innerHTML = `
            <span>${word}</span>
            <span class="tag-remove" onclick="removeTag(${index})">✕</span>
        `;
        minusTagsContainer.appendChild(tag);
    });
}

function addTag(word) {
    const cleanWord = word.trim().toLowerCase();
    if (cleanWord && !minusWords.includes(cleanWord)) {
        minusWords.push(cleanWord);
        renderTags();
    }
}

function removeTag(index) {
    minusWords.splice(index, 1);
    renderTags();
}

minusInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === ",") {
        e.preventDefault();
        addTag(minusInput.value);
        minusInput.value = "";
    }
});

minusInput.addEventListener("blur", () => {
    addTag(minusInput.value);
    minusInput.value = "";
});

// ── API Integration ──────────────────────────────────────────────────

const API_BASE = window.location.origin;

async function loadData() {
    const initData = tg.initData || "";
    // If not in telegram, use mock data or empty query
    const url = `${API_BASE}/api/filters?init_data=${encodeURIComponent(initData)}`;
    
    try {
        const res = await fetch(url);
        if (!res.ok) throw new Error("Failed to load");
        
        const data = await res.json();
        
        // 1. Apply Language
        applyTranslations(data.language);
        
        // 2. Set Price Values
        priceMinNum.value = data.price_min || 0;
        priceMaxNum.value = data.price_max || 600;
        syncSlidersFromInputs();
        
        // 3. Set Housing Types
        if (data.housing_type) {
            // Check if string is comma-separated or single value
            const types = data.housing_type.split(",");
            types.forEach(t => {
                const cleanT = t.trim();
                if (cleanT) {
                    selectedHousing.add(cleanT);
                    const card = document.getElementById(`card-${cleanT}`);
                    if (card) card.classList.add("active");
                }
            });
        }
        
        // 4. Set Region Checkboxes
        // Note: For now, regions are not in DB user_filters directly (stored in minus_words/title parse)
        // We can pre-check all of them or load them if we extend the DB schema.
        
        // 5. Set Gender Filter
        const genderVal = data.gender_filter || "any";
        const radio = document.querySelector(`input[name="gender"][value="${genderVal}"]`);
        if (radio) radio.checked = true;
        
        // 6. Set Minus Words
        if (data.minus_words) {
            minusWords = Array.isArray(data.minus_words) ? data.minus_words : data.minus_words.split(",").map(w => w.trim()).filter(Boolean);
            renderTags();
        }
        
    } catch (err) {
        console.error("Error loading data from API:", err);
        // Fallback to default user language
        applyTranslations(tg.initDataUnsafe?.user?.language_code);
    }
}

async function saveData() {
    const loc = LOCALES[userLanguage] || LOCALES["ru"];
    btnSave.disabled = true;
    btnSave.innerText = loc.saving;

    const payload = {
        init_data: tg.initData || "",
        price_min: parseInt(priceMinNum.value) || 0,
        price_max: parseInt(priceMaxNum.value) || 600,
        // Join active housing types as a comma-separated string (e.g. "room,studio") or null if all selected/none
        housing_type: selectedHousing.size === 0 ? null : Array.from(selectedHousing).join(","),
        gender_filter: document.querySelector('input[name="gender"]:checked').value,
        minus_words: minusWords // Array of tags
    };

    try {
        const res = await fetch(`${API_BASE}/api/filters`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        if (!res.ok) throw new Error("Save failed");
        
        btnSave.innerText = loc.saved;
        btnSave.style.backgroundColor = "var(--accent-green)";
        
        // Let Telegram know we are done and close after a short delay
        setTimeout(() => {
            tg.close();
        }, 800);
        
    } catch (err) {
        console.error("Save error:", err);
        btnSave.disabled = false;
        btnSave.innerText = loc.save;
        alert("Ошибка при сохранении фильтров. Попробуйте еще раз.");
    }
}

btnSave.addEventListener("click", saveData);

// Start
loadData();
