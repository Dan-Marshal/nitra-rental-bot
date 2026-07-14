// Initialize Telegram Web App SDK
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

// DOM Elements
const priceMinSlider = document.getElementById("price-min-slider");
const priceMaxSlider = document.getElementById("price-max-slider");
const valMinDisplay = document.getElementById("val-min");
const valMaxDisplay = document.getElementById("val-max");

const housingCards = document.querySelectorAll(".housing-card");
const pillButtons = document.querySelectorAll(".pill-button");
const btnTogglePets = document.getElementById("btn-toggle-pets");
const quickTagBtns = document.querySelectorAll(".quick-tag-btn");

const minusTagsContainer = document.getElementById("minus-tags");
const minusInput = document.getElementById("minus-input");
const btnSave = document.getElementById("btn-save");

// Extract msg_id from URL params
const urlParams = new URLSearchParams(window.location.search);
const msgId = urlParams.get("msg_id");

// State
let selectedHousing = new Set();
let selectedRegions = new Set(["Staré Mesto", "Chrenová", "Zobor", "Klokočina", "Čermáň", "Dražovce"]);
let petsOnly = false;
let minusWords = [];
let userLanguage = "ru";

// Localized strings
const LOCALES = {
    ru: {
        title: "Настройка поиска",
        subtitle: "Персонализируйте выдачу мгновенных уведомлений",
        price: "💸 Бюджет (€ / месяц)",
        min: "Минимальная цена",
        max: "Максимальная цена",
        housing: "🏢 Тип жилья",
        regions: "📍 Районы Нитры",
        gender: "👤 Требования к полу",
        gender_any: "Любой",
        gender_female: "Женский",
        gender_male: "Мужской",
        minus: "🚫 Черный список слов",
        minus_hint: "Скрывать объявления, содержащие эти слова:",
        minus_placeholder: "Добавить слово...",
        pets_title: "Искать только Pet-friendly",
        pets_desc: "Скрывать объявления, где строго запрещены кошки/собаки",
        save: "Сохранить настройки",
        saving: "Сохранение...",
        saved: "Сохранено!"
    },
    sk: {
        title: "Nastavenie filtrov",
        subtitle: "Prispôsobte si okamžité upozornenia na bývanie",
        price: "💸 Rozpočet (€ / mesiac)",
        min: "Minimálna cena",
        max: "Maximálna cena",
        housing: "🏢 Typ bývania",
        regions: "📍 Oblasti Nitry",
        gender: "👤 Požiadavka na pohlavie",
        gender_any: "Akékoľvek",
        gender_female: "Ženy",
        gender_male: "Muži",
        minus: "🚫 Vylúčené slová",
        minus_hint: "Skryť inzeráty obsahujúce tieto slová:",
        minus_placeholder: "Pridať slovo...",
        pets_title: "Iba Pet-friendly",
        pets_desc: "Skryť inzeráty, kde sú domáce zvieratá zakázané",
        save: "Uložiť nastavenia",
        saving: "Ukladanie...",
        saved: "Uložené!"
    },
    uk: {
        title: "Налаштування пошуку",
        subtitle: "Персоналізуйте видачу миттєвих сповіщень",
        price: "💸 Бюджет (€ / місяць)",
        min: "Мінімальна ціна",
        max: "Максимальна ціна",
        housing: "🏢 Тип житла",
        regions: "📍 Райони Нітри",
        gender: "👤 Вимоги до статі",
        gender_any: "Будь-яка",
        gender_female: "Жіноча",
        gender_male: "Чоловіча",
        minus: "🚫 Чорний список слів",
        minus_hint: "Приховувати оголошення з цими словами:",
        minus_placeholder: "Додати слово...",
        pets_title: "Шукати тільки Pet-friendly",
        pets_desc: "Приховувати оголошення, де строго заборонені коти/собаки",
        save: "Зберегти налаштування",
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
    
    document.getElementById("txt-section-pets").innerText = "🐾 " + (userLanguage === "sk" ? "Domáce zvieratá" : userLanguage === "uk" ? "Домашні тварини" : "Домашние животные");
    document.getElementById("txt-pets-title").innerText = loc.pets_title;
    document.getElementById("txt-pets-desc").innerText = loc.pets_desc;
    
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

function updateSliders() {
    let minVal = parseInt(priceMinSlider.value);
    let maxVal = parseInt(priceMaxSlider.value);

    if (minVal > maxVal) {
        // Prevent sliders from crossing
        if (this === priceMinSlider) {
            priceMinSlider.value = maxVal;
            minVal = maxVal;
        } else {
            priceMaxSlider.value = minVal;
            maxVal = minVal;
        }
    }

    valMinDisplay.innerText = minVal;
    valMaxDisplay.innerText = maxVal;
}

priceMinSlider.addEventListener("input", updateSliders);
priceMaxSlider.addEventListener("input", updateSliders);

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

// ── Regions Pills Grid ────────────────────────────────────────────────

pillButtons.forEach(btn => {
    btn.addEventListener("click", () => {
        const region = btn.getAttribute("data-value");
        if (selectedRegions.has(region)) {
            selectedRegions.delete(region);
            btn.classList.remove("active");
        } else {
            selectedRegions.add(region);
            btn.classList.add("active");
        }
    });
});

// ── Pets Toggle Card ──────────────────────────────────────────────────

btnTogglePets.addEventListener("click", () => {
    petsOnly = !petsOnly;
    if (petsOnly) {
        btnTogglePets.classList.add("active");
    } else {
        btnTogglePets.classList.remove("active");
    }
});

// ── Tags logic (Minus words) ─────────────────────────────────────────

function renderTags() {
    minusTagsContainer.innerHTML = "";
    minusWords.forEach((word, index) => {
        const tag = document.createElement("div");
        tag.className = "tag-item";

        const textSpan = document.createElement("span");
        textSpan.textContent = word;
        tag.appendChild(textSpan);

        const removeBtn = document.createElement("span");
        removeBtn.className = "tag-remove";
        removeBtn.textContent = "✕";
        removeBtn.addEventListener("click", () => removeTag(index));
        tag.appendChild(removeBtn);

        minusTagsContainer.appendChild(tag);
    });

    // Highlight active state of quick recommendation buttons
    quickTagBtns.forEach(btn => {
        const keywords = btn.getAttribute("data-word").split(",");
        const hasAll = keywords.every(kw => minusWords.includes(kw));
        if (hasAll) {
            btn.classList.add("active");
        } else {
            btn.classList.remove("active");
        }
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

// Quick Tags Recommendation Buttons Click
quickTagBtns.forEach(btn => {
    btn.addEventListener("click", () => {
        const keywords = btn.getAttribute("data-word").split(",");
        const hasAll = keywords.every(kw => minusWords.includes(kw));

        if (hasAll) {
            // Remove all keywords
            minusWords = minusWords.filter(w => !keywords.includes(w));
        } else {
            // Add missing keywords
            keywords.forEach(kw => {
                if (!minusWords.includes(kw)) {
                    minusWords.push(kw);
                }
            });
        }
        renderTags();
    });
});

// ── API Integration ──────────────────────────────────────────────────

const API_BASE = window.location.origin;

async function loadData() {
    const initData = tg.initData || "";
    const url = `${API_BASE}/api/filters?init_data=${encodeURIComponent(initData)}`;
    
    try {
        const res = await fetch(url);
        if (!res.ok) throw new Error("Failed to load");
        
        const data = await res.json();
        
        // 1. Apply Language
        applyTranslations(data.language);
        
        // 2. Set Price Sliders
        priceMinSlider.max = 2000;
        priceMaxSlider.max = 2000;
        priceMinSlider.value = data.price_min || 0;
        priceMaxSlider.value = data.price_max || 600;
        valMinDisplay.innerText = priceMinSlider.value;
        valMaxDisplay.innerText = priceMaxSlider.value;
        
        // 3. Set Housing Types
        if (data.housing_type) {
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
        
        // 4. Set Gender Filter
        const genderVal = data.gender_filter || "any";
        const radio = document.querySelector(`input[name="gender"][value="${genderVal}"]`);
        if (radio) radio.checked = true;
        
        // 5. Parse Minus Words and extract Pets & Regions settings
        let rawMinusWords = [];
        if (data.minus_words) {
            rawMinusWords = Array.isArray(data.minus_words) ? data.minus_words : data.minus_words.split(",").map(w => w.trim()).filter(Boolean);
        }

        // Check if pet-friendly filter is enabled (i.e. "bez zvierat" or "bez psa" are in minus words)
        const petBlockers = ["bez zvierat", "bez psa", "bez macky"];
        if (petBlockers.every(kw => rawMinusWords.includes(kw))) {
            petsOnly = true;
            btnTogglePets.classList.add("active");
            // Remove from visible minus tags list to keep UI clean
            rawMinusWords = rawMinusWords.filter(w => !petBlockers.includes(w));
        }

        // Check excluded regions in minus words
        const allRegions = ["Staré Mesto", "Chrenová", "Zobor", "Klokočina", "Čermáň", "Dražovce"];
        selectedRegions = new Set(allRegions);

        allRegions.forEach(region => {
            const regLower = region.toLowerCase();
            if (rawMinusWords.includes(regLower)) {
                // If region name is in minus words, it means it is EXCLUDED (not selected)
                selectedRegions.delete(region);
                const btn = document.querySelector(`.pill-button[data-value="${region}"]`);
                if (btn) btn.classList.remove("active");
                // Remove from visible minus tags list
                rawMinusWords = rawMinusWords.filter(w => w !== regLower);
            }
        });

        // Set remaining words as minus tags
        minusWords = rawMinusWords;
        renderTags();
        
    } catch (err) {
        console.error("Error loading data from API:", err);
        applyTranslations(tg.initDataUnsafe?.user?.language_code);
    }
}

async function saveData() {
    const loc = LOCALES[userLanguage] || LOCALES["ru"];
    btnSave.disabled = true;
    btnSave.innerText = loc.saving;

    // Combine minusWords with hidden pet-friendly filters and excluded regions
    let finalMinusWords = [...minusWords];

    if (petsOnly) {
        // Exclude properties that explicitly forbid pets
        finalMinusWords.push("bez zvierat", "bez psa", "bez macky");
    }

    // Exclude regions that are unchecked (i.e., not in selectedRegions)
    const allRegions = ["Staré Mesto", "Chrenová", "Zobor", "Klokočina", "Čermáň", "Dražovce"];
    allRegions.forEach(region => {
        if (!selectedRegions.has(region)) {
            finalMinusWords.push(region.toLowerCase());
        }
    });

    const payload = {
        init_data: tg.initData || "",
        message_id: msgId,
        price_min: parseInt(priceMinSlider.value) || 0,
        price_max: parseInt(priceMaxSlider.value) || 600,
        housing_type: selectedHousing.size === 0 ? null : Array.from(selectedHousing).join(","),
        gender_filter: document.querySelector('input[name="gender"]:checked').value,
        minus_words: finalMinusWords
    };

    try {
        const res = await fetch(`${API_BASE}/api/filters`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(errData.error || `HTTP ${res.status}`);
        }
        
        btnSave.innerText = loc.saved;
        btnSave.style.backgroundColor = "var(--accent-green)";
        
        setTimeout(() => {
            tg.close();
        }, 600);
        
    } catch (err) {
        console.error("Save error:", err);
        btnSave.disabled = false;
        btnSave.innerText = loc.save;
        alert(userLanguage === "sk" ? "Chyba pri ukladaní filtrov: " + err.message : userLanguage === "uk" ? "Помилка при збереженні фільтрів: " + err.message : "Ошибка при сохранении фильтров: " + err.message);
    }
}

btnSave.addEventListener("click", saveData);

// Start
loadData();
