# Как перенести бота на сервер Hetzner (Ubuntu)

Когда решишь запустить бота 24/7 на сервере Hetzner, выполни эти простые шаги по очереди в терминале. Это займет не более 5 минут.

---

## Шаг 1. Подключение к серверу
Открой терминал (на Windows — PowerShell) и подключись по IP-адресу, который прислал Hetzner:
```bash
ssh root@IP_АДРЕС_ТВОЕГО_СЕРВЕРА
```
(При первом входе введи `yes` для подтверждения и укажи пароль из письма).

---

## Шаг 2. Установка необходимых программ
Обнови пакеты Linux и установи Python с виртуальным окружением и Git:
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-pip python3-venv git
```

---

## Шаг 3. Загрузка кода на сервер
Склонируй свой репозиторий GitHub (или перенеси файлы через FileZilla / WinSCP):
```bash
git clone ССЫЛКА_НА_ТВОЙ_РЕПОЗИТОРИЙ
cd room_search/bot
```

---

## Шаг 4. Настройка окружения и зависимостей
Создай виртуальное окружение Python и установи библиотеки:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
deactivate
```

Создай файл настроек `.env` и впиши туда свой токен:
```bash
nano .env
```
Вставь строки (измени токен и ID канала на реальные):
```text
BOT_TOKEN=8947919688:AAHCA8nFUeyilDYGRDFFt27jJHZ-a_IiCDU
CHANNEL_ID=@NitraPrenajom
DB_PATH=data/bot.db
FETCH_INTERVAL_MINUTES=10
PUBLISH_DELAY_MINUTES=45
```
*(Для сохранения файла нажмите `Ctrl + O`, затем `Enter`. Для выхода — `Ctrl + X`)*.

---

## Шаг 5. Настройка автозапуска (Службы)
Сделай скрипт настройки службы исполняемым и запусти его с правами администратора:
```bash
chmod +x setup_systemd.sh
sudo ./setup_systemd.sh
```

---

## Шаг 6. Запуск бота
Запусти службу бота:
```bash
sudo systemctl start nitra-bot
```

### Полезные команды для управления:
* **Посмотреть логи работы в реальном времени:**
  ```bash
  journalctl -u nitra-bot -f
  ```
  *(Для выхода из просмотра логов нажмите `Ctrl + C`)*
* **Перезапустить бота:**
  ```bash
  sudo systemctl restart nitra-bot
  ```
* **Остановить бота:**
  ```bash
  sudo systemctl stop nitra-bot
  ```
