# Локальный Browser Use 1.0.12 + Ollama (Windows)

Этот режим запускается на компьютере разработчика, а не на Render. Он использует локальный Chromium и локальную модель Ollama; Browser Use Cloud, OpenAI API и Groq API не требуются.

## Почему отдельное окружение

Основное приложение закреплено на browser-use==0.1.40: его action-based адаптер ограничивает действия агента и не должен незаметно заменяться Browser Use 1.x. Версия 1.x использует persistent Python REPL, в котором модель может выполнять произвольный Python-код. Поэтому для неё предусмотрено отдельное виртуальное окружение и только безопасный smoke test на публичном https://example.com. Этот эксперимент не подключён к обработчику откликов и не открывает формы вакансий.

## Установка в PowerShell

Из корня репозитория:

```powershell
py -3.12 -m venv .venv-browser-use
.\.venv-browser-use\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-local-browser-use.txt
python -m playwright install chromium
```

Установи Ollama для Windows с https://ollama.com/download/windows, затем:

```powershell
ollama pull qwen2.5:7b
ollama list
```

Запуск локальной проверки:

```powershell
python scripts/local_browser_use_ollama.py
```

Можно выбрать другую установленную в Ollama модель, поддерживающую tool calling:

```powershell
python scripts/local_browser_use_ollama.py --model qwen2.5:7b
```

Скрипт проверяет, что Ollama доступна только на loopback-интерфейсе и что модель присутствует в локальном списке. URL сервера нельзя перенаправить на внешний адрес. Браузер создаётся явно как Browser("chromium"), а задача жёстко ограничена чтением заголовка и основного заголовка example.com.

## Ограничения безопасности

- Не передавай этому экспериментальному агенту резюме, персональные данные, cookies или сохранённые профили браузера.
- Не используй его на формах отклика, не включай его в Render и не подключай к live-apply workflow.
- Browser Use 1.x не является заменой ограниченному fill-only адаптеру 0.1.40: REPL-модель имеет существенно более широкие возможности.
- Для реальной интеграции с проектом сначала потребуется отдельная архитектура с изоляцией процесса и сетевыми ограничениями. Данный PR такой интеграции не включает.
